"""Read an asset tag and a fixed room sign from supplied placement evidence."""
import base64
import hashlib
import json
import math
import re
import subprocess
import tempfile
from threading import Lock
from uuid import uuid4
from pathlib import Path
from typing import Literal

from pydantic import Field

from . import ai, engine
from .models import Record, Source
from .placement_comparison import compare, resolve_room, unverified_readings


VIDEO_INPUT = ("-protocol_whitelist", "file", "-f", "mov", "-enable_drefs", "0")
# Change the version when frame sampling or the extraction prompt changes.
VIDEO_READING_VERSION = 1
VIDEO_READING_LOCKS = tuple(Lock() for _ in range(32))


class MediaPlacementRequest(Record):
    project_id: str = Field(min_length=1)
    delivery_id: str | None = Field(default=None, min_length=1, max_length=160)
    purpose: Literal["installation", "storage"] = "installation"
    mime_type: Literal["image/jpeg", "image/png", "image/webp", "video/mp4"]
    media_base64: str = Field(min_length=1, max_length=24_000_000, repr=False)
    follow_up_id: str | None = Field(default=None, pattern=r"^[0-9a-f]{32}$")


class LabelCorrection(Record):
    corrected_id: str | None = Field(description="Complete identifier after applying the visible correction, or null if unclear.")


class View(Record):
    frame: int
    asset_id: str | None
    room_id: str | None
    asset_fragment: str | None = None
    room_fragment: str | None = None
    asset_correction: LabelCorrection | None = None
    room_correction: LabelCorrection | None = None
    model_corrected: bool = False
    printed_assignment_corrected: bool = False
    linked: bool
    ambiguous: bool
    people_visible: bool = Field(default=False, description="Legacy field. Return false and ignore people.")
    confidence: float = Field(ge=0, le=1)


class VideoLink(Record):
    asset_frame: int
    room_frame: int
    confidence: float = Field(ge=0, le=1)


class Readings(Record):
    views: list[View]
    video_link: VideoLink | None = None


def run_decoder(args):
    try:
        return subprocess.run(args, capture_output=True, timeout=20, check=True)
    except FileNotFoundError:
        raise ValueError("Install FFmpeg and ffprobe on PATH for video uploads, or upload a photo.") from None
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
        raise ValueError("Could not read the clip. Try another MP4 or upload a clear photo.") from None


def video_duration(clip):
    probe = run_decoder(["ffprobe", "-v", "error", *VIDEO_INPUT, "-select_streams", "v:0",
                         "-show_entries", "stream=width,height:format=duration", "-of", "json", str(clip)])
    info = json.loads(probe.stdout)
    streams = info.get("streams", [])
    duration = float(info.get("format", {}).get("duration", 0))
    if not streams or not math.isfinite(duration) or not 0 < duration <= 30:
        raise ValueError("Choose a video with a video track, up to 30 seconds long.")
    if not 0 < streams[0]["width"] * streams[0]["height"] <= 4096 * 2160:
        raise ValueError("Use a video resolution of 4K or smaller.")
    return duration


def video_views(raw):
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        clip = root / "input.mp4"
        clip.write_bytes(raw)
        interval = video_duration(clip) / 8
        selector = f"select='isnan(prev_selected_t)+gte(t-prev_selected_t,{interval})'"
        filters = selector + ",scale='min(1440,iw)':-2,showinfo"
        run = run_decoder(["ffmpeg", "-nostdin", "-threads", "2", *VIDEO_INPUT, "-i", str(clip),
                           "-map", "0:v:0", "-an", "-vf", filters, "-fps_mode", "vfr",
                           "-frames:v", "8", "-threads", "1", "-q:v", "2", str(root / "%02d.jpg")])
        stamps = re.findall(rb"\bn:\s*\d+\s+pts:\s*-?\d+\s+pts_time:([\d.eE+-]+)", run.stderr)
        frames = sorted(root.glob("*.jpg"))
        if not frames or len(stamps) < len(frames):
            raise ValueError("Could not locate usable frames in this clip. Upload a still photo.")
        return [(f"video at {float(stamp):.3f}s", "image/jpeg", frame.read_bytes())
                for stamp, frame in zip(stamps, frames)]


def decode_evidence(media_base64, mime_type):
    video = mime_type == "video/mp4"
    if len(media_base64) > (24_000_000 if video else 8_000_000):
        raise ValueError("Use a photo up to 6 MB or an MP4 up to 18 MB.")
    try:
        raw = base64.b64decode(media_base64, validate=True)
    except ValueError:
        raise ValueError("Media must be valid base64.") from None
    if video and raw[4:12] == b"ftypqt  ":
        raise ValueError("Choose an MP4 video. QuickTime MOV uploads are not supported.")
    signatures = {"image/jpeg": raw.startswith(b"\xff\xd8\xff"), "image/png": raw.startswith(b"\x89PNG\r\n\x1a\n"),
                  "image/webp": raw.startswith(b"RIFF") and raw[8:12] == b"WEBP",
                  "video/mp4": raw[4:8] == b"ftyp"}
    if not signatures[mime_type]:
        raise ValueError("The file bytes do not match the declared media type.")
    return raw


def evidence_views(request):
    raw = decode_evidence(request.media_base64, request.mime_type)
    video = request.mime_type == "video/mp4"
    frames = video_views(raw) if video else [("submitted photo", request.mime_type, raw)]
    return hashlib.sha256(raw).hexdigest(), frames


def read_views(frames, *, video=False):
    prompt = (
        "Inspect one material placement. Return exactly one observation per numbered frame. "
        "Read the unique ID or serial on the unit or its box and the fixed current-room or zone sign verbatim. "
        "Read rotated, mixed-case and handwritten labels. Distinguish strokes from ruled paper. "
        "Treat a clear handwritten correction as the active label. When a character is visibly struck out, overwritten, "
        "or covered by correction fluid and a replacement is clear, replace that character in place. For example, "
        "ROOM-405 with the 5 struck out and a handwritten 6 beside it reads ROOM-406. Do not append the 6 or use the old 5. "
        "Set room_correction or asset_correction only when a visible edit affects that identifier. Include the full "
        "effective identifier in corrected_id, or null if any character or the intended replacement is unclear. "
        "Set room_id and asset_id to the effective readings. A clear correction does not lower confidence or make the view "
        "ambiguous by itself. Plain handwriting alone is not an edit. "
        "Set model_corrected or printed_assignment_corrected when you see an edit to those fields on the asset sticker. "
        "Treat those fields as informational and never use them for asset identity or current-room evidence. "
        "If only part is legible, leave the full ID null and transcribe only the visible consecutive characters "
        "into asset_fragment or room_fragment. Never expand a fragment or correct a spelling yourself. "
        "Transcribe each independently legible asset tag or current-room sign even on plain handwritten paper. "
        "Record the words actually visible independently of whether placement is established; use linked for that decision. "
        "Never substitute a model number, shipping destination, package part number, or inferred ID. Use null for unreadable IDs. "
        "Set linked only if both labels visibly refer to this one unit in this room in this same frame. "
        "Set ambiguous for genuinely competing units or room signs. A cropped, blurry or absent label alone is not ambiguous. "
        "Do not transfer a transcription between frames. "
        "Frame confidence rates the reliability of the same-frame pair. "
        f"{ai.EQUIPMENT_EVIDENCE_GUIDANCE}"
    )
    if video:
        prompt += (
            " The numbered frames are consecutive samples from one video. Also inspect the sequence for a continuous view "
            "of the same placement. A pan can show the unit tag clearly in one frame and the current-room sign clearly in another. "
            f"{ai.ROOM_VIDEO_LINK_GUIDANCE}"
            " The sign does not need to remain in view after the transition. Compare the doorway, surrounding room, and box "
            "across the intervening samples, even when a close-up of the sign or tag shows little else. "
            " If the views establish that both labels refer to the same placement, "
            "return video_link with the frame showing the complete asset ID, the frame showing the complete room ID, "
            "and confidence in both readings and their connection. Count a complete, clearly corrected ID as a legible label. "
            "Judge the connection from the scene. Use null if the placement is uncertain."
        )
    content = [{"type": "input_text", "text": prompt}]
    for index, (_, mime, raw) in enumerate(frames):
        content.append({"type": "input_text", "text": f"Frame {index}"})
        content.append({"type": "input_image", "image_url": f"data:{mime};base64,{base64.b64encode(raw).decode()}", "detail": "high"})
    readings, metrics = ai.model_request(content, Readings)
    views = sorted(readings.views, key=lambda v: v.frame)
    if [v.frame for v in views] != list(range(len(frames))):
        raise ValueError("Incomplete frame references from the model. Retry with a clear still.")
    for view in views:
        if view.asset_correction is not None:
            view.asset_id = view.asset_correction.corrected_id
        if view.room_correction is not None:
            view.room_id = view.room_correction.corrected_id
    return views, readings.video_link if video else None, metrics


def video_readings(store, raw, digest):
    config = ai.configuration()
    provider, model = config["provider"], config["model"]
    key = f"{VIDEO_READING_VERSION}:{provider}:{model}:{digest}"
    lock = VIDEO_READING_LOCKS[int(digest[:2], 16) % len(VIDEO_READING_LOCKS)]
    with lock:
        saved = store.find("placement_video_readings", key)
        if saved is not None:
            readings = Readings.model_validate(saved["readings"])
            sources = [Source(document_id=digest, locator=locator) for locator in saved["locators"]]
            metrics = {"provider": provider, "model": model, "model_calls": 0, "readings_reused": True,
                       "input_tokens": 0, "output_tokens": 0, "latency_seconds": 0, "estimated_cost_usd": 0}
            return readings.views, readings.video_link, sources, metrics

        frames = video_views(raw)
        views, link, metrics = read_views(frames, video=True)
        locators = [locator for locator, _, _ in frames]
        reading = Readings(views=views, video_link=link)
        actual_key = f"{VIDEO_READING_VERSION}:{metrics.get('provider', provider)}:{metrics.get('model', model)}:{digest}"
        saved = store.remember("placement_video_readings", actual_key, {
            "readings": reading.model_dump(), "locators": locators,
        })
        reading = Readings.model_validate(saved["readings"])
        sources = [Source(document_id=digest, locator=locator) for locator in saved["locators"]]
        return reading.views, reading.video_link, sources, {**metrics, "model_calls": 1}


def rotated_views(raw):
    output = []
    for direction in ("cclock", "clock"):
        try:
            image = subprocess.run(["ffmpeg", "-v", "error", "-f", "image2pipe", "-protocol_whitelist", "pipe",
                                    "-max_pixels", "50000000", "-threads", "1", "-i", "pipe:0",
                                    "-vf", f"transpose={direction},scale=1600:1600:force_original_aspect_ratio=decrease",
                                    "-frames:v", "1", "-f", "image2pipe", "-c:v", "mjpeg", "-q:v", "2", "pipe:1"],
                                   input=raw, capture_output=True, check=True, timeout=12)
        except (OSError, subprocess.SubprocessError):
            return []
        if not image.stdout:
            return []
        output.append((f"submitted photo, rotated {direction}", "image/jpeg", image.stdout))
    return output


def verify(service, request):
    project = service.project(request.project_id)
    delivery = service.delivery_reference(project.project_id, request.delivery_id) if request.delivery_id else None
    scope = {"delivery_id": delivery.delivery_id, "delivery_asset_ids": delivery.asset_ids} if delivery else {}
    prior = None
    if request.follow_up_id:
        prior = service.store.get("placement_evidence_request", request.follow_up_id)
        if (prior["project_id"], prior["purpose"]) != (request.project_id, request.purpose):
            raise ValueError("This evidence request belongs to a different project or assignment.")
        if prior.get("delivery_id") != request.delivery_id:
            raise ValueError("This evidence request belongs to a different delivery scope.")
        # The previous people-only rule may have rejected a usable clip.
        if prior.get("reason") == "A person is visible in the evidence.":
            prior = None
    raw = decode_evidence(request.media_base64, request.mime_type)
    digest = hashlib.sha256(raw).hexdigest()
    video = request.mime_type == "video/mp4"
    if video and prior and digest == prior["digest"]:
        prior = None  # A duplicate clip is the same check, not a second piece of evidence.
    if prior and digest == prior["digest"]:
        readings = prior.get("readings", {})
        finding_sources = prior["sources"] + ([readings["assignment_source"]] if "assignment_source" in readings else [])
        finding = engine.finding("unchanged_evidence", prior["reason"], finding_sources, 0)
        return dict(engine.result("manual_review", [finding]), project_id=project.project_id,
                    purpose=request.purpose, sample_data=project.sample_data, next_action="review_with_engineer",
                    message="This is the original upload. An engineer can review the cited view and project assignment.",
                    examined_views=prior["sources"], previous_evidence_id=prior["digest"], **readings, **scope)
    ai.settings()
    if video:
        views, video_link, sources, metrics = video_readings(service.store, raw, digest)
    else:
        views, video_link, metrics = read_views([("submitted photo", request.mime_type, raw)])
        sources = [Source(document_id=digest, locator="submitted photo")]
        metrics["model_calls"] = 1
    result = compare(service, project, request.purpose, views, sources, video=video, video_link=video_link, delivery=delivery)
    gap = result["findings"][0]["code"]
    if request.mime_type.startswith("image/") and gap in {"labels_unreadable", "asset_unreadable", "room_unreadable"}:
        rotated = rotated_views(raw)
        if rotated:
            retry_frames = [("submitted photo, second reading", request.mime_type, raw), *rotated]
            extra, _, retry_metrics = read_views(retry_frames)
            views.extend(view.model_copy(update={"frame": view.frame + 1}) for view in extra)
            sources.extend(Source(document_id=digest, locator=locator) for locator, _, _ in retry_frames)
            result = compare(service, project, request.purpose, views, sources, delivery=delivery)
            metrics["model_calls"] = 2
            for key in ("input_tokens", "output_tokens", "latency_seconds", "estimated_cost_usd"):
                a, b = metrics.get(key), retry_metrics.get(key)
                metrics[key] = a + b if a is not None and b is not None else None
    result.update(project_id=project.project_id, sample_data=project.sample_data, purpose=request.purpose,
                  metrics=metrics, examined_views=[s.model_dump() for s in sources], **scope)
    corrections = label_corrections(views, sources)
    if corrections:
        result["label_corrections"] = corrections
    if prior:
        result["previous_evidence_id"] = prior["digest"]
    if result["status"] == "needs_review":
        readings = unverified_readings(project, request.purpose, views, delivery=delivery)
        if corrections:
            readings["label_corrections"] = corrections
        result.update(readings)
        if "assignment_source" in readings:
            result["findings"][0]["sources"].append(readings["assignment_source"])
        if prior:
            result.update(status="manual_review", next_action="review_with_engineer",
                          message="The follow-up leaves the placement unresolved. Review the cited evidence with the project engineer.")
            # The original and follow-up reasons remain available without asking for another upload.
            result["previous_reason"] = prior["reason"]
            result["findings"][0]["message"] = result["evidence_gap"]
        else:
            token = uuid4().hex
            service.store.put("placement_evidence_request", token, {
                "project_id":project.project_id, "purpose":request.purpose, "digest":digest,
                "reason":result["evidence_gap"], "sources":result["examined_views"], "readings":readings,
                "delivery_id":request.delivery_id})
            result.update(next_action="provide_evidence", follow_up_id=token)
    else:
        result["next_action"] = "review_with_engineer" if result["status"] in {"unknown","conflict"} else "complete"
    return result


def label_corrections(views, sources):
    notes = {}
    for view in views:
        fields = [
            ("room_sign", view.room_correction is not None, view.room_id),
            ("asset_id", view.asset_correction is not None, view.asset_id),
            ("model", view.model_corrected, None),
            ("printed_assignment", view.printed_assignment_corrected, None),
        ]
        for field, corrected, value in fields:
            if corrected:
                notes.setdefault((field, value), {
                    "field": field, "corrected_id": value, "source": sources[view.frame].model_dump(),
                })
    return list(notes.values())
