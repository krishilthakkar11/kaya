from __future__ import annotations

import base64
import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from site_context import ai, questions
from site_context.models import Requirement
from site_context.service import SiteService
from site_context.store import Store
from web_app import Workbench

ROOT = Path(__file__).resolve().parents[1]


class RequirementTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name)/"test.sqlite3"
        self.app = Workbench(ROOT, self.db)
        self.service = self.app.service
        self.requirement = Requirement(requirement_id="indicator-rule-v1", project_id="harbor-v1",
            subject="pressure gauge", statement="The indicator should be inside the green band.",
            source={"document_id": "test-requirement-record", "locator": "/statement"})

    def tearDown(self): self.tmp.cleanup()

    def photo(self, status, confidence=.96):
        return {"observation": {"evidence_id": "photo", "provenance": "vision_model", "source": {
            "document_id": "photo", "locator": "whole image"}, "confidence": confidence}, "conditions": [{
                "requirement_id": self.requirement.requirement_id, "status": status,
                "visual_evidence": "The indicator and coloured band are visible.", "confidence": confidence}]}

    def test_requirements_persist_idempotently_without_changing_project_snapshot(self):
        before = self.service.project("harbor-v1").model_dump()
        self.assertEqual(self.service.import_requirement(self.requirement)["status"], "imported")
        self.assertEqual(self.service.import_requirement(self.requirement)["status"], "already_imported")
        reopened = SiteService(Store(self.db))
        self.assertEqual(reopened.requirements("harbor-v1")[0].statement, self.requirement.statement)
        self.assertEqual(reopened.project("harbor-v1").model_dump(), before)
        changed = self.requirement.model_copy(update={"statement": "A different expected state."})
        with self.assertRaises(ValueError): self.service.import_requirement(changed)

    def test_retrieval_reads_actual_requirement_and_is_scoped_to_project(self):
        self.service.import_requirement(self.requirement)
        evidence, _ = questions.retrieve(self.service, "harbor-v1", "Is this proper?")
        self.assertIn(self.requirement.statement, json.dumps(evidence))
        self.assertTrue(any(e["kind"]=="requirement" for e in evidence))
        other, _ = questions.retrieve(self.service, "cedar-v1", "Is this proper?")
        self.assertNotIn(self.requirement.statement, json.dumps(other))

    def test_import_endpoint_accepts_arbitrary_requirement_data(self):
        result = self.app.post("/api/requirement", {"requirement": self.requirement.model_dump()})
        self.assertEqual(result["status"], "imported")
        self.assertEqual(self.app.bootstrap()["requirements"][0]["statement"], self.requirement.statement)
        invalid = self.requirement.model_copy(update={"project_id": "missing-project"})
        with self.assertRaises(ValueError): self.app.post("/api/requirement", {"requirement": invalid.model_dump()})

    def test_visible_condition_matches_mismatches_and_unreadable_are_distinct(self):
        self.service.import_requirement(self.requirement)
        for state, confidence, expected in [("matches",.96,"observed_match"), ("mismatch",.96,"mismatch"),
                ("unknown",.96,"unknown"), ("matches",.4,"unknown"), ("not_applicable",.4,"unknown")]:
            with self.subTest(state=state,confidence=confidence):
                checks = questions.photo_checks(self.service,"harbor-v1",self.photo(state,confidence),"","","installation","")
                self.assertEqual(checks[0]["status"],expected)
                self.assertIn(self.requirement.source.model_dump(),checks[0]["findings"][0]["sources"])
        self.assertEqual(questions.photo_checks(self.service,"harbor-v1",self.photo("not_applicable"),"","","installation",""),[])
        missing=self.photo("matches"); missing["conditions"]=[]
        self.assertEqual(questions.photo_checks(self.service,"harbor-v1",missing,"","","installation","")[0]["status"],"unknown")

    def test_generic_photo_extraction_uses_supplied_data_and_returns_conditions(self):
        facts = ai.PhotoFacts(model=None,item_id=None,visible_quantity=1,unit="each",quantity_basis="individual_items",
            possible_damage=[],confidence=.95,people_visible=False,conditions=[ai.ConditionFact(
                requirement_id=self.requirement.requirement_id,status="mismatch",visual_evidence="The indicator is outside the band.",confidence=.95)])
        data=[self.requirement.model_dump()]
        with patch.object(ai,"settings",return_value=("test","mock")),patch.object(ai,"model_request",return_value=(facts,{})) as request:
            result=ai.inspect_photo(base64.b64encode(b"\x89PNG\r\n\x1a\nfixture").decode(),"image/png",data)
        self.assertIn(self.requirement.statement,request.call_args.args[0][0]["text"])
        self.assertEqual(result["conditions"][0]["status"],"mismatch")
        facts.conditions[0].requirement_id="invented-rule"
        with patch.object(ai,"settings",return_value=("test","mock")),patch.object(ai,"model_request",return_value=(facts,{})):
            with self.assertRaises(ValueError): ai.inspect_photo(base64.b64encode(b"\x89PNG\r\n\x1a\nfixture").decode(),"image/png",data)

    def test_opaque_photo_cannot_become_supported_from_requirement_alone(self):
        self.service.import_requirement(self.requirement)
        answer=questions.Answer(status="supported",claims=[questions.Claim(statement="This is the project.",
            citations=[questions.Citation(evidence_id="E1",quote="harbor-v1")])],missing_information=[])
        with patch.object(ai,"model_request",return_value=(answer,{})):
            result=questions.ask(self.service,"harbor-v1","Is this proper?",self.photo("unknown"))
        self.assertEqual(result["status"],"unknown")
        self.assertTrue(result["checks"])


if __name__ == "__main__": unittest.main()
