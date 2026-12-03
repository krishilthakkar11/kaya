"""Run user-captured photos through the workbench. --live explicitly enables API calls."""
from __future__ import annotations
import argparse
import base64
import json
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--photos",type=Path,default=ROOT/"inputs/home-lab-photos")
    parser.add_argument("--live",action="store_true",help="Send photos and project records to the configured AI provider; charges may apply.")
    args=parser.parse_args()
    cases=json.loads((ROOT/"dataset/home-lab/photo-cases.json").read_text())
    answers={a["id"]:a for a in json.loads((ROOT/"dataset/home-lab/expected/answers.json").read_text())}
    available=[];missing=[]
    for case in cases:
        paths=[p for p in args.photos.glob(case["id"]+".*") if p.suffix.lower() in {".jpg",".jpeg",".png",".webp"}]
        if len(paths)>1:parser.error(f"Keep exactly one photo for {case['id']}.")
        if paths:available.append((case,paths[0]))
        else:missing.append(case["id"])
    if not args.live or not available:
        print(json.dumps({"mode":"preview; no API calls", "available_photos":len(available),"missing_cases":missing,
            "next_step":"Save photos as H01.jpg, H02.jpg, etc. Use --live only when ready to spend API quota."},indent=2));return
    with urllib.request.urlopen("http://127.0.0.1:8766/api/bootstrap",timeout=10) as response:config=json.load(response)
    if not config["settings"]["configured"]:parser.error("Configure the model in .env and restart the local server first.")
    report={"mode":"live user-captured home photos", "model":config["settings"]["model"],"missing_cases":missing,"results":[]}
    for case,path in available:
        if path.stat().st_size>6_000_000:parser.error(f"{path.name} exceeds 6 MB.")
        # Ground truth is used only AFTER the response, never added to the request.
        body={**case["request"],"image_base64":base64.b64encode(path.read_bytes()).decode(),
              "mime_type":{'.jpg':'image/jpeg','.jpeg':'image/jpeg','.png':'image/png','.webp':'image/webp'}[path.suffix.lower()]}
        started=time.perf_counter()
        request=urllib.request.Request("http://127.0.0.1:8766/api/ask",data=json.dumps(body).encode(),
            headers={"Content-Type":"application/json","X-CSRF-Token":config["csrf"]})
        try:
            with urllib.request.urlopen(request,timeout=120) as response:result=json.load(response)
            expected=answers[case["id"]]["expected_status"]
            expected_api="supported" if expected=="observed_match" else expected
            citations=[cite for claim in result.get("claims",[]) for cite in claim.get("citations",[])]
            quotes_valid=all(c["quote"] in c["record_text"] for c in citations)
            passed=result["status"]==expected_api and quotes_valid and (bool(citations) if expected_api=="supported" else True)
            entry={"id":case["id"],"expected":expected_api,"actual":result["status"],"passed":passed,
                "incorrect_match":result["status"]=="supported" and expected_api!="supported",
                "seconds":round(time.perf_counter()-started,2),"result":result}
        except urllib.error.HTTPError as error:
            try:message=json.loads(error.read()).get("error","Local request failed.")
            except Exception:message="Local request failed."
            entry={"id":case["id"],"passed":False,"http_status":error.code,"error":message}
        except Exception as error:entry={"id":case["id"],"passed":False,"error_type":type(error).__name__}
        report["results"].append(entry)
        print(json.dumps({k:entry[k] for k in ["id","passed","actual","incorrect_match","error"] if k in entry}),flush=True)
    report.update(tested=len(report["results"]),passed=sum(r["passed"] for r in report["results"]),
        incorrect_matches=sum(r.get("incorrect_match",False) for r in report["results"]),
        note="Only submitted cases were tested. Review extracted IDs, locations and reasoning; a matching status alone is not proof of field accuracy.")
    (ROOT/"runtime/home-photo-report.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
    print(f"{report['passed']}/{report['tested']} submitted cases passed; {report['incorrect_matches']} incorrect matches; {len(missing)} not submitted.")


if __name__=="__main__":main()
