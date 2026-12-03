"""Reproducible synthetic inputs, independent expected answers and evidence assets.

Run with Pillow and reportlab installed. Generated renders are not field photos.
No application engine is imported and no AI API is called.
"""
from __future__ import annotations

import csv
import hashlib
import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "dataset"
SCENARIOS, ANSWERS, MEETINGS, PROJECTS, AUDIO_JOBS = [], [], [], [], []


def write_json(relative, value):
    path = DATA / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2), encoding="utf-8")
    return "dataset/" + relative


def source(document, locator):
    return {"document_id": document, "locator": locator}


def font(size, bold=False):
    return ImageFont.truetype("C:/Windows/Fonts/" + ("segoeuib.ttf" if bold else "segoeui.ttf"), size)


def render_item(name, model, item, variant="normal"):
    path = DATA / "evidence" / f"{name}.png"
    path.parent.mkdir(parents=True, exist_ok=True)
    image = Image.new("RGB", (960, 640), "#edf1f7")
    d = ImageDraw.Draw(image)
    d.rectangle((0, 490, 960, 640), fill="#d7dfe9")
    for x in range(-100, 1060, 150):
        d.line((x, 640, x + 150, 490), fill="#c3cdda", width=2)
    d.ellipse((210, 460, 775, 540), fill="#bac5d4")
    d.rounded_rectangle((260, 190, 730, 480), 20, fill="#687d99", outline="#3c506b", width=5)
    d.rectangle((280, 445, 710, 485), fill="#415673")
    d.ellipse((355, 120, 625, 215), fill="#a2b1c4", outline="#3c506b", width=5)
    d.rectangle((355, 160, 625, 230), fill="#8fa1b8")
    d.ellipse((355, 190, 625, 260), fill="#a2b1c4", outline="#3c506b", width=5)
    for x in range(285, 720, 55):
        d.line((x, 280, x, 335), fill="#526986", width=5)
    d.rounded_rectangle((316, 345, 685, 446), 7, fill="white", outline="#344764", width=2)
    d.text((334, 352), "MODEL " + model, fill="#14253e", font=font(22, True))
    d.text((334, 388), "ASSET " + item, fill="#14253e", font=font(24, True))
    if variant == "unreadable":
        d.rectangle((316, 345, 685, 446), fill="#a9b3c0")
        d.line((316, 350, 685, 440), fill="#788797", width=22)
    if variant == "package":
        d.rounded_rectangle((240, 180, 750, 490), 8, fill="#c5a277", outline="#846747", width=4)
        d.rectangle((470, 180, 510, 490), fill="#e4c596")
        d.rectangle((285, 260, 700, 420), fill="#fffaf0")
        d.text((300, 280), model, fill="#30291f", font=font(25, True))
        d.text((300, 320), "SEALED CARTON / 2 EACH", fill="#30291f", font=font(22))
        d.text((300, 358), item, fill="#30291f", font=font(23, True))
    if variant == "damage":
        d.line([(730, 230), (675, 270), (720, 305), (665, 345)], fill="#9b2d33", width=12)
        d.line([(730, 235), (685, 270), (725, 307)], fill="#f7b8a8", width=4)
    d.rounded_rectangle((25, 25, 355, 64), 8, fill="#203552")
    d.text((39, 31), "SYNTHETIC TEST RENDER", fill="white", font=font(19, True))
    d.text((28, 585), "Demo equipment. Not a real site photograph.", fill="#35465e", font=font(20))
    image.save(path)
    return "dataset/evidence/" + path.name


def plan(slug, title, zone):
    path = DATA / "plans" / f"{slug}.png"
    path.parent.mkdir(parents=True, exist_ok=True)
    image = Image.new("RGB", (1100, 700), "#f9fbff")
    d = ImageDraw.Draw(image)
    d.text((40, 30), title + " / sample site plan", fill="#14253e", font=font(30, True))
    rooms = [(60,130,380,340,"ZONE-A"),(420,130,740,340,zone),(780,130,1040,340,"ZONE-C"),
             (60,390,500,590,"ROOM-305"),(550,390,1040,590,"ROOM-405")]
    for x1,y1,x2,y2,label in rooms:
        d.rectangle((x1,y1,x2,y2), fill="#edf3ff" if label==zone else "#ffffff", outline="#54708c", width=4)
        d.text((x1+22,y1+55), label, fill="#244b94", font=font(29,True))
        d.text((x1+22,y1+110), "Storage" if "ZONE" in label else "Installation room", fill="#63758b", font=font(20))
    d.text((40,640), "SYNTHETIC / indicative locations only / revision A", fill="#63758b", font=font(20))
    image.save(path)
    return "dataset/plans/" + path.name


def pdf(relative, title, subtitle, rows):
    path = DATA / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    styles = getSampleStyleSheet()
    flow = [Paragraph("SITE CONTEXT / SYNTHETIC TEST DOCUMENT", styles["Heading3"]), Spacer(1,14),
            Paragraph(title,styles["Title"]),Paragraph(subtitle,styles["BodyText"]),Spacer(1,24)]
    cells = [[Paragraph(str(cell),styles["BodyText"]) for cell in row] for row in rows]
    widths = {2:[60,420],3:[140,130,210],4:[65,175,130,110],5:[40,160,65,55,160]}.get(len(rows[0]),[480/len(rows[0])]*len(rows[0]))
    table = Table(cells, colWidths=widths, repeatRows=1, hAlign="LEFT")
    table.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,0),colors.HexColor("#e6edff")),
        ("GRID",(0,0),(-1,-1),.5,colors.HexColor("#c5d0df")),("VALIGN",(0,0),(-1,-1),"TOP"),
        ("LEFTPADDING",(0,0),(-1,-1),10),("RIGHTPADDING",(0,0),(-1,-1),10),
        ("TOPPADDING",(0,0),(-1,-1),12),("BOTTOMPADDING",(0,0),(-1,-1),12)]))
    flow += [table,Spacer(1,24),Paragraph("For software testing only. Invented project, equipment identifiers and commercial records. No real product or field inspection is represented.",styles["BodyText"])]
    SimpleDocTemplate(str(path),pagesize=A4,leftMargin=50,rightMargin=45,topMargin=45,bottomMargin=45).build(flow)
    return "dataset/" + relative


def add_case(project, split, suffix, title, kind, payload, expected_status, required_codes=(), media=(), description=""):
    case_id = project["project_id"] + "-" + suffix
    SCENARIOS.append({"id":case_id,"title":title,"kind":kind,"project_id":project["project_id"],"split":split,
        "description":description,"payload":payload,"media":list(media)})
    ANSWERS.append({"scenario_id":case_id,"expected_status":expected_status,"required_codes":list(required_codes)})


def make_project(index, slug, title, split):
    pid = slug + "-v1"
    zone = "ZONE-B"
    project_doc = "dataset/projects/" + slug + ".json"
    model = f"DEMO-PUMP-{index:02}"
    tag = f"P-{index:02}01"
    project = {"project_id":pid,"sample_data":True,"order_id":f"DEMO-PO-{index:03}",
      "order_lines":[
        {"line_id":"L1","model":model,"quantity":10+index,"unit":"each","previously_received":4,
         "source":source(project_doc,"/order_lines/0")},
        {"line_id":"L2","model":f"DEMO-VALVE-{index:02}","quantity":6,"unit":"each","previously_received":0,
         "source":source(project_doc,"/order_lines/1")}],
      "shipments":[{"shipment_id":f"SHIP-{index:03}","lines":[{"order_line_id":"L1","expected_quantity":2,
         "source":source(project_doc,"/shipments/0/lines/0")}]}],
      "allocations":[{"asset_id":tag,"purpose":"storage","location_id":zone,"source":source(project_doc,"/allocations/0")},
                     {"asset_id":tag,"purpose":"installation","location_id":"ROOM-405","source":source(project_doc,"/allocations/1")}]}
    write_json("projects/"+slug+".json", project)
    site_plan=plan(slug,title,zone)
    documents=[
      pdf("documents/"+slug+"-po.pdf",project["order_id"],title+" / purchase order / revision A",[
        ["Line","Model","Ordered","Unit","Previously received"],*[ [l["line_id"],l["model"],l["quantity"],l["unit"],l["previously_received"]] for l in project["order_lines"]]]),
      pdf("documents/"+slug+"-delivery.pdf",f"Delivery note SHIP-{index:03}",title+" / quantity expected today",[
        ["PO line","Model","Expected today","Unit"],["L1",model,2,"each"]]),
      pdf("documents/"+slug+"-allocation.pdf","Equipment allocation",title+" / storage and installation are separate",[
        ["Asset","Purpose","Assigned location"],*[ [a["asset_id"],a["purpose"],a["location_id"]] for a in project["allocations"]]])]
    PROJECTS.append({"id":pid,"name":title,"split":split,"record":project_doc,"documents":documents,"site_plan":site_plan})

    def observation(item, variant="normal", name=None):
        image = render_item(name or (slug+"-"+item+"-"+variant), model if variant!="wrong" else "DEMO-OTHER-99",item,
                            "normal" if variant=="wrong" else variant)
        sha=hashlib.sha256((ROOT/image).read_bytes()).hexdigest()
        obs={"evidence_id":sha,"provenance":"synthetic_fixture","source":source(image,"whole synthetic render; reviewed fixture annotation"),
             "model":model if variant!="wrong" else "DEMO-OTHER-99","item_id":item,"visible_quantity":1,
             "unit":"each","quantity_basis":"individual_items","confidence":1.0,"possible_damage":[]}
        if variant=="unreadable": obs.update(model=None,confidence=.2,visible_quantity=None,quantity_basis="unknown")
        if variant=="package": obs.update(visible_quantity=2,quantity_basis="package_label")
        if variant=="damage": obs["possible_damage"]=["Visible simulated damage on casing; inspect before acceptance"]
        return obs,image

    a,ap=observation(tag)
    b,bp=observation(f"P-{index:02}02")
    wrong,wp=observation(f"P-{index:02}03","wrong")
    unreadable,up=observation(f"P-{index:02}04","unreadable")
    damage,dp=observation(f"P-{index:02}05","damage")
    package,pp=observation(f"BOX-{index:02}","package")
    extra,ep=observation(f"P-{index:02}06")
    unit_error={**b,"unit":"box"}
    variants=[
      ("delivery-match","Correct partial delivery",[a,b],"observed_match",["observed_quantities_match"],[ap,bp],"Two units are due today, although the purchase order is larger."),
      ("delivery-short","One unit unconfirmed",[a],"needs_review",["unconfirmed_quantity"],[ap],"The submitted evidence confirms one of two expected units."),
      ("delivery-wrong","Wrong model delivered",[a,wrong],"needs_review",["unexpected_model"],[ap,wp],"One observed model does not belong to this shipment."),
      ("delivery-duplicate","Same item scanned twice",[a,a],"needs_review",["duplicate_evidence"],[ap,ap],"Two views must not count as two items."),
      ("delivery-unreadable","Unreadable equipment label",[a,unreadable],"needs_review",["unreadable_or_uncertain"],[ap,up],"Request another view instead of guessing a model."),
      ("delivery-damage","Possible visible damage",[a,damage],"needs_review",["possible_visible_damage"],[ap,dp],"Quantities can match while condition still needs inspection."),
      ("delivery-sealed","Sealed package contents",[package],"needs_review",["quantity_unverified"],[pp],"A package label cannot prove the contents are complete."),
      ("delivery-excess","More units than scheduled",[a,b,extra],"needs_review",["excess_observed"],[ap,bp,ep],"Three distinct units are observed against two scheduled today."),
      ("delivery-units","Units need confirmation",[a,unit_error],"needs_review",["unit_mismatch"],[ap,bp],"An imported observation uses boxes while the PO uses individual units. Do not silently convert."),
      ("delivery-empty","No evidence supplied",[],"needs_review",["unconfirmed_quantity"],[],"Missing input must produce an explicit evidence request.")]
    for suffix,name,obs,status,codes,media,description in variants:
        add_case(project,split,suffix,name,"delivery",{"shipment_id":f"SHIP-{index:03}","observations":obs},status,codes,media,description)

    meeting_id=f"DEMO-MTG-{index:02}"
    text=[f"For this synthetic project, the agreed storage location for {tag} is ZONE-B until installation.",
          f"Perhaps we could install {tag} in ROOM-305. This is a suggestion only, not an agreed change.",
          f"The approved installation location in the sample register for {tag} remains ROOM-405.",
          "We have not selected a delivery gate for the next shipment. We need that information confirmed."]
    meeting={"meeting_id":meeting_id,"project_id":pid,"occurred_at":f"2026-12-0{index}T09:00:00+05:30",
      "synthetic":True,"extraction_method":"manual_annotations",
      "segments":[{"segment_id":f"S{j+1}","start_seconds":j*20,"end_seconds":j*20+18,"text":t} for j,t in enumerate(text)],
      "decisions":[{"decision_id":meeting_id+"-D1","asset_id":tag,"topic":"storage_location","value":"ZONE-B","status":"recorded_decision","segment_id":"S1","quote":text[0],"supersedes":None},
                   {"decision_id":meeting_id+"-D2","asset_id":tag,"topic":"installation_location","value":"ROOM-305","status":"proposal","segment_id":"S2","quote":text[1],"supersedes":None}]}
    write_json("meetings/"+slug+".json",meeting)
    MEETINGS.append({"id":meeting_id,"project_id":pid,"name":title+" coordination","record":"dataset/meetings/"+slug+".json","audio":None,"synthetic":True,"default":True})
    AUDIO_JOBS.append({"slug":slug,"meeting_id":meeting_id,"record":"dataset/meetings/"+slug+".json","segments":text})
    pdf("documents/"+slug+"-meeting.pdf","Synthetic coordination meeting",title+" / manually annotated transcript",[
        ["Segment","Statement"],*[[f"S{j+1}",t] for j,t in enumerate(text)]])

    for suffix,name,purpose,location,confidence,status,codes in [
      ("placement-correct","Correct storage location","storage","ZONE-B",1,"observed_match",["location_matches"]),
      ("placement-wrong","Wrong storage zone","storage","ZONE-C",1,"mismatch",["wrong_location"]),
      ("installation-correct","Correct installation room","installation","ROOM-405",1,"observed_match",["location_matches"]),
      ("storage-is-not-installation","Storage is not installation","installation","ZONE-B",1,"mismatch",["wrong_location"]),
      ("placement-unknown","Location not established","storage",None,.2,"unknown",["location_unverified"])]:
        add_case(project,split,suffix,name,"placement",{"observation":{"asset_id":tag,"purpose":purpose,"observed_location_id":location,
            "confidence":confidence,"source":source(site_plan,"manually selected location in synthetic scenario")}},status,codes,[site_plan],"Compare the observed location with the matching purpose, preserving meeting proposals.")
    for suffix,name,asset,topic,status in [
       ("memory-storage","Find an agreed storage decision",tag,"storage_location","evidence_found"),
       ("memory-proposal","A proposal is not approval",tag,"installation_location","evidence_found"),
       ("memory-unknown","No decision in available records",tag,"delivery_gate","unknown")]:
        add_case(project,split,suffix,name,"memory",{"asset_id":asset,"topic":topic},status,(),[],"Retrieve the original statement and segment instead of inventing an answer.")

    for version,value,supersedes in [(2,"ZONE-C",None),(3,"ZONE-B",meeting_id+"-D2-STORAGE")]:
        mid=meeting_id+f"-V{version}"
        sentence=(f"Replace decision {supersedes}: the agreed storage location for {tag} is {value}." if supersedes else f"The agreed storage location for {tag} is {value}.")
        extra={"meeting_id":mid,"project_id":pid,"occurred_at":f"2026-12-0{index}T{9+version:02}:00:00+05:30",
          "synthetic":True,"extraction_method":"manual_annotations","segments":[{"segment_id":"S1","start_seconds":0,"end_seconds":15,"text":sentence}],
          "decisions":[{"decision_id":meeting_id+("-D2-STORAGE" if version==2 else "-D3-STORAGE"),"asset_id":tag,"topic":"storage_location","value":value,
          "status":"recorded_decision","segment_id":"S1","quote":sentence,"supersedes":supersedes}]}
        relative="meetings/"+slug+f"-v{version}.json"
        write_json(relative,extra)
        MEETINGS.append({"id":mid,"project_id":pid,"name":title+f" update {version}","record":"dataset/"+relative,"audio":None,"synthetic":True,"default":False})
        AUDIO_JOBS.append({"slug":slug+f"-v{version}","meeting_id":mid,"record":"dataset/"+relative,"segments":[sentence]})
    extra2="dataset/meetings/"+slug+"-v2.json"
    extra3="dataset/meetings/"+slug+"-v3.json"
    add_case(project,split,"memory-conflict","Conflicting meeting decisions","memory",{"asset_id":tag,"topic":"storage_location","extra_meetings":[extra2]},"conflict",["conflicting_decisions"],[],"A newer meeting does not silently erase an earlier decision.")
    add_case(project,split,"memory-superseded","Explicitly replaced decision","memory",{"asset_id":tag,"topic":"storage_location","extra_meetings":[extra2,extra3]},"conflict",["conflicting_decisions"],[],"A later decision explicitly replaces the conflicting instruction; the remaining recorded locations agree.")
    # V3 restores B, agreeing with the original B. Explicitly replacing C removes the conflict.
    ANSWERS[-1]["expected_status"]="evidence_found"
    ANSWERS[-1]["required_codes"]=["recorded_statements"]
    add_case(project,split,"placement-conflict","Meeting conflicts with allocation","placement",{"observation":{"asset_id":tag,"purpose":"storage","observed_location_id":"ZONE-B","confidence":1,
       "source":source(site_plan,"synthetic zone observation")},"extra_meetings":[extra2]},"conflict",["records_disagree"],[site_plan],"The location matches the register but meeting instructions disagree.")


def main():
    projects=[("harbor","Harbor Data Centre","development"),("cedar","Cedar Hospital","development"),
      ("meridian","Meridian Campus","development"),("ridge","Ridge Utilities","development"),
      ("atlas","Atlas Research Facility","evaluation"),("quay","Quay Commercial Build","evaluation")]
    for index,(slug,name,split) in enumerate(projects,1): make_project(index,slug,name,split)
    write_json("scenarios.json",SCENARIOS)
    write_json("expected/answers.json",ANSWERS)
    write_json("audio-jobs.json",AUDIO_JOBS)
    write_json("catalogue.json",[{"model":f"DEMO-PUMP-{i:02}","description":"Synthetic pump test unit","unit":"each"} for i in range(1,7)])
    manifest={"version":"1.0","synthetic":True,"projects":PROJECTS,"meetings":MEETINGS,
      "counts":{"projects":len(PROJECTS),"scenarios":len(SCENARIOS),"development_cases":sum(s["split"]=="development" for s in SCENARIOS),
      "evaluation_cases":sum(s["split"]=="evaluation" for s in SCENARIOS),"images":len(list((DATA/"evidence").glob("*.png"))),
      "pdfs":len(list((DATA/"documents").glob("*.pdf"))),"audio":0},
      "limitations":["Rendered images are not real construction photographs.","Offline checks use reviewed fixture observations, not image inference.","Expected answers test software behavior, not field or model accuracy.","Evaluation projects are separate from development projects."]}
    write_json("manifest.json",manifest)
    (DATA/"README.md").write_text("# Synthetic test corpus\n\nSix fictional projects link PO lines, expected shipments, prior receipts, asset tags, storage/installation allocations, synthetic item renders, PDF records, and synthetic meeting transcripts.\n\nThe last two projects are reserved for evaluation. Keep their expected answers out of model prompts. Fixture-mode results are software checks, not a claim of model or field accuracy. All model numbers are invented DEMO identifiers. Renders cannot establish real defect-detection capability.\n\nAudio, when generated, uses a local synthetic voice. Segment timestamps are recalculated from generated WAV lengths. No real person is recorded.\n",encoding="utf-8")
    print(json.dumps(manifest["counts"]))


if __name__=="__main__": main()
