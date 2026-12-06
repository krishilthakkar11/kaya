"""MCP entry point. Writes protocol traffic only to stdout."""
from __future__ import annotations

import argparse
import os
from pathlib import Path
from typing import Any

from mcp.server.fastmcp import FastMCP
from dotenv import load_dotenv

from site_context import ai, questions, placement_media
from site_context.models import DeliveryLookup, DeliveryReference, Meeting, Observation, PlacementRequest, Project, Segment, Requirement
from site_context.service import SiteService
from site_context.store import Store

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env", override=False)
service = SiteService(Store(Path(os.environ.get("SITE_CONTEXT_DB", ROOT / "runtime" / "site-context.sqlite3"))))
mcp = FastMCP("Site Context", host="127.0.0.1", port=8765,
              instructions="Check construction evidence against supplied records. Never approve receipt, installation, or safety. Synthetic data must remain labelled. Unknown evidence must stay unknown.")


@mcp.tool()
def capabilities() -> dict[str, Any]:
    """Describe live capabilities and limitations; no AI call or secrets returned."""
    config = ai.configuration()
    return {
        "name": "Site Context prototype", "model_configured": config["configured"],
        "provider": config["provider"], "model": config["model"],
        "offline": ["import_project", "import_delivery_reference", "resolve_delivery_reference", "import_requirement",
                    "reconcile_delivery", "check_placement", "ingest_meeting", "find_decisions"],
        "requires_model": ["inspect_photo", "extract_meeting_decisions", "ask_project", "verify_material_placement"],
        "not_implemented": ["raw PDF parsing", "audio transcription", "joining live meetings", "Kaya production connector"],
        "web_workbench": "Run Start Web.cmd to open the local testing interface on port 8766.",
        "meeting_policy": "Synthetic transcripts only in the hackathon prototype.",
        "approval": "All consequential approvals remain with a human.",
    }


@mcp.tool()
def resolve_delivery_reference(reference: DeliveryLookup) -> dict[str, Any]:
    """Resolve a supervisor's client name, date, project, team, shipment or delivery reference to a single delivery.
    Pass only known details, using YYYY-MM-DD for dates. Ask for clarification if multiple deliveries match.
    If resolved, use its project_id and delivery_id to verify each asset with the relevant media. The lookup does not verify placement."""
    return service.run("resolve_delivery_reference", lambda: service.resolve_delivery_reference(reference))


@mcp.tool()
def import_delivery_reference(reference: DeliveryReference) -> dict[str, Any]:
    """Link a sourced client and delivery record to an existing project, shipment, and allocated assets."""
    return service.run("import_delivery_reference", lambda: service.import_delivery_reference(reference))


@mcp.tool()
def verify_material_placement(request: placement_media.MediaPlacementRequest) -> dict[str, Any]:
    """Check one tagged asset and its visible room. Pass the resolved delivery_id to restrict the check to that delivery's assets.
    For provide_evidence, pass the returned follow_up_id and the same project, assignment and delivery with one replacement photo or clip.
    A match verifies the observed asset's placement only."""
    return service.run("verify_material_placement", lambda: placement_media.verify(service, request))


@mcp.tool()
def import_project(project: Project) -> dict[str, Any]:
    """Import an immutable structured project snapshot. Repeating identical input is idempotent."""
    return service.run("import_project", lambda: service.import_project(project))


@mcp.tool()
def import_requirement(requirement: Requirement) -> dict[str, Any]:
    """Store a sourced, project-scoped expected condition as data. It is not proof of an observed state."""
    return service.run("import_requirement", lambda: service.import_requirement(requirement))


@mcp.tool()
def reconcile_delivery(project_id: str, shipment_id: str, observations: list[Observation]) -> dict[str, Any]:
    """Compare observed items with the selected shipment and PO. Observations are supplied evidence, not automatic receipt approval."""
    return service.run("reconcile_delivery", lambda: service.reconcile(project_id, shipment_id, observations))


@mcp.tool()
def check_placement(project_id: str, observation: PlacementRequest) -> dict[str, Any]:
    """Compare an asset's observed location with storage/installation allocation and flag conflicting meeting evidence."""
    return service.run("check_placement", lambda: service.placement(project_id, observation))


@mcp.tool()
def ingest_meeting(meeting: Meeting) -> dict[str, Any]:
    """Persist a synthetic timestamped transcript with reviewed decision annotations and exact quote citations."""
    return service.run("ingest_meeting", lambda: service.ingest_meeting(meeting))


@mcp.tool()
def find_decisions(project_id: str, asset_id: str, topic: str | None = None) -> dict[str, Any]:
    """Retrieve exact asset/topic decision evidence, preserving proposals, explicit supersession and conflicts."""
    return service.run("find_decisions", lambda: service.decisions(project_id, asset_id, topic))


@mcp.tool()
def inspect_photo(image_base64: str, mime_type: str) -> dict[str, Any]:
    """Use the configured paid model to extract one photo's observations. Input is image bytes, never an arbitrary local file path."""
    return service.run("inspect_photo", lambda: ai.inspect_photo(image_base64, mime_type))


@mcp.tool()
def extract_meeting_decisions(meeting_id: str, project_id: str, occurred_at: str, synthetic: bool, segments: list[Segment]) -> dict[str, Any]:
    """Use the configured model on a synthetic timestamped transcript. Returns a draft; does not ingest it or join/record a call."""
    if not synthetic:
        raise ValueError("This prototype accepts synthetic meetings only.")
    return service.run("extract_meeting_decisions", lambda: ai.extract_meeting(meeting_id, project_id, occurred_at, segments))


@mcp.tool()
def ask_project(request: questions.AskRequest) -> dict[str, Any]:
    """Answer from one project's records with validated citations and optional photo or MP4 evidence."""
    service.project(request.project_id)
    if request.shipment_id and request.shipment_id not in {s.shipment_id for s in service.project(request.project_id).shipments}:
        raise ValueError("Unknown shipment for this project.")
    if not request.question.strip(): raise ValueError("Enter a project question.")
    if request.image_base64 and request.video_base64:
        raise ValueError("Attach one photo or one video per question.")

    def answer():
        requirements = [r.model_dump() for r in service.requirements(request.project_id)]
        photo = None
        if request.image_base64:
            photo = ai.inspect_photo(request.image_base64, request.mime_type, requirements)
        elif request.video_base64:
            digest, frames = placement_media.evidence_views(placement_media.MediaPlacementRequest(
                project_id=request.project_id, mime_type="video/mp4", media_base64=request.video_base64,
            ))
            photo = ai.inspect_video_frames(frames, digest, requirements)
        return questions.ask(service, request.project_id, request.question, photo,
                             request.asset_id, request.location_id, request.purpose, request.shipment_id, request.check_type)

    return service.run("ask_project", answer)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--transport", choices=["stdio", "streamable-http"], default="stdio")
    options = parser.parse_args()
    mcp.run(transport=options.transport)
