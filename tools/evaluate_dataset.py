"""No AI calls: compare reserved scenarios with independently authored outcomes."""
import json
import sys
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from site_context.dataset import Dataset

report=Dataset(ROOT).evaluate()
output=ROOT/"runtime/evaluation-report.json"
output.parent.mkdir(exist_ok=True)
output.write_text(json.dumps(report,indent=2),encoding="utf-8")
print(f"{report['passed']} / {report['total']} reserved workflow cases passed.")
print(report["note"])
print(output)
raise SystemExit(0 if report["passed"]==report["total"] else 1)
