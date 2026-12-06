"""Compare evidence readings with the selected project assignment."""
from __future__ import annotations

import re

from . import engine
from .label_lookup import LabelIndex, Reading, label_key
from .models import DeliveryReference, PlacementRequest


ROOM_NUMBER = re.compile(r"(?:current\s+room\s*[:#-]?\s*|room\s*[:#-]?\s*)?([0-9]+)", re.I)


def unverified_readings(project, purpose, views, *, delivery=None):
    """Report independently legible labels without asserting a placement."""
    asset_labels = {}
    room_labels = {}
    for view in views:
        if view.ambiguous:
            continue
        if view.asset_id and view.asset_id.strip():
            label = view.asset_id.strip()
            asset_labels.setdefault(label_key(label), label)
        if view.room_id and view.room_id.strip():
            label = view.room_id.strip()
            number = ROOM_NUMBER.fullmatch(label)
            room_labels.setdefault(number[1] if number else label_key(label), label)

    readings = {}
    if len(room_labels) == 1:
        readings["observed_room_label"] = next(iter(room_labels.values()))
    if len(asset_labels) == 1:
        tag = next(iter(asset_labels.values()))
        asset = LabelIndex(a.asset_id for a in project.allocations).resolve(tag)
        assignment = next((a for a in project.allocations if a.asset_id == asset.value and a.purpose == purpose), None)
        if (assignment and asset.method in {"exact", "format"}
                and (delivery is None or assignment.asset_id in delivery.asset_ids)):
            readings.update(asset_id=assignment.asset_id, observed_asset_label=tag,
                            expected_location_id=assignment.location_id, assignment_source=assignment.source.model_dump())
            assigned_number = ROOM_NUMBER.fullmatch(assignment.location_id)
            sign_number = ROOM_NUMBER.fullmatch(readings.get("observed_room_label", ""))
            if assigned_number and sign_number and assigned_number[1] != sign_number[1]:
                readings["room_number_differs"] = True
    return readings


def resolve_room(label, locations):
    """Resolve simple room signage against all allocated locations in this project."""
    simple = ROOM_NUMBER.fullmatch(label)
    if not simple:
        return label
    number = simple[1]
    if label in locations and label != number:
        return label
    candidates = {location for location in locations
                  if label_key(location) in {number, "room " + number, "room" + number}}
    # A building, floor or zone qualifier might distinguish two sites labelled 405.
    qualified = {location for location in locations - candidates if any(
        part.lstrip("0") == number.lstrip("0") for part in re.findall(r"[0-9]+", location))}
    if len(candidates) == 1 and not qualified:
        return next(iter(candidates))
    if candidates or qualified:
        return None
    return "ROOM-" + number


def distinct_room_number(observed, candidate):
    observed_parts = re.split(r"([0-9]+)", label_key(observed))
    candidate_parts = re.split(r"([0-9]+)", label_key(candidate))
    return (observed_parts[::2] == candidate_parts[::2] and
            [part.lstrip("0") for part in observed_parts[1::2]] !=
            [part.lstrip("0") for part in candidate_parts[1::2]])


def compare(service, project, purpose, views, sources, *, video=False, video_link=None, delivery: DeliveryReference | None = None):
    def unresolved(code, gap, instruction):
        return engine.result("needs_review", [engine.finding(code, gap + " " + instruction,
                             [s.model_dump() for s in sources], 0)], evidence_gap=gap)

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
        if any(v.asset_correction is not None for v in views):
            return request_detail("asset_unreadable", "The asset ID has a visible correction, but the replacement is unclear.",
                                  "Show the corrected ID close up or confirm it against the asset register.", partial_assets, "asset_candidates")
        return request_detail("asset_unreadable", "The full asset tag could not be read.", "Move closer and hold the tag steady so every character is readable.", partial_assets, "asset_candidates")
    if not labels:
        if any(v.room_correction is not None for v in views):
            return request_detail("room_unreadable", "The room sign has a visible correction, but the replacement is unclear.",
                                  "Show a close-up of the corrected sign or confirm the room against the site plan.", partial_rooms, "room_candidates")
        return request_detail("room_unreadable", "The full current-room sign could not be read.", "Show the fixed room sign clearly and show where the tagged item is in that room.", partial_rooms, "room_candidates")

    def room_reading(label):
        room = resolve_room(label, locations)
        if room is None:
            return Reading(None, "ambiguous_room")
        reading = room_index.resolve(room)
        if room != label and reading.value:
            return Reading(reading.value, "room_number")
        if reading.value:
            return reading
        return Reading(room, "unlisted", reading.candidates)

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
                  if (read.value and read.method != "unlisted") or label in strong_labels
                  or not clear or set(read.candidates) != clear}
        return len(values) == 1

    pairs = [(v, v, v.confidence) for v in views if v.linked and v.asset_id and v.asset_id.strip()
             and v.room_id and v.room_id.strip() and v.confidence >= engine.THRESHOLD]
    if video_link and video_link.confidence >= engine.THRESHOLD:
        by_frame = {v.frame: v for v in views}
        asset_view = by_frame.get(video_link.asset_frame)
        room_view = by_frame.get(video_link.room_frame)
        if (asset_view and (asset_view.asset_id or "").strip() in asset_reads
                and room_view and (room_view.room_id or "").strip() in room_reads):
            pairs.append((asset_view, room_view, video_link.confidence))
    strong_assets = {v.asset_id.strip() for v, _, _ in pairs}
    strong_rooms = {v.room_id.strip() for _, v, _ in pairs}
    clear_assets = {asset_reads[label].value for label in strong_assets if asset_reads[label].value}
    clear_rooms = {room_reads[label].value for label in strong_rooms if room_reads[label].value}
    if (not consistent(asset_reads, clear_assets, strong_assets)
            or not consistent(room_reads, clear_rooms, strong_rooms)
            or any(v.ambiguous for v in views)):
        return unresolved("ambiguous_evidence", "The views contain competing readings.", "Isolate one tagged unit and one current-room sign in a new photo.")
    if not pairs:
        if video:
            candidate = mismatched_video_sign(service, project, purpose, views, sources, asset_reads, room_reads, delivery)
            if candidate:
                return candidate
        return unresolved("pair_unverified", "The tag could not be linked to the room sign.", "Show both in one photo, or film the sign and continue into that room to the tagged item without a cut.")
    asset_view, room_view, confidence = max(pairs, key=lambda pair: pair[2])
    observed_tag = asset_view.asset_id.strip()
    asset_read = asset_reads[observed_tag]
    observed_room = room_view.room_id.strip()
    room_read = room_reads[observed_room]
    asset_hints = asset_read.candidates or (asset_index.suggestions(observed_tag) if not asset_read.value else ())
    if not asset_read.value and asset_hints:
        return request_detail("asset_uncertain", f"The tag reads {observed_tag}. Similar project IDs exist.",
                              "Show the complete tag clearly enough to distinguish its characters.",
                              asset_hints, "asset_candidates")
    asset, room = asset_read.value or observed_tag, room_read.value or observed_room
    if delivery and asset not in delivery.asset_ids:
        report = unresolved("asset_outside_delivery", f"The asset tag reads {observed_tag}, which is outside delivery {delivery.delivery_id}.",
                            "Confirm the delivery reference or send evidence for an asset listed on that delivery.")
        report["findings"][0]["sources"].append(delivery.source.model_dump())
        return report
    allocation = next((a for a in project.allocations if a.asset_id == asset and a.purpose == purpose), None)
    details = dict(asset_id=asset, observed_asset_label=observed_tag, observed_room_label=observed_room, observed_location_id=room,
                   expected_location_id=allocation.location_id if allocation else None,
                   asset_match_method=asset_read.method, room_match_method=room_read.method)
    if allocation is None:
        known = any(a.asset_id == asset for a in project.allocations)
        code = "no_allocation" if known else "unlisted_asset"
        message = (f"No {purpose} assignment for {asset}." if known else
                   f"Asset {asset} is absent from this project's allocation records.")
        return engine.result("unknown", [engine.finding(code, message + " Verify the tag and project records.",
                                                       [sources[asset_view.frame].model_dump()], 0)], **details)
    if room_read.method == "unlisted" and room_read.candidates:
        uncertain = [candidate for candidate in room_read.candidates if not distinct_room_number(room, candidate)]
        if uncertain:
            return request_detail("room_unlisted", f"The room sign reads {observed_room}. Similar location IDs exist.",
                                  "Show the complete fixed sign so its characters can be distinguished.", uncertain, "room_candidates")
    observation = PlacementRequest(asset_id=asset, observed_location_id=room, purpose=purpose,
                                   confidence=confidence, source=sources[room_view.frame])
    result = service.placement(project.project_id, observation, exact_location=True)
    if asset_view.frame != room_view.frame:
        result["findings"][0]["sources"].insert(0, sources[asset_view.frame].model_dump())
    if delivery:
        result["findings"][0]["sources"].append(delivery.source.model_dump())
    result.update(details)
    if result["status"] == "mismatch":
        action = "installing" if purpose == "installation" else "storing"
        result["placement_guidance"] = (
            f"Check the site plan or posted signs for {allocation.location_id} before {action} the asset."
        )
    return result


def mismatched_video_sign(service, project, purpose, views, sources, asset_reads, room_reads, delivery):
    """Reject conflicting label evidence without claiming a verified room link."""
    asset_view = next(v for v in views if v.asset_id and v.asset_id.strip())
    room_views = [v for v in views if v.room_id and v.room_id.strip()]
    room_view = max(room_views, key=lambda view: view.confidence)
    asset_label, room_label = asset_view.asset_id.strip(), room_view.room_id.strip()
    asset_read, room_read = asset_reads[asset_label], room_reads[room_label]
    asset, room = asset_read.value, room_read.value
    if asset_read.method not in {"exact", "format"}:
        return None
    if delivery and asset not in delivery.asset_ids:
        return None
    allocation = next((a for a in project.allocations if a.asset_id == asset and a.purpose == purpose), None)
    if not allocation or room == allocation.location_id:
        return None

    if room_read.method == "unlisted":
        # An independently legible sign can disagree with the plan even if no asset is assigned there.
        confirmed_frames = [
            view for view in room_views
            if view.confidence >= engine.THRESHOLD and room_reads[view.room_id.strip()].value == room
        ]
        if (len(confirmed_frames) < 2 or not distinct_room_number(room, allocation.location_id)
                or any(not distinct_room_number(room, candidate) for candidate in room_read.candidates)):
            return None
    elif room_read.method not in {"exact", "format", "room_number"}:
        return None

    room_source = sources[room_view.frame]
    record_check = service.placement(project.project_id, PlacementRequest(
        asset_id=asset, purpose=purpose, observed_location_id=None, confidence=0, source=room_source,
    ))
    purpose_label = "installation" if purpose == "installation" else "storage"
    finding_sources = [sources[asset_view.frame].model_dump(), room_source.model_dump(), allocation.source.model_dump()]
    if delivery:
        finding_sources.append(delivery.source.model_dump())
    message = (f"The video shows a sign for {room}. {asset} is assigned to {allocation.location_id} for {purpose_label}. "
               f"Hold {purpose_label} and confirm the item's current room on site.")
    findings = [engine.finding("room_sign_differs", message, finding_sources, 0)]
    status = "mismatch"
    if record_check["status"] == "conflict":
        status = "conflict"
        findings.extend(f for f in record_check["findings"] if f["code"] == "records_disagree")
    return engine.result(status, findings, asset_id=asset, observed_asset_label=asset_label,
                         observed_room_label=room_label, expected_location_id=allocation.location_id,
                         room_link_verified=False, message=message if status == "mismatch" else None,
                         meeting_evidence=record_check["meeting_evidence"])
