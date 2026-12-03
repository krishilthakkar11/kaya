"""Regression: pre-encoded JSON file bytes must not be serialized again."""
import json
import os
import tempfile
import threading
import unittest
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

from web_app import Workbench, handler_for

ROOT=Path(os.environ.get("KAYA_TEST_ROOT",Path(__file__).resolve().parents[1]))


class JsonAssetTests(unittest.TestCase):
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
        cls.http.shutdown();cls.http.server_close();cls.tmp.cleanup()

    def fetch_json(self,path):
        with urllib.request.urlopen(self.base+path,timeout=5) as response:
            self.assertEqual(response.status,200)
            self.assertIn("application/json",response.headers["Content-Type"])
            return json.load(response)

    def test_bootstrap_then_initial_meeting_load(self):
        bootstrap=self.fetch_json("/api/bootstrap")
        meeting_path=bootstrap["manifest"]["meetings"][0]["record"]
        meeting=self.fetch_json("/files/"+meeting_path)
        self.assertIsInstance(meeting,dict)
        self.assertTrue(meeting["segments"])

    def test_project_source_file_stays_a_json_object(self):
        project=self.fetch_json("/files/dataset/projects/harbor.json")
        self.assertEqual(project["project_id"],"harbor-v1")

    def test_original_sample_array_stays_a_json_array(self):
        observations=self.fetch_json("/files/samples/observations.json")
        self.assertIsInstance(observations,list)

    def test_all_packaged_project_and_meeting_json_files_are_readable(self):
        manifest=self.app.dataset.manifest
        for entry in manifest["projects"]+manifest["meetings"]:
            with self.subTest(path=entry["record"]):
                self.assertIsInstance(self.fetch_json("/files/"+entry["record"]),dict)


if __name__=="__main__":unittest.main()
