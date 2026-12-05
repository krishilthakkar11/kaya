from __future__ import annotations

import json
import tempfile
from pathlib import Path

from .models import DeliveryReference, Meeting, Observation, PlacementRequest, Project
from .service import SiteService
from .store import Store


class Dataset:
    def __init__(self, root: Path):
        self.root=root
        self.manifest=self.read("dataset/manifest.json")
        self.scenarios=self.read("dataset/scenarios.json")
        # Optional home kit is kept separate from the original evaluation corpus.
        home_path=root/"dataset/home-lab/manifest.json"
        self.home_lab=self.read("dataset/home-lab/manifest.json") if home_path.is_file() else None
        if self.home_lab:
            self.manifest["projects"].extend(self.home_lab["projects"])
            self.manifest["meetings"].extend(self.home_lab["meetings"])
            self.manifest["counts"]["projects"]=len(self.manifest["projects"])

    def read(self, relative):
        path=(self.root/relative).resolve()
        if not path.is_relative_to((self.root/"dataset").resolve()):
            raise ValueError("Invalid dataset reference.")
        return json.loads(path.read_text(encoding="utf-8"))

    def project_record(self, project_id):
        item=next((p for p in self.manifest["projects"] if p["id"]==project_id),None)
        if item is None: raise ValueError("Unknown sample project.")
        return Project.model_validate(self.read(item["record"]))

    def seed(self, service):
        for item in self.manifest["projects"]:
            service.import_project(self.project_record(item["id"]))
        if self.home_lab:
            for record in self.read("dataset/projects/delivery-reference-samples.json"):
                service.import_delivery_reference(DeliveryReference.model_validate(record))
        for item in self.manifest["meetings"]:
            if item.get("default"):
                service.ingest_meeting(Meeting.model_validate(self.read(item["record"])))

    def execute(self, case_id):
        case=next((s for s in self.scenarios if s["id"]==case_id),None)
        if case is None: raise ValueError("Unknown test case.")
        # Isolate scenario-specific decisions so testing one case cannot change another.
        with tempfile.TemporaryDirectory(prefix="site-context-case-") as tmp:
            service=SiteService(Store(Path(tmp)/"case.sqlite3"))
            service.import_project(self.project_record(case["project_id"]))
            for meeting in self.manifest["meetings"]:
                if meeting["project_id"]==case["project_id"] and meeting.get("default"):
                    service.ingest_meeting(Meeting.model_validate(self.read(meeting["record"])))
            for relative in case["payload"].get("extra_meetings",[]):
                service.ingest_meeting(Meeting.model_validate(self.read(relative)))
            args=case["payload"]
            if case["kind"]=="delivery":
                output=service.run("reconcile_delivery",lambda:service.reconcile(case["project_id"],args["shipment_id"],[Observation.model_validate(o) for o in args["observations"]]))
            elif case["kind"]=="placement":
                output=service.run("check_placement",lambda:service.placement(case["project_id"],PlacementRequest.model_validate(args["observation"])))
            else:
                output=service.run("find_decisions",lambda:service.decisions(case["project_id"],args["asset_id"],args.get("topic")))
        output["execution_mode"]="reviewed_synthetic_fixtures"
        output["scenario_id"]=case_id
        return output

    def evaluate(self):
        answers={a["scenario_id"]:a for a in self.read("dataset/expected/answers.json")}
        reports=[]
        for case in self.scenarios:
            if case["split"]!="evaluation": continue
            actual=self.execute(case["id"])
            expected=answers[case["id"]]
            codes={f["code"] for f in actual["findings"]}
            reports.append({"scenario_id":case["id"],"title":case["title"],"status":actual["status"],
              "passed":actual["status"]==expected["expected_status"] and set(expected["required_codes"])<=codes})
        return {"passed":sum(r["passed"] for r in reports),"total":len(reports),"cases":reports,
          "note":"Deterministic workflow regression on reserved synthetic projects. This is not a vision-model accuracy score; no AI API is called."}
