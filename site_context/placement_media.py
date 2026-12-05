"""Read an asset tag and a fixed room sign from supplied placement evidence."""
import base64
import hashlib
import json
import math
import re
import subprocess
import tempfile
from uuid import uuid4
from pathlib import Path
from typing import Literal

from pydantic import Field

from . import ai, engine
from .label_lookup import LabelIndex, Reading, label_key
from .models import PlacementRequest, Record, Source


class MediaPlacementRequest(Record):
    project_id: str = Field(min_length=1)
    purpose: Literal["installation", "storage"] = "installation"
    mime_type: Literal["image/jpeg", "image/png", "image/webp", "video/mp4"]
    media_base64: str = Field(min_length=1, max_length=24_000_000, repr=False)
    follow_up_id: str | None = Field(default=None, pattern=r"^[0-9a-f]{32}$")


class View(Record):
    frame: int
    asset_id: str | None
    room_id: str | None
    asset_fragment: str | None = None
    room_fragment: str | None = None
    linked: bool
    ambiguous: bool
    people_visible: bool
    confidence: float = Field(ge=0, le=1)


class Readings(Record):
    views: list[View]


def run_decoder(args):
    try:
        return subprocess.run(args, capture_output=True, timeout=20, check=True)
    except FileNotFoundError:
        raise ValueError("Install FFmpeg and ffprobe on PATH for MP4 uploads, or upload a photo.") from None
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
        raise ValueError("Could not read the clip. Upload a short MP4 or a clear still photo.") from None


def video_views(raw):
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        clip = root / "input.mp4"
        clip.write_bytes(raw)
        local = ["-protocol_whitelist", "file", "-f", "mov"]
        probe = run_decoder(["ffprobe", "-v", "error", *local, "-select_streams", "v:0",
                             "-show_entries", "stream=width,height:format=duration", "-of", "json", str(clip)])
        info = json.loads(probe.stdout)
        streams = info.get("streams", [])
        duration = float(info.get("format", {}).get("duration", 0))
        if not streams or not math.isfinite(duration) or not 0 < duration <= 30:
            raise ValueError("Upload an MP4 with a video track, up to 30 seconds long.")
        if not 0 < streams[0]["width"] * streams[0]["height"] <= 4096 * 2160:
            raise ValueError("Use a video resolution of 4K or smaller.")
        interval = duration / 8
        selector = f"select='isnan(prev_selected_t)+gte(t-prev_selected_t,{interval})'"
        filters = selector + ",scale='min(1440,iw)':-2,showinfo"
        run = run_decoder(["ffmpeg", "-nostdin", "-threads", "2", *local, "-i", str(clip),
                           "-map", "0:v:0", "-an", "-vf", filters, "-fps_mode", "vfr",
                           "-frames:v", "8", "-threads", "1", "-q:v", "2", str(root / "%02d.jpg")])
        stamps = re.findall(rb"\bn:\s*\d+\s+pts:\s*-?\d+\s+pts_time:([\d.eE+-]+)", run.stderr)
        frames = sorted(root.glob("*.jpg"))
        if not frames or len(stamps) < len(frames):
            raise ValueError("Could not locate usable frames in this clip. Upload a still photo.")
        return [(f"video at {float(stamp):.3f}s", "image/jpeg", frame.read_bytes())
                for stamp, frame in zip(stamps, frames)]


def evidence_views(request):
    video = request.mime_type == "video/mp4"
    if len(request.media_base64) > (24_000_000 if video else 8_000_000):
        raise ValueError("Use a photo up to 6 MB or an MP4 up to 18 MB.")
    try:
        raw = base64.b64decode(request.media_base64, validate=True)
    except ValueError:
        raise ValueError("Media must be valid base64.") from None
    signatures = {"image/jpeg": raw.startswith(b"\xff\xd8\xff"), "image/png": raw.startswith(b"\x89PNG\r\n\x1a\n"),
                  "image/webp": raw.startswith(b"RIFF") and raw[8:12] == b"WEBP",
                  "video/mp4": raw[4:8] == b"ftyp"}
    if not signatures[request.mime_type]:
        raise ValueError("The file bytes do not match the declared media type.")
    frames = video_views(raw) if video else [("submitted photo", request.mime_type, raw)]
    return hashlib.sha256(raw).hexdigest(), frames


def read_views(frames):
    content = [{"type": "input_text", "text": (
        "Inspect one material placement. Return exactly one observation per numbered frame. "
        "Read the unique ID or serial attached to the unit and the fixed current-room or zone sign verbatim. "
        "Read rotated, mixed-case and handwritten labels. Distinguish strokes from ruled paper. "
        "If only part is legible, leave the full ID null and transcribe only the visible consecutive characters "
        "into asset_fragment or room_fragment. Never expand a fragment or correct a spelling yourself. "
        "Transcribe legible asset tags and current-room signs even on plain handwritten paper. "
        "Record the words actually visible independently of whether placement is established; use linked for that decision. "
        "Never substitute a model number, shipping destination, package part number, or inferred ID. Use null for unreadable IDs. "
        "Set linked only if both labels visibly refer to this one unit in this room in this same frame. "
        "Set ambiguous for competing units or room signs. Do not transfer a reading between frames. "
        "Flag visible people without describing them. Confidence rates the reliability of the pair."
    )}]
    for index, (_, mime, raw) in enumerate(frames):
        content.append({"type": "input_text", "text": f"Frame {index}"})
        content.append({"type": "input_image", "image_url": f"data:{mime};base64,{base64.b64encode(raw).decode()}", "detail": "high"})
    readings, metrics = ai.model_request(content, Readings)
    views = sorted(readings.views, key=lambda v: v.frame)
    if [v.frame for v in views] != list(range(len(frames))):
        raise ValueError("Incomplete frame references from the model. Retry with a clear still.")
    return views, metrics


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
    prior = None
    if request.follow_up_id:
        prior = service.store.get("placement_evidence_request", request.follow_up_id)
        if (prior["project_id"], prior["purpose"]) != (request.project_id, request.purpose):
            raise ValueError("This evidence request belongs to a different project or assignment.")
    digest, frames = evidence_views(request)
    if prior and digest == prior["digest"]:
        finding = engine.finding("unchanged_evidence", prior["reason"], prior["sources"], 0)
        return dict(engine.result("manual_review", [finding]), project_id=project.project_id,
                    purpose=request.purpose, sample_data=project.sample_data, next_action="review_with_engineer",
                    message="This is the original upload. An engineer can review the cited view and project assignment.",
                    examined_views=prior["sources"], previous_evidence_id=prior["digest"])
    ai.settings()
    views, metrics = read_views(frames)
    sources = [Source(document_id=digest, locator=locator) for locator, _, _ in frames]
    result = compare(service, project, request.purpose, views, sources)
    metrics["model_calls"] = 1
    gap = result["findings"][0]["code"]
    if request.mime_type.startswith("image/") and gap in {"labels_unreadable", "asset_unreadable", "room_unreadable"}:
        rotated = rotated_views(frames[0][2])
        if rotated:
            retry_frames = [("submitted photo, second reading", frames[0][1], frames[0][2]), *rotated]
            extra, retry_metrics = read_views(retry_frames)
            views.extend(view.model_copy(update={"frame": view.frame + 1}) for view in extra)
            sources.extend(Source(document_id=digest, locator=locator) for locator, _, _ in retry_frames)
            result = compare(service, project, request.purpose, views, sources)
            metrics["model_calls"] = 2
            for key in ("input_tokens", "output_tokens", "latency_seconds", "estimated_cost_usd"):
                a, b = metrics.get(key), retry_metrics.get(key)
                metrics[key] = a + b if a is not None and b is not None else None
    result.update(project_id=project.project_id, sample_data=project.sample_data, purpose=request.purpose,
                  metrics=metrics, examined_views=[s.model_dump() for s in sources])
    if prior:
        result["previous_evidence_id"] = prior["digest"]
    if result["status"] == "needs_review":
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
                "reason":result["evidence_gap"], "sources":result["examined_views"]})
            result.update(next_action="provide_evidence", follow_up_id=token)
    else:
        result["next_action"] = "review_with_engineer" if result["status"] in {"unknown","conflict"} else "complete"
    return result


def resolve_room(label, locations):
    """Resolve simple room signage against all allocated locations in this project."""
    simple = re.fullmatch(r"(?:current\s+room\s*[:#-]?\s*|room\s*[:#-]?\s*)?([0-9]+)", label, re.I)
    if not simple:
        return label
    number = simple[1]
    if label in locations and label != number:
        return label
    candidates = {location for location in locations
                  if label_key(location) in {number, "room " + number, "room" + number}}
    # A building, floor or zone qualifier might distinguish two sites labelled 405.
    qualified = {location for location in locations - candidates
                 if re.search(r"(?<![A-Za-z0-9])" + number + r"(?![A-Za-z0-9])", location)}
    if len(candidates) == 1 and not qualified:
        return next(iter(candidates))
    if candidates or qualified or label == number:
        return None
    return label


def compare(service, project, purpose, views, sources):
    def unresolved(code, gap, instruction):
        return engine.result("needs_review", [engine.finding(code, gap + " " + instruction,
                             [s.model_dump() for s in sources], 0)], evidence_gap=gap)

    if any(v.people_visible for v in views):
        return unresolved("people_visible", "A person is visible in the evidence.", "Retake the view with only the material and room marker visible.")
    asset_labels = {v.asset_id.strip() for v in views if v.asset_id and v.asset_id.strip()}
    labels = {v.room_id.strip() for v in views if v.room_id and v.room_id.strip()}
    asset_index = LabelIndex(a.asset_id for a in project.allocations)
    locations = {a.location_id for a in project.allocations}
    room_index = LabelIndex(locations)

    def request_detail(code, gap, instruction, candidates, field):
        report = unresolved(code, gap, instruction)
        report[field] = sorted(set(candidates))[:5]
        return report

    def fragment_candidates(index, fragments):
        return {candidate for fragment in fragments if fragment
                for candidate in index.suggestions(fragment)}

    partial_assets = fragment_candidates(asset_index, (v.asset_fragment for v in views))
    partial_rooms = fragment_candidates(room_index, (v.room_fragment for v in views))
    if not asset_labels and not labels:
        report = unresolved("labels_unreadable", "Neither full label was readable in the examined views.",
                            "Send a steady still of the complete asset tag and fixed room sign together.")
        report.update(asset_candidates=sorted(partial_assets)[:5], room_candidates=sorted(partial_rooms)[:5])
        return report
    if not asset_labels:
        return request_detail("asset_unreadable", "The full asset tag could not be read.", "Move closer to the tag while keeping the room sign in view.", partial_assets, "asset_candidates")
    if not labels:
        return request_detail("room_unreadable", "The full current-room sign could not be read.", "Show the fixed room sign alongside the tagged unit.", partial_rooms, "room_candidates")

    def room_reading(label):
        room = resolve_room(label, locations)
        if room is None:
            return Reading(None, "ambiguous_room")
        reading = room_index.resolve(room)
        if room != label and reading.value:
            return Reading(reading.value, "room_number")
        return reading

    room_reads = {label: room_reading(label) for label in labels}
    room_collisions = {candidate for read in room_reads.values() if read.method == "collision" for candidate in read.candidates}
    if room_collisions:
        return request_detail("room_unresolved", "Several room IDs share this printed form.", "Show the full location identifier or review the room register.", room_collisions, "room_candidates")
    if any(read.method == "ambiguous_room" for read in room_reads.values()):
        return unresolved("room_unresolved", "The room label could not be resolved against the project records.", "Show its full building, floor or zone identifier with the asset tag.")
    asset_reads = {label: asset_index.resolve(label) for label in asset_labels}
    collisions = {candidate for read in asset_reads.values() if read.method == "collision" for candidate in read.candidates}
    if collisions:
        message = "Several asset IDs have the same printed form in this project. Verify the equipment register."
        return engine.result("unknown", [engine.finding("ambiguous_asset_record", message,
                             [s.model_dump() for s in sources], 0)], asset_candidates=sorted(collisions)[:5])
    # A blurry near-reading need not veto a clearly legible co-visible pair.
    # A second registered identifier, or an unrelated reading, still conflicts.
    def consistent(readings, clear, strong_labels):
        values = {read.value or label_key(label) for label, read in readings.items()
                  if read.value or label in strong_labels or not clear or set(read.candidates) != clear}
        return len(values) == 1

    pairs = [v for v in views if v.linked and v.asset_id and v.asset_id.strip() and v.room_id and v.room_id.strip()
             and v.confidence >= engine.THRESHOLD]
    registered_pairs = [v for v in pairs if asset_reads[v.asset_id.strip()].value and room_reads[v.room_id.strip()].value]
    clear_assets = {asset_reads[v.asset_id.strip()].value for v in registered_pairs}
    clear_rooms = {room_reads[v.room_id.strip()].value for v in registered_pairs}
    if (not consistent(asset_reads, clear_assets, {v.asset_id.strip() for v in pairs})
            or not consistent(room_reads, clear_rooms, {v.room_id.strip() for v in pairs})
            or any(v.ambiguous for v in views)):
        return unresolved("ambiguous_evidence", "The views contain competing readings.", "Isolate one tagged unit and one current-room sign in a new photo.")
    if not pairs:
        return unresolved("pair_unverified", "The readings could not be linked confidently in the same view.", "Take a steady photo showing the complete asset tag and current-room sign clearly together.")
    best = max(registered_pairs or pairs, key=lambda v: v.confidence)
    observed_tag = best.asset_id.strip()
    asset_read = asset_reads[observed_tag]
    room_read = room_reads[best.room_id.strip()]
    asset_hints = asset_read.candidates or (asset_index.suggestions(observed_tag) if not asset_read.value else ())
    if not asset_read.value and asset_hints:
        return request_detail("asset_uncertain", f"The tag reads {observed_tag}. Similar project IDs exist.",
                              "Show the complete tag clearly enough to distinguish its characters.",
                              asset_hints, "asset_candidates")
    asset, room = asset_read.value or observed_tag, room_read.value or best.room_id.strip()
    allocation = next((a for a in project.allocations if a.asset_id == asset and a.purpose == purpose), None)
    details = dict(asset_id=asset, observed_asset_label=observed_tag, observed_room_label=best.room_id.strip(), observed_location_id=room,
                   expected_location_id=allocation.location_id if allocation else None,
                   asset_match_method=asset_read.method, room_match_method=room_read.method)
    if allocation is None:
        known = any(a.asset_id == asset for a in project.allocations)
        code = "no_allocation" if known else "unlisted_asset"
        message = (f"No {purpose} assignment for {asset}." if known else
                   f"Asset {asset} is absent from this project's allocation records.")
        return engine.result("unknown", [engine.finding(code, message + " Verify the tag and project records.",
                                                       [sources[best.frame].model_dump()], 0)], **details)
    if room not in locations:
        report = unresolved("room_unlisted", f"The room label {room} is absent from the project's allocation records.",
                            "Show the complete fixed room sign with the asset tag, or check the project records.")
        report.update(details)
        report["room_candidates"] = list(room_read.candidates or room_index.suggestions(room))
        return report
    observation = PlacementRequest(asset_id=asset, observed_location_id=room, purpose=purpose,
                                   confidence=best.confidence, source=sources[best.frame])
    result = service.placement(project.project_id, observation, exact_location=True)
    result.update(details)
    return result
