from __future__ import annotations

from .models import Meeting, Observation, PlacementRequest, Project

THRESHOLD = 0.85


def normalize(value: str) -> str:
    return " ".join(value.upper().split())


def result(status: str, findings: list[dict], **extra) -> dict:
    return {
        "status": status,
        "requires_human_review": status != "observed_match",
        "confidence": min((f.get("confidence", 0.0) for f in findings), default=0.0),
        "confidence_note": "Heuristic evidence strength, not a calibrated probability of correctness.",
        "findings": findings,
        **extra,
    }


def finding(code: str, message: str, sources: list[dict], confidence: float = 1.0) -> dict:
    return {"code": code, "message": message, "sources": sources, "confidence": confidence}


def reconcile(project: Project, shipment_id: str, observations: list[Observation]) -> dict:
    shipment = next((s for s in project.shipments if s.shipment_id == shipment_id), None)
    if shipment is None:
        raise ValueError("Shipment is not linked to this project snapshot.")
    order = {line.line_id: line for line in project.order_lines}
    counts = {line.order_line_id: 0 for line in shipment.lines}
    counted_sources: dict[str, list[dict]] = {key: [] for key in counts}
    seen_evidence: dict[str, dict] = {}
    seen_items: dict[str, dict] = {}
    findings: list[dict] = []
    for observation in observations:
        source = observation.source.model_dump()
        if observation.evidence_id in seen_evidence:
            findings.append(finding("duplicate_evidence", "Repeated evidence was excluded from counting.", [seen_evidence[observation.evidence_id], source]))
            continue
        seen_evidence[observation.evidence_id] = source
        if observation.possible_damage:
            findings.append(finding("possible_visible_damage", "; ".join(observation.possible_damage) + ". Inspection is required; internal condition is unknown.", [source], observation.confidence))
        if observation.confidence < THRESHOLD or not observation.model:
            findings.append(finding("unreadable_or_uncertain", "Confirm the model and quantity with a clearer label photo or manual inspection.", [source], observation.confidence))
            continue
        candidates = [line for line in shipment.lines if normalize(order[line.order_line_id].model) == normalize(observation.model)]
        if len(candidates) != 1:
            code = "unexpected_model" if not candidates else "ambiguous_order_line"
            findings.append(finding(code, f"Cannot uniquely match observed model {observation.model!r} to this shipment.", [source] + [line.source.model_dump() for line in shipment.lines], observation.confidence))
            continue
        line = order[candidates[0].order_line_id]
        if observation.quantity_basis != "individual_items" or not observation.item_id or observation.visible_quantity is None:
            findings.append(finding("quantity_unverified", "A label or package count does not establish its contents. Confirm individual units and their unique item or batch identifier.", [source], observation.confidence))
            continue
        if not observation.unit or normalize(observation.unit) != normalize(line.unit):
            findings.append(finding("unit_mismatch", "Observed unit differs from the order or is unknown. No implicit box-to-item conversion was applied.", [line.source.model_dump(), source], observation.confidence))
            continue
        item_key = normalize(observation.item_id)
        if item_key in seen_items:
            findings.append(finding("duplicate_item", f"Item {observation.item_id!r} was already counted; this observation was excluded.", [seen_items[item_key], source]))
            continue
        seen_items[item_key] = source
        counts[line.line_id] += observation.visible_quantity
        counted_sources[line.line_id].append(source)

    summaries = []
    for scheduled in shipment.lines:
        line = order[scheduled.order_line_id]
        confirmed = counts[line.line_id]
        sources = [line.source.model_dump(), scheduled.source.model_dump()] + counted_sources[line.line_id]
        if scheduled.expected_quantity > line.quantity - line.previously_received:
            findings.append(finding("record_conflict", "Shipment expectation exceeds the outstanding PO quantity. Check the records.", sources))
        difference = scheduled.expected_quantity - confirmed
        if difference > 0:
            findings.append(finding("unconfirmed_quantity", f"{difference} {line.unit} of {line.model} remain unconfirmed against this shipment; absence from the submitted evidence is not proof of physical shortage.", sources))
        elif difference < 0:
            findings.append(finding("excess_observed", f"{-difference} extra {line.unit} of {line.model} were observed against this shipment.", sources))
        summaries.append({
            "order_line_id": line.line_id, "model": line.model, "unit": line.unit,
            "po_ordered": line.quantity, "previously_received": line.previously_received,
            "expected_this_shipment": scheduled.expected_quantity, "observed_confirmed": confirmed,
            "outstanding_after_observations": max(0, line.quantity - line.previously_received - confirmed),
            "sources": sources,
        })
    if not findings:
        findings.append(finding("observed_quantities_match", "Observed identities and counts match this shipment. Hidden contents, internal condition, and receipt approval have not been verified.", [source for sources in counted_sources.values() for source in sources], min((o.confidence for o in observations), default=0.0)))
    return result("needs_review" if any(f["code"] != "observed_quantities_match" for f in findings) else "observed_match", findings,
                  project_id=project.project_id, shipment_id=shipment_id, sample_data=project.sample_data,
                  observations_provenance=sorted({o.provenance for o in observations}), lines=summaries,
                  receipt_updated=False)


def check_placement(project: Project, request: PlacementRequest, *, exact_location=False) -> dict:
    allocation = next((a for a in project.allocations if a.asset_id == request.asset_id and a.purpose == request.purpose), None)
    sources = [request.source.model_dump()]
    if allocation is None:
        return result("unknown", [finding("no_allocation", "No allocation for this asset and purpose exists in the supplied project snapshot.", sources, 0.0)])
    sources.append(allocation.source.model_dump())
    if not request.observed_location_id or request.confidence < THRESHOLD:
        return result("unknown", [finding("location_unverified", "Supply a readable room/zone marker or confirm the location. Do not infer a person's location.", sources, request.confidence)])
    matches = (allocation.location_id == request.observed_location_id if exact_location else
               normalize(allocation.location_id) == normalize(request.observed_location_id))
    return result("observed_match" if matches else "mismatch", [finding(
        "location_matches" if matches else "wrong_location",
        f"Observed {request.observed_location_id}; assigned {request.purpose} location is {allocation.location_id}. This comparison relies on the supplied location observation.",
        sources, request.confidence)], project_id=project.project_id, sample_data=project.sample_data)


def decision_records(meetings: list[Meeting], asset_id: str, topic: str | None = None) -> dict:
    candidates = []
    for meeting in sorted(meetings, key=lambda m: m.occurred_at):
        segments = {s.segment_id: s for s in meeting.segments}
        for decision in meeting.decisions:
            if normalize(decision.asset_id) != normalize(asset_id) or (topic and normalize(decision.topic) != normalize(topic)):
                continue
            segment = segments[decision.segment_id]
            candidates.append({**decision.model_dump(), "meeting_id": meeting.meeting_id,
                "occurred_at": meeting.occurred_at.isoformat(), "synthetic": meeting.synthetic,
                "source": {"document_id": meeting.meeting_id, "locator": f"segment {segment.segment_id}, {segment.start_seconds:g}-{segment.end_seconds:g} seconds"}})
    if not candidates:
        return result("unknown", [finding("no_evidence", "No matching decision was found in the supplied meeting records. This does not mean it was never discussed.", [], 0.0)], decisions=[])
    replaced = {c["supersedes"] for c in candidates if c["status"] == "recorded_decision" and c["supersedes"]}
    active = [c for c in candidates if c["status"] == "recorded_decision" and c["decision_id"] not in replaced]
    values: dict[str, set[str]] = {}
    for c in active:
        values.setdefault(normalize(c["topic"]), set()).add(normalize(c["value"]))
    conflicts = any(len(v) > 1 for v in values.values())
    for c in candidates:
        c["superseded"] = c["decision_id"] in replaced
    findings = [finding("conflicting_decisions" if conflicts else "recorded_statements",
        "Conflicting recorded decisions require review." if conflicts else "Found sourced statements. Proposals are not decisions; meeting statements do not automatically override approved project records.",
        [c["source"] for c in candidates], 1.0)]
    return result("conflict" if conflicts else "evidence_found", findings, decisions=candidates)
