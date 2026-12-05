from __future__ import annotations

import json
import time

from . import engine
from .models import Meeting, Observation, PlacementRequest, Project, Requirement
from .store import Store


class SiteService:
    def __init__(self, store: Store):
        self.store = store

    def run(self, name, operation):
        started = time.perf_counter()
        try:
            output = operation()
            output["elapsed_seconds"] = round(time.perf_counter() - started, 4)
            self.store.log(name, output.get("status", "ok"), {"elapsed_seconds": output["elapsed_seconds"]})
            return output
        except Exception as error:
            # Log the exception class, not request bodies, images or credentials.
            self.store.log(name, "error", {"type": type(error).__name__})
            raise

    def import_project(self, project: Project):
        inserted = self.store.put("project", project.project_id, project.model_dump(mode="json"))
        return {"status": "imported" if inserted else "already_imported", "project_id": project.project_id,
                "sample_data": project.sample_data, "requires_human_review": False}

    def project(self, project_id: str):
        return Project.model_validate(self.store.get("project", project_id))

    def meetings(self, project_id: str):
        return [Meeting.model_validate(m) for m in self.store.all("meeting") if m["project_id"] == project_id]

    def requirements(self, project_id: str):
        self.project(project_id)
        return [Requirement.model_validate(r) for r in self.store.all("requirement") if r["project_id"] == project_id]

    def import_requirement(self, requirement: Requirement):
        self.project(requirement.project_id)
        inserted = self.store.put("requirement", json.dumps([requirement.project_id, requirement.requirement_id]), requirement.model_dump(mode="json"))
        return {"status": "imported" if inserted else "already_imported", "requirement_id": requirement.requirement_id,
                "project_id": requirement.project_id, "requires_human_review": False}

    def ingest_meeting(self, meeting: Meeting):
        self.project(meeting.project_id)
        existing = self.meetings(meeting.project_id)
        prior = {d.decision_id: (m, d) for m in existing for d in m.decisions}
        for decision in meeting.decisions:
            if decision.decision_id in prior and prior[decision.decision_id][0].meeting_id != meeting.meeting_id:
                raise ValueError("Decision IDs must be unique across the project's meetings.")
            if decision.supersedes:
                target = prior.get(decision.supersedes)
                if not target or target[0].occurred_at >= meeting.occurred_at:
                    raise ValueError("Supersession requires a previously ingested, earlier decision.")
                if target[1].asset_id != decision.asset_id or target[1].topic != decision.topic or target[1].status != "recorded_decision" or decision.status != "recorded_decision":
                    raise ValueError("Only a recorded decision on the same asset and topic can replace another.")
        inserted = self.store.put("meeting", json.dumps([meeting.project_id, meeting.meeting_id]), meeting.model_dump(mode="json"))
        return {"status": "ingested" if inserted else "already_ingested", "meeting_id": meeting.meeting_id,
                "synthetic": True, "decisions": len(meeting.decisions), "requires_human_review": True}

    def reconcile(self, project_id: str, shipment_id: str, observations: list[Observation]):
        return engine.reconcile(self.project(project_id), shipment_id, observations)

    def placement(self, project_id: str, observation: PlacementRequest, *, exact_location=False):
        output = engine.check_placement(self.project(project_id), observation, exact_location=exact_location)
        topic = f"{observation.purpose}_location"
        memory = engine.decision_records(self.meetings(project_id), observation.asset_id, topic)
        output["meeting_evidence"] = memory
        if memory["decisions"]:
            allocation = next((a for a in self.project(project_id).allocations if a.asset_id == observation.asset_id and a.purpose == observation.purpose), None)
            current = [d for d in memory["decisions"] if d["status"] == "recorded_decision" and not d["superseded"]]
            conflicting = memory["status"] == "conflict" or (allocation and any(engine.normalize(d["value"]) != engine.normalize(allocation.location_id) for d in current))
            if conflicting:
                output["status"] = "conflict"
                output["requires_human_review"] = True
                output["findings"].append(engine.finding("records_disagree", "Meeting evidence and project allocation need reconciliation. Neither has been silently overwritten.", [d["source"] for d in current]))
        return output

    def decisions(self, project_id: str, asset_id: str, topic: str | None):
        self.project(project_id)
        return engine.decision_records(self.meetings(project_id), asset_id, topic)
