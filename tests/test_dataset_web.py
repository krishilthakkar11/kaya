from __future__ import annotations

import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
import wave
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from site_context.dataset import Dataset
from site_context.models import Meeting, Project
from web_app import Workbench, handler_for

ROOT=Path(__file__).resolve().parents[1]


class CorpusTests(unittest.TestCase):
    def test_records_media_and_transcript_times_are_linked(self):
        dataset=Dataset(ROOT)
        projects={p["id"] for p in dataset.manifest["projects"]}
        dev={s["project_id"] for s in dataset.scenarios if s["split"]=="development"}
        evaluation={s["project_id"] for s in dataset.scenarios if s["split"]=="evaluation"}
        self.assertFalse(dev & evaluation)
        for entry in dataset.manifest["projects"]:
            Project.model_validate(dataset.read(entry["record"]))
            for asset in entry["documents"]+[entry["site_plan"]]: self.assertTrue((ROOT/asset).is_file())
        for entry in dataset.manifest["meetings"]:
            meeting=Meeting.model_validate(dataset.read(entry["record"]))
            self.assertIn(meeting.project_id,projects)
            if entry.get("media_type")=="synthetic_text":
                self.assertIsNone(entry["audio"])
                self.assertTrue(meeting.synthetic)
                continue
            self.assertIsNotNone(entry["audio"])
            with wave.open(str(ROOT/entry["audio"]),"rb") as audio:
                duration=audio.getnframes()/audio.getframerate()
            self.assertLessEqual(max(s.end_seconds for s in meeting.segments),duration+.01)
            self.assertTrue(all(meeting.segments[i].end_seconds<=meeting.segments[i+1].start_seconds for i in range(len(meeting.segments)-1)))

    def test_every_scenario_matches_independently_authored_expectations(self):
        dataset=Dataset(ROOT)
        answers={a["scenario_id"]:a for a in dataset.read("dataset/expected/answers.json")}
        for case in dataset.scenarios:
            with self.subTest(case=case["id"]):
                result=dataset.execute(case["id"])
                self.assertEqual(result["status"],answers[case["id"]]["expected_status"])
                codes={f["code"] for f in result["findings"]}
                self.assertTrue(set(answers[case["id"]]["required_codes"])<=codes)
                for asset in case["media"]: self.assertTrue((ROOT/asset).is_file())


class WebTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory()
        cls.app=Workbench(ROOT,Path(cls.tmp.name)/"test.sqlite3")
        cls.http=ThreadingHTTPServer(("127.0.0.1",0),handler_for(cls.app))
        cls.thread=threading.Thread(target=cls.http.serve_forever,daemon=True)
        cls.thread.start()
        cls.base=f"http://127.0.0.1:{cls.http.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.http.shutdown(); cls.http.server_close(); cls.tmp.cleanup()

    def request(self,path,payload=None,csrf=True,origin=None):
        headers={}
        if payload is not None:
            headers["Content-Type"]="application/json"
            if csrf: headers["X-CSRF-Token"]=self.app.csrf
        if origin: headers["Origin"]=origin
        request=urllib.request.Request(self.base+path,data=json.dumps(payload).encode() if payload is not None else None,headers=headers)
        return urllib.request.urlopen(request,timeout=20)

    def test_page_and_bootstrap_do_not_disclose_keys_or_answers(self):
        with patch.dict("os.environ",{"SITE_CONTEXT_PROVIDER":"gemini","GEMINI_API_KEY":"not-a-real-secret-test","SITE_CONTEXT_MODEL":"test-model"}):
            with self.request("/api/bootstrap") as response: raw=response.read().decode()
        self.assertNotIn("not-a-real-secret-test",raw)
        self.assertNotIn("expected_status",raw)
        with self.request("/") as response:
            self.assertEqual(response.status,200)
            self.assertIn(b"Site Context",response.read())

    def test_fixtures_do_not_call_ai(self):
        with patch("site_context.ai.model_request") as model:
            with self.request("/api/scenario",{"scenario_id":"harbor-v1-delivery-match"}) as response:
                self.assertEqual(json.load(response)["status"],"observed_match")
            model.assert_not_called()

    def test_assets_are_available_but_secrets_and_answer_files_are_not(self):
        with self.request("/files/dataset/evidence/harbor-P-0101-normal.png") as response:
            self.assertEqual(response.headers["Content-Type"],"image/png")
        for path in ["/files/.env","/files/dataset/expected/answers.json","/files/runtime/web.sqlite3","/files/../.env"]:
            with self.subTest(path=path),self.assertRaises(urllib.error.HTTPError) as caught:
                self.request(path)
            self.assertEqual(caught.exception.code,403)

    def test_cross_origin_and_missing_csrf_mutations_are_rejected(self):
        for kwargs in [{"csrf":False},{"origin":"https://unrelated.example"}]:
            with self.assertRaises(urllib.error.HTTPError) as caught:
                self.request("/api/evaluate",{},**kwargs)
            self.assertEqual(caught.exception.code,403)

    def test_invalid_input_returns_a_useful_error(self):
        with self.assertRaises(urllib.error.HTTPError) as caught:
            self.request("/api/project",{"project":{"project_id":"broken"}})
        self.assertEqual(caught.exception.code,400)
        body=json.load(caught.exception)
        self.assertIn("details",body)

    def test_audio_range_requests_support_timestamp_seeking(self):
        request=urllib.request.Request(self.base+"/files/dataset/audio/harbor.wav",headers={"Range":"bytes=0-99"})
        with urllib.request.urlopen(request,timeout=10) as response:
            self.assertEqual(response.status,206)
            self.assertEqual(len(response.read()),100)
            self.assertTrue(response.headers["Content-Range"].startswith("bytes 0-99/"))


if __name__=="__main__": unittest.main()
