"""Check reviewed structured observations, not images. Makes no model calls."""
from __future__ import annotations
import json
import sys
import tempfile
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from site_context.dataset import Dataset
from site_context.questions import photo_checks
from site_context.service import SiteService
from site_context.store import Store


def evaluate(root=ROOT):
    cases=json.loads((root/"dataset/home-lab/photo-cases.json").read_text())
    answers={a["id"]:a for a in json.loads((root/"dataset/home-lab/expected/answers.json").read_text())}
    results=[]
    with tempfile.TemporaryDirectory() as tmp:
        service=SiteService(Store(Path(tmp)/"test.sqlite3"));Dataset(root).seed(service)
        for case in cases:
            body=case["request"];expected=answers[case["id"]]
            checks=photo_checks(service,body["project_id"],expected["reviewed_photo_fixture"],body.get("asset_id",""),
                body.get("location_id",""),body["purpose"],"",body["check_type"])
            actual=next((s for s in ["conflict","mismatch","needs_review","unknown"] if any(c["status"]==s for c in checks)),"observed_match" if checks else "unknown")
            results.append({"id":case["id"],"expected":expected["expected_status"],"actual":actual,"passed":actual==expected["expected_status"]})
    return {"mode":"reviewed structured observations; no image analysis or API calls", "passed":sum(r["passed"] for r in results),"total":len(results),"cases":results}


if __name__=="__main__":
    report=evaluate();(ROOT/"runtime").mkdir(exist_ok=True)
    (ROOT/"runtime/home-lab-offline-report.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
    print(json.dumps(report,indent=2));sys.exit(0 if report["passed"]==report["total"] else 1)
