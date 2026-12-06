import base64
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from anthropic import Anthropic
import httpx2

from site_context import ai
from web_app import ROOT, Workbench


class ClaudeTests(unittest.TestCase):
    def test_model_settings_and_structured_placement_through_claude_sdk(self):
        requests = []

        def respond(request):
            requests.append(request)
            return httpx2.Response(200, json={
                "id": "msg_test",
                "type": "message",
                "role": "assistant",
                "model": "claude-sonnet-5-5",
                "content": [{"type": "text", "text": json.dumps({
                    "views": [{
                        "frame": 0, "asset_id": "UNIT-A", "room_id": "ROOM-405",
                        "linked": True, "ambiguous": False, "confidence": 0.98,
                    }],
                })}],
                "stop_reason": "end_turn",
                "stop_sequence": None,
                "usage": {"input_tokens": 640, "output_tokens": 65},
            })

        def make_client(**kwargs):
            return Anthropic(http_client=httpx2.Client(transport=httpx2.MockTransport(respond)), **kwargs)

        with TemporaryDirectory() as root, patch.dict(os.environ, {"ANTHROPIC_API_KEY": ""}), \
                patch.object(ai, "Anthropic", side_effect=make_client):
            app = Workbench(ROOT, Path(root) / "test.sqlite3")
            settings = app.post("/api/settings", {"provider": "anthropic", "api_key": "test-only-claude-key"})
            self.assertEqual(settings, {"provider": "anthropic", "model": "claude-sonnet-5-5", "configured": True})
            self.assertFalse(requests)
            photo = base64.b64encode((ROOT / "dataset/evidence/harbor-P-0101-normal.png").read_bytes()).decode()
            report = app.post("/api/verify-material-placement", {
                "project_id": "home-lab-v1", "mime_type": "image/png", "media_base64": photo,
            })
            self.assertEqual(report["status"], "observed_match")
            self.assertEqual(report["metrics"]["provider"], "anthropic")
            self.assertEqual(report["metrics"]["input_tokens"], 640)
            self.assertEqual(report["metrics"]["reported_model"], "claude-sonnet-5-5")
            cleared = app.post("/api/settings", {"provider": "anthropic", "clear_key": True})
            self.assertFalse(cleared["configured"])

        self.assertEqual(len(requests), 1)
        request = requests[0]
        self.assertEqual(request.url.host, "api.anthropic.com")
        self.assertEqual(request.url.path, "/v1/messages")
        self.assertEqual(request.headers["authorization"], "Bearer test-only-claude-key")
        body = json.loads(request.content)
        self.assertEqual(body["output_config"]["format"]["type"], "json_schema")
        self.assertEqual(body["messages"][0]["content"][-1]["source"], {
            "type": "base64", "media_type": "image/png", "data": photo,
        })
