from __future__ import annotations

import base64
import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

import httpx
from openai import OpenAI

from site_context import ai, questions
from site_context.models import PlacementRequest, Project
from web_app import Workbench, handler_for

ROOT = Path(__file__).resolve().parents[1]
PNG = base64.b64encode(b"\x89PNG\r\n\x1a\nfixture").decode()


class GeminiTests(unittest.TestCase):
    def test_gemini_configuration_uses_separate_key_and_never_returns_it(self):
        with patch.dict(os.environ, {"SITE_CONTEXT_PROVIDER": "gemini", "GEMINI_API_KEY": "local-test-only", "OPENAI_API_KEY": "other-test-only", "SITE_CONTEXT_MODEL": "gemini-3.8-flash"}):
            self.assertEqual(ai.settings(), ("local-test-only", "gemini-3.8-flash"))
            self.assertNotIn("local-test-only", json.dumps(ai.configuration()))
        with patch.dict(os.environ, {"SITE_CONTEXT_PROVIDER": "gemini", "GEMINI_API_KEY": "", "OPENAI_API_KEY": "other-test-only"}), patch.object(ai, "OpenAI") as client:
            with self.assertRaises(ai.NotConfigured): ai.inspect_photo(PNG, "image/png")
            client.assert_not_called()

    def test_real_gemini_sdk_roundtrip_via_mock_transport(self):
        requests = []
        def respond(request):
            requests.append(request)
            return httpx.Response(200, json={"id": "mock", "object": "chat.completion", "created": 0,
                "model": "gemini-3.8-flash", "choices": [{"index": 0, "finish_reason": "stop", "message": {
                    "role": "assistant", "content": json.dumps({"model": "TEST-MODEL", "item_id": "P-01",
                    "visible_quantity": 1, "unit": "each", "quantity_basis": "individual_items", "possible_damage": [],
                    "confidence": .95, "people_visible": False, "visible_location_id": "ROOM-2"})}}],
                "usage": {"prompt_tokens": 110, "completion_tokens": 30, "total_tokens": 140}})
        factory = OpenAI
        def client(**kwargs):
            self.assertEqual(kwargs["base_url"], "https://generativelanguage.googleapis.com/v1beta/openai/")
            return factory(**kwargs, http_client=httpx.Client(transport=httpx.MockTransport(respond)))
        with patch.dict(os.environ, {"SITE_CONTEXT_PROVIDER": "gemini", "GEMINI_API_KEY": "test-key-not-live", "SITE_CONTEXT_MODEL": "gemini-3.8-flash"}), patch.object(ai, "OpenAI", side_effect=client):
            result = ai.inspect_photo(PNG, "image/png")
        self.assertEqual(result["visible_location_id"], "ROOM-2")
        self.assertEqual(result["observation"]["model"], "TEST-MODEL")
        self.assertEqual(result["metrics"]["input_tokens"], 110)
        self.assertEqual(result["metrics"]["reported_model"], "gemini-3.8-flash")
        self.assertEqual(requests[0].url.host, "generativelanguage.googleapis.com")
        self.assertEqual(requests[0].url.path, "/v1beta/openai/chat/completions")
        sent = json.loads(requests[0].content)
        self.assertEqual(sent["response_format"]["type"], "json_schema")
        self.assertEqual(sent["messages"][1]["content"][1]["type"], "image_url")

    def test_provider_server_error_gives_retry_guidance_without_exposing_provider_body(self):
        def respond(request):
            return httpx.Response(500, json={"error": {"message": "private response details"}})

        def client(**kwargs):
            return OpenAI(**kwargs, http_client=httpx.Client(transport=httpx.MockTransport(respond)))

        with patch.dict(os.environ, {"SITE_CONTEXT_PROVIDER": "gemini", "GEMINI_API_KEY": "test-key-not-live", "SITE_CONTEXT_MODEL": "gemini-3.8-flash"}), patch.object(ai, "OpenAI", side_effect=client):
            with self.assertRaisesRegex(ValueError, r"Gemini returned a server error \(HTTP 500\).*Retry") as error:
                ai.inspect_photo(PNG, "image/png")
        self.assertNotIn("private response details", str(error.exception))


class QuestionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.app = Workbench(ROOT, Path(self.tmp.name)/"test.sqlite3")
        self.service = self.app.service
        self.project = self.service.project("harbor-v1")

    def tearDown(self): self.tmp.cleanup()

    def answer(self, evidence_id="E1", quote="harbor-v1", status="supported"):
        return questions.Answer(status=status, claims=[questions.Claim(statement="This is the Harbor project.",
            citations=[questions.Citation(evidence_id=evidence_id, quote=quote)])], missing_information=[])

    def test_retrieval_is_scoped_and_reads_imported_database_not_answer_files(self):
        evidence, coverage = questions.retrieve(self.service, "harbor-v1", "Where is the pump?")
        text = json.dumps(evidence)
        self.assertNotIn("cedar-v1", text)
        self.assertNotIn("expected_status", text)
        self.assertTrue(coverage["complete_project_context"])
        imported = self.project.model_dump(mode="json")
        imported["project_id"] = "new-private-snapshot"
        imported["allocations"][0]["location_id"] = "UNIQUE-IMPORTED-ROOM"
        self.service.import_project(Project.model_validate(imported))
        evidence, _ = questions.retrieve(self.service, imported["project_id"], "Where?")
        self.assertIn("UNIQUE-IMPORTED-ROOM", json.dumps(evidence))

    def test_citations_resolve_to_server_owned_source_and_record(self):
        with patch.object(ai, "model_request", return_value=(self.answer(), {"model": "mock"})):
            result = questions.ask(self.service, "harbor-v1", "Which project is this?")
        citation = result["claims"][0]["citations"][0]
        self.assertEqual(citation["source"]["document_id"], "project:harbor-v1")
        self.assertIn(citation["quote"], citation["record_text"])

    def test_unknown_evidence_id_or_fabricated_quote_is_rejected(self):
        for eid, quote in [("NONEXISTENT", "harbor-v1"), ("E1", "a nonexistent quote")]:
            with self.subTest(eid=eid), patch.object(ai, "model_request", return_value=(self.answer(eid, quote), {})):
                result = questions.ask(self.service, "harbor-v1", "Which project?")
                self.assertEqual(result["status"], "unknown")
                self.assertEqual(result["claims"], [])

    def test_no_citations_cannot_become_supported(self):
        draft = questions.Answer(status="supported", claims=[], missing_information=[])
        with patch.object(ai, "model_request", return_value=(draft, {})):
            result = questions.ask(self.service, "harbor-v1", "Is everything good?")
        self.assertEqual(result["status"], "unknown")
        self.assertTrue(result["missing_information"])

    def test_deterministic_location_mismatch_overrides_model_match(self):
        allocation = next(a for a in self.project.allocations if a.purpose=="installation")
        with patch.object(ai, "model_request", return_value=(self.answer(), {})):
            result = questions.ask(self.service, "harbor-v1", "Is it in the right place?",
                                   asset_id=allocation.asset_id, location_id="WRONG-ROOM")
        self.assertEqual(result["status"], "mismatch")
        self.assertEqual(result["checks"][0]["status"], "mismatch")
        self.assertTrue(all(c["statement"] != "This is the Harbor project." for c in result["claims"]))

    def test_photo_asset_conflict_and_low_confidence_cannot_pass(self):
        allocation = next(a for a in self.project.allocations if a.purpose=="installation")
        photo = {"observation": {"evidence_id": "mock-photo", "provenance": "vision_model", "source": {
            "document_id": "mock-photo", "locator": "whole photo"}, "item_id": "OTHER-ASSET", "confidence": .95}}
        checks = questions.photo_checks(self.service, "harbor-v1", photo, allocation.asset_id, allocation.location_id, "installation", "")
        self.assertEqual(checks[0]["status"], "needs_review")
        photo["observation"].update(item_id=allocation.asset_id, confidence=.4)
        checks = questions.photo_checks(self.service, "harbor-v1", photo, "", allocation.location_id, "installation", "")
        self.assertEqual(checks[0]["status"], "unknown")

    def test_unusable_extraction_stops_without_question_model_call(self):
        with patch.object(ai, "model_request") as model:
            result = questions.ask(self.service, "harbor-v1", "Is this correct?", photo={"message": "Could not read the attachment."})
        model.assert_not_called()
        self.assertEqual(result["status"], "needs_review")

    def test_unknown_project_or_blank_question_never_calls_model(self):
        for project, question in [("unknown", "Where?"), ("harbor-v1", "   ")]:
            with patch.object(ai, "model_request") as model:
                with self.assertRaises(ValueError): questions.ask(self.service, project, question)
                model.assert_not_called()

    def test_upload_and_ask_persists_photo_and_returns_cited_answer(self):
        observation = {"evidence_id": "test-photo", "provenance": "vision_model",
            "source": {"document_id": "photo", "locator": "whole photo"}, "model": "DEMO-PUMP",
            "item_id": None, "visible_quantity": 1, "unit": "each", "quantity_basis": "individual_items",
            "confidence": .95, "possible_damage": []}
        with tempfile.TemporaryDirectory() as root:
            # Avoid writing test evidence to the real app's uploads.
            self.app.root = Path(root)
            with patch.object(ai, "inspect_photo", return_value={"status": "extracted_for_review", "observation": observation}), patch.object(ai, "model_request", return_value=(self.answer(), {})):
                result = self.app.post("/api/ask", {"project_id": "harbor-v1", "question": "What is the project?", "image_base64": PNG})
            self.assertTrue((self.app.root/result["photo"]["image_path"]).is_file())
            self.assertEqual(result["status"], "supported")

    def test_invalid_shipment_stops_before_photo_model_call(self):
        with patch.object(ai, "inspect_photo") as model:
            with self.assertRaises(ValueError):
                self.app.post("/api/ask", {"project_id": "harbor-v1", "question": "Check delivery", "shipment_id": "FAKE", "image_base64": PNG})
            model.assert_not_called()

    def test_video_question_extracts_frames_and_serves_the_cited_video(self):
        clip = b"\x00\x00\x00\x18ftypisom"
        payload = {"project_id": "harbor-v1", "question": "Which project?",
                   "video_base64": base64.b64encode(clip).decode()}
        self.app.root = Path(self.tmp.name)
        frames = [("video at 0.000s", "image/jpeg", b"frame")]
        facts = ai.PhotoFacts(model=None, item_id="P-01", visible_quantity=1,
                              unit="each", quantity_basis="individual_items",
                              possible_damage=[], confidence=.95, people_visible=True)
        with patch.object(ai, "settings"), patch("web_app.placement_media.video_views", return_value=frames) as decoder, \
                patch.object(ai, "model_request", side_effect=[(facts, {}), (self.answer(), {})]) as model:
            result = self.app.post("/api/ask", payload)
        decoder.assert_called_once_with(clip)
        self.assertEqual(result["status"], "supported")
        self.assertIn("data:image/jpeg;base64,", model.call_args_list[0].args[0][2]["image_url"])
        self.assertIn("unreviewed_video_extraction", model.call_args_list[1].args[0][0]["text"])
        source = result["photo"]["observation"]["source"]
        self.assertEqual(source["locator"], "sampled video frames")
        self.assertTrue(source["document_id"].endswith(".mp4"))
        self.assertEqual(self.app.asset(source["document_id"]).read_bytes(), clip)
        with self.assertRaisesRegex(ValueError, "one photo or one video"):
            self.app.post("/api/ask", {**payload, "image_base64": PNG})

    def test_ask_rejects_quicktime_uploads_before_calling_the_model(self):
        clip = base64.b64encode(b"\x00\x00\x00\x14ftypqt  ").decode()
        payload = {"project_id": "harbor-v1", "question": "Which project?", "video_base64": clip}
        with patch.object(ai, "settings"), patch.object(ai, "model_request") as model:
            with self.assertRaisesRegex(ValueError, "video/mp4"):
                self.app.post("/api/ask", {**payload, "video_mime_type": "video/quicktime"})
            with self.assertRaisesRegex(ValueError, "QuickTime MOV uploads"):
                self.app.post("/api/ask", payload)
        model.assert_not_called()

    def test_http_question_endpoint_returns_citations_and_hides_env(self):
        http = ThreadingHTTPServer(("127.0.0.1", 0), handler_for(self.app))
        thread = threading.Thread(target=http.serve_forever, daemon=True)
        thread.start()
        try:
            base = f"http://127.0.0.1:{http.server_port}"
            request = urllib.request.Request(base+"/api/ask", data=json.dumps({"project_id": "harbor-v1", "question": "Which project?"}).encode(),
                headers={"Content-Type": "application/json", "X-CSRF-Token": self.app.csrf})
            with patch.object(ai, "model_request", return_value=(self.answer(), {})):
                with urllib.request.urlopen(request, timeout=10) as response: result = json.load(response)
            self.assertEqual(result["status"], "supported")
            self.assertIn("record_text", result["claims"][0]["citations"][0])
            with self.assertRaises(urllib.error.HTTPError) as error:
                urllib.request.urlopen(base+"/files/.env", timeout=10)
            self.assertEqual(error.exception.code, 403)
        finally:
            http.shutdown(); http.server_close(); thread.join()


if __name__ == "__main__": unittest.main()
