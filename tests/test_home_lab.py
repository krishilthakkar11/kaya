from __future__ import annotations
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from site_context import ai, questions
from site_context.models import Project
from web_app import Workbench
from tools.evaluate_home_lab import evaluate

ROOT=Path(__file__).resolve().parents[1]


class HomeLabTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.app=Workbench(ROOT,Path(self.tmp.name)/"test.sqlite3")
        self.service=self.app.service

    def tearDown(self):self.tmp.cleanup()

    def photo(self,asset="UNIT-A",room="ROOM-405",**extra):
        return {"observation":{"evidence_id":"test","provenance":"synthetic_fixture","source":{
            "document_id":"test-photo","locator":"whole frame"},"item_id":asset,"model":"DEMO-PUMP","confidence":.98},
            "visible_location_id":room,**extra}

    def test_all_twenty_reviewed_cases_match_without_model_calls(self):
        with patch.object(ai,"model_request") as model:result=evaluate(ROOT)
        model.assert_not_called();self.assertEqual(result["passed"],20);self.assertEqual(result["total"],20)

    def test_same_photo_changes_with_selected_project_records(self):
        first=questions.photo_checks(self.service,"home-lab-v1",self.photo(),"","","installation","","placement")
        changed=questions.photo_checks(self.service,"home-lab-changed-v2",self.photo(),"","","installation","","placement")
        self.assertEqual(first[0]["status"],"observed_match");self.assertEqual(changed[0]["status"],"mismatch")

    def test_missing_and_ambiguous_evidence_cannot_become_a_match(self):
        for photo in [self.photo(asset=None),self.photo(room=None),self.photo(placement_identity_ambiguous=True),self.photo(placement_location_ambiguous=True)]:
            with self.subTest(photo=photo):
                checks=questions.photo_checks(self.service,"home-lab-v1",photo,"","","installation","","placement")
                self.assertEqual(checks[0]["status"],"unknown")
                self.assertEqual(checks[0]["findings"][0]["code"],"placement_evidence_missing")

    def test_unseen_asset_and_room_work_without_case_specific_logic(self):
        data=self.service.project("home-lab-v1").model_dump(mode="json")
        data["project_id"]="unseen-home-project"
        data["allocations"]=[{**data["allocations"][0],"asset_id":"NEW-UNIT-928","location_id":"NEW-ROOM-701"}]
        self.service.import_project(Project.model_validate(data))
        checks=questions.photo_checks(self.service,data["project_id"],self.photo("NEW-UNIT-928","NEW-ROOM-701"),"","","installation","","placement")
        self.assertEqual(checks[0]["status"],"observed_match")

    def test_question_status_cannot_override_missing_location_evidence(self):
        answer=questions.Answer(status="supported",claims=[questions.Claim(statement="This project is recorded.",citations=[questions.Citation(evidence_id="E1",quote="home-lab-v1")])],missing_information=[])
        with patch.object(ai,"model_request",return_value=(answer,{})):
            result=questions.ask(self.service,"home-lab-v1","Is this in the right place?",self.photo(room=None),check_type="placement")
        self.assertEqual(result["status"],"unknown")
        self.assertNotIn("This project is recorded.",[c["statement"] for c in result["claims"]])

    def test_home_records_and_guide_are_available_but_answer_key_is_private(self):
        bootstrap=self.app.bootstrap()
        self.assertEqual(bootstrap["home_lab"]["project_id"],"home-lab-v1")
        self.assertEqual(len(self.service.project("home-lab-v1").allocations),2)
        self.assertEqual(self.service.requirements("home-lab-v1"),[])
        self.assertTrue(self.app.asset("web/home-lab.html").is_file())
        self.assertTrue(self.app.asset("dataset/documents/home-lab-printable-labels.pdf").is_file())
        for path in ["dataset/home-lab/expected/answers.json","dataset/home-lab/photo-cases.json"]:
            with self.assertRaises(ValueError):self.app.asset(path)
        data=json.dumps(bootstrap)
        self.assertNotIn("expected_status",data)
        self.assertNotIn("reviewed_photo_fixture",data)


if __name__=="__main__":unittest.main()
