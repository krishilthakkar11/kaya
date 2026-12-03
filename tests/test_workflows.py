from __future__ import annotations

import base64
import copy
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx
from openai import OpenAI
from pydantic import ValidationError

from site_context import ai
from site_context.engine import check_placement, decision_records, reconcile
from site_context.models import Meeting, Observation, PlacementRequest, Project
from site_context.service import SiteService
from site_context.store import Store

ROOT = Path(__file__).resolve().parents[1]


def fixture(name):
    return json.loads((ROOT / "samples" / name).read_text(encoding="utf-8"))


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        self.project = Project.model_validate(fixture("project.json"))
        self.observations = [Observation.model_validate(o) for o in fixture("observations.json")]

    def codes(self, report):
        return {f["code"] for f in report["findings"]}

    def test_partial_po_is_not_a_short_shipment(self):
        report = reconcile(self.project, "DEMO-DELIVERY-01", self.observations)
        self.assertEqual(report["status"], "observed_match")
        self.assertEqual(report["lines"][0]["outstanding_after_observations"], 4)
        self.assertFalse(report["receipt_updated"])

    def test_unseen_dynamic_inputs_work_without_fixture_answers(self):
        data = fixture("project.json")
        data["order_lines"][0].update(model="NEW-777", quantity=77, previously_received=10)
        data["shipments"][0]["lines"][0]["expected_quantity"] = 9
        observation = self.observations[0].model_copy(update={"model": "NEW-777", "visible_quantity": 7})
        report = reconcile(Project.model_validate(data), "DEMO-DELIVERY-01", [observation])
        self.assertEqual(report["lines"][0]["outstanding_after_observations"], 60)
        self.assertIn("unconfirmed_quantity", self.codes(report))

    def test_duplicates_do_not_create_a_complete_delivery(self):
        duplicate = self.observations[0].model_copy(update={"evidence_id": "another-angle"})
        report = reconcile(self.project, "DEMO-DELIVERY-01", [self.observations[0], duplicate])
        self.assertEqual(report["lines"][0]["observed_confirmed"], 1)
        self.assertIn("duplicate_item", self.codes(report))

    def test_repeated_evidence_is_excluded(self):
        report = reconcile(self.project, "DEMO-DELIVERY-01", [self.observations[0]] * 2)
        self.assertEqual(report["lines"][0]["observed_confirmed"], 1)
        self.assertIn("duplicate_evidence", self.codes(report))

    def test_box_label_is_not_contents_verification(self):
        observation = self.observations[0].model_copy(update={"quantity_basis": "package_label", "visible_quantity": 2})
        report = reconcile(self.project, "DEMO-DELIVERY-01", [observation])
        self.assertEqual(report["lines"][0]["observed_confirmed"], 0)
        self.assertIn("quantity_unverified", self.codes(report))

    def test_uncertain_label_is_not_counted(self):
        observation = self.observations[0].model_copy(update={"confidence": 0.3})
        report = reconcile(self.project, "DEMO-DELIVERY-01", [observation])
        self.assertEqual(report["lines"][0]["observed_confirmed"], 0)
        self.assertIn("unreadable_or_uncertain", self.codes(report))

    def test_wrong_model_damage_and_units_require_review(self):
        wrong = self.observations[0].model_copy(update={"model": "OTHER", "possible_damage": ["Dented packaging"]})
        units = self.observations[1].model_copy(update={"unit": "box"})
        report = reconcile(self.project, "DEMO-DELIVERY-01", [wrong, units])
        self.assertTrue({"unexpected_model", "possible_visible_damage", "unit_mismatch"} <= self.codes(report))
        self.assertTrue(report["requires_human_review"])

    def test_storage_and_installation_are_separate(self):
        request = PlacementRequest(asset_id="P-02", purpose="installation", observed_location_id="ZONE-B",
                                   source={"document_id": "scan", "locator": "marker"}, confidence=1)
        report = check_placement(self.project, request)
        self.assertEqual(report["status"], "mismatch")
        self.assertIn("ROOM-405", report["findings"][0]["message"])

    def test_unknown_allocation_is_not_approved(self):
        request = PlacementRequest(asset_id="NEW", purpose="storage", observed_location_id="ZONE-B",
                                   source={"document_id": "scan", "locator": "marker"}, confidence=1)
        self.assertEqual(check_placement(self.project, request)["status"], "unknown")

    def test_transcript_must_support_exact_quote(self):
        data = fixture("meeting.json")
        data["decisions"][0]["quote"] = "An invented sentence"
        with self.assertRaises(ValidationError):
            Meeting.model_validate(data)

    def test_real_meetings_rejected(self):
        data = fixture("meeting.json")
        data["synthetic"] = False
        with self.assertRaises(ValidationError):
            Meeting.model_validate(data)

    def test_unknown_query_does_not_claim_never_discussed(self):
        report = decision_records([Meeting.model_validate(fixture("meeting.json"))], "NEW")
        self.assertEqual(report["status"], "unknown")
        self.assertIn("does not mean", report["findings"][0]["message"])

    def test_persistence_idempotence_conflicts_and_supersession(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "state.sqlite3"
            service = SiteService(Store(db))
            service.import_project(self.project)
            meeting = Meeting.model_validate(fixture("meeting.json"))
            service.ingest_meeting(meeting)
            service = SiteService(Store(db))  # Simulate restarting the service.
            self.assertEqual(service.ingest_meeting(meeting)["status"], "already_ingested")
            request = PlacementRequest(asset_id="P-02", purpose="storage", observed_location_id="ZONE-B",
                                       source={"document_id": "scan", "locator": "marker"}, confidence=1)
            self.assertEqual(service.placement(self.project.project_id, request)["status"], "conflict")
            newer = fixture("meeting.json")
            newer.update(meeting_id="NEW-MEETING", occurred_at="2026-12-02T09:00:00+05:30")
            newer["segments"] = [{"segment_id": "S3", "start_seconds": 1, "end_seconds": 5, "text": "Replace M1-D1: P-02 goes in ZONE-B."}]
            newer["decisions"] = [{"decision_id": "NEW-D1", "asset_id": "P-02", "topic": "storage_location", "value": "ZONE-B",
                                    "status": "recorded_decision", "segment_id": "S3", "quote": "P-02 goes in ZONE-B", "supersedes": "M1-D1"}]
            service.ingest_meeting(Meeting.model_validate(newer))
            self.assertEqual(service.placement(self.project.project_id, request)["status"], "observed_match")
            with self.assertRaises(ValueError):
                changed = self.project.model_copy(update={"order_id": "CHANGED"})
                service.import_project(changed)

    def test_conflicting_meetings_are_not_resolved_by_latest_timestamp(self):
        one = fixture("meeting.json")
        two = copy.deepcopy(one)
        two.update(meeting_id="MEETING2", occurred_at="2026-12-02T09:00:00+05:30")
        two["decisions"] = [two["decisions"][0]]
        two["decisions"][0].update(decision_id="M2-D1", value="ZONE-D", quote="P-02 is ZONE-D")
        two["segments"][0]["text"] = "The agreed location for P-02 is ZONE-D."
        report = decision_records([Meeting.model_validate(one), Meeting.model_validate(two)], "P-02", "storage_location")
        self.assertEqual(report["status"], "conflict")

    def test_proposal_does_not_override_installation_record(self):
        report = decision_records([Meeting.model_validate(fixture("meeting.json"))], "P-02", "installation_location")
        self.assertEqual(report["decisions"][0]["status"], "proposal")

    def test_ai_missing_configuration_makes_no_request(self):
        with patch.dict(os.environ, {"SITE_CONTEXT_PROVIDER": "openai", "GEMINI_API_KEY": "", "OPENAI_API_KEY": "", "SITE_CONTEXT_MODEL": ""}), patch.object(ai, "OpenAI") as client:
            with self.assertRaises(ai.NotConfigured):
                ai.inspect_photo("ignored", "image/png")
            client.assert_not_called()

    def test_ai_photo_adapter_checks_structured_output_without_a_paid_call(self):
        facts = ai.PhotoFacts(model="NEW-VALVE", item_id="UNSEEN-01", visible_quantity=1, unit="each",
                              quantity_basis="individual_items", possible_damage=[], confidence=0.95, people_visible=False)
        with patch.dict(os.environ, {"SITE_CONTEXT_PROVIDER": "openai", "GEMINI_API_KEY": "", "OPENAI_API_KEY": "test-only-not-a-real-key", "SITE_CONTEXT_MODEL": "test-model"}), patch.object(ai, "model_request", return_value=(facts, {"model": "test-model"})):
            output = ai.inspect_photo(base64.b64encode(b"\x89PNG\r\n\x1a\nfixture").decode(), "image/png")
        self.assertEqual(output["observation"]["model"], "NEW-VALVE")
        self.assertEqual(output["observation"]["provenance"], "vision_model")
        self.assertTrue(output["requires_human_review"])

    def test_real_sdk_roundtrip_using_a_mock_http_transport(self):
        captured = []

        def respond(request):
            captured.append(json.loads(request.content))
            return httpx.Response(200, json={
                "id": "resp_offline_test", "object": "response", "created_at": 0,
                "status": "completed", "model": "offline-test-model",
                "output": [{"id": "msg_test", "type": "message", "role": "assistant", "status": "completed",
                            "content": [{"type": "output_text", "annotations": [], "text": json.dumps({
                                "model": "UNSEEN-MODEL", "item_id": "UNSEEN-ITEM", "visible_quantity": 1,
                                "unit": "each", "quantity_basis": "individual_items", "possible_damage": [],
                                "confidence": 0.91, "people_visible": False})}]}],
                "usage": {"input_tokens": 100, "output_tokens": 50, "total_tokens": 150,
                          "input_tokens_details": {"cached_tokens": 0}, "output_tokens_details": {"reasoning_tokens": 0}}
            })

        client = OpenAI(api_key="offline-test-key", http_client=httpx.Client(transport=httpx.MockTransport(respond)))
        with patch.dict(os.environ, {"SITE_CONTEXT_PROVIDER": "openai", "GEMINI_API_KEY": "", "OPENAI_API_KEY": "offline-test-key", "SITE_CONTEXT_MODEL": "offline-test-model"}), patch.object(ai, "OpenAI", return_value=client):
            output = ai.inspect_photo(base64.b64encode(b"\x89PNG\r\n\x1a\nfixture").decode(), "image/png")
        self.assertEqual(output["observation"]["model"], "UNSEEN-MODEL")
        self.assertEqual(output["metrics"]["input_tokens"], 100)
        self.assertFalse(captured[0]["store"])
        self.assertEqual(captured[0]["text"]["format"]["type"], "json_schema")


if __name__ == "__main__":
    unittest.main()
