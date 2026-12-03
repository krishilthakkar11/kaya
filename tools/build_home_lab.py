"""Build a printable, synthetic home test kit. Does not call AI or change the main corpus."""
from __future__ import annotations

import copy
import json
import html
import re
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

ROOT=Path(__file__).resolve().parents[1]
KIT=ROOT/"dataset/home-lab"


def write(relative,value):
    path=ROOT/relative
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(value,indent=2),encoding="utf-8")


def source(path,pointer): return {"document_id":path,"locator":pointer}


def project(slug,a_room,b_room):
    path=f"dataset/projects/{slug}.json"
    return {"project_id":slug,"sample_data":True,"order_id":"DEMO-HOME-PO-001",
        "order_lines":[{"line_id":"L1","model":"DEMO-PUMP","quantity":2,"unit":"each",
            "previously_received":0,"source":source(path,"/order_lines/0")}],
        "shipments":[{"shipment_id":"DEMO-HOME-SHIP-001","lines":[{"order_line_id":"L1","expected_quantity":2,
            "source":source(path,"/shipments/0/lines/0")}]}],
        "allocations":[{"asset_id":asset,"purpose":"installation","location_id":room,
            "source":source(path,f"/allocations/{i}")} for i,(asset,room) in enumerate([("UNIT-A",a_room),("UNIT-B",b_room)])]}


def title(c,text):
    c.setFillColor(HexColor("#17304e")); c.setFont("HomeBold",21); c.drawString(42,790,text)
    c.setFont("Home",11);c.drawString(42,765,"SYNTHETIC HOME TEST - not a real construction project")


def footer(c,page):
    c.setFillColor(HexColor("#4d627d"));c.setFont("Home",10)
    c.drawString(42,35,"Demo identifiers and room signs. Keep people out of test photos.")
    c.drawRightString(553,35,str(page))


def pdf_record(path,heading,lines):
    c=canvas.Canvas(str(ROOT/path),pagesize=A4);title(c,heading)
    y=715
    for line in lines:
        c.setFillColor(HexColor("#233e60"));c.setFont("Home",15);c.drawString(42,y,line);y-=34
    footer(c,1);c.save()


def labels():
    path="dataset/documents/home-lab-printable-labels.pdf"
    c=canvas.Canvas(str(ROOT/path),pagesize=A4)
    title(c,"Equipment labels")
    for y,unit in [(430,"UNIT-A"),(125,"UNIT-B")]:
        c.setStrokeColor(HexColor("#17304e"));c.setLineWidth(2);c.roundRect(42,y,511,250,12)
        c.setFillColor(HexColor("#17304e"));c.setFont("HomeBold",16);c.drawString(65,y+212,"SYNTHETIC EQUIPMENT LABEL")
        c.setFont("HomeBold",32);c.drawString(65,y+145,"MODEL: DEMO-PUMP")
        c.setFont("HomeBold",64);c.drawString(65,y+55,unit)
    footer(c,1);c.showPage()
    for page,room in [(2,"ROOM-305"),(3,"ROOM-405")]:
        title(c,"Simulated current-room sign")
        c.setStrokeColor(HexColor("#17304e"));c.setLineWidth(3);c.roundRect(42,240,511,430,15)
        c.setFillColor(HexColor("#17304e"));c.setFont("HomeBold",25);c.drawCentredString(297,565,"DEMO ROOM")
        c.setFont("HomeBold",77);c.drawCentredString(297,420,room)
        c.setFont("Home",15);c.drawCentredString(297,315,"Place beside the object. This is a mock location.")
        footer(c,page);c.showPage()
    title(c,"Unregistered unit label")
    c.setStrokeColor(HexColor("#17304e"));c.setLineWidth(2);c.roundRect(42,365,511,285,12)
    c.setFillColor(HexColor("#17304e"));c.setFont("HomeBold",31);c.drawString(65,560,"MODEL: DEMO-PUMP")
    c.setFont("HomeBold",64);c.drawString(65,450,"UNIT-X")
    c.setFont("Home",14);c.drawString(42,300,"Use this label only for the unregistered-equipment test.")
    c.setLineWidth(2);c.roundRect(42,100,511,145,10)
    c.setFont("HomeBold",20);c.drawString(65,205,"SHIPPING DESTINATION")
    c.setFont("HomeBold",42);c.drawString(65,140,"ROOM-405")
    footer(c,4);c.save()
    return path


def main():
    for folder in ["dataset/projects","dataset/meetings","dataset/documents","dataset/plans","dataset/home-lab/expected"]:
        (ROOT/folder).mkdir(parents=True,exist_ok=True)
    pdfmetrics.registerFont(TTFont("Home",r"C:\Windows\Fonts\segoeui.ttf"))
    pdfmetrics.registerFont(TTFont("HomeBold",r"C:\Windows\Fonts\segoeuib.ttf"))
    variants=[("home-lab-v1","Home lab - original allocations","ROOM-405","ROOM-305"),
        ("home-lab-changed-v2","Home lab - changed allocations","ROOM-305","ROOM-405"),
        ("home-lab-conflict-v1","Home lab - conflicting instruction","ROOM-405","ROOM-305"),
        ("home-lab-proposal-v1","Home lab - suggestion only","ROOM-405","ROOM-305")]
    manifest={"synthetic":True,"projects":[],"meetings":[],"kit":{
        "guide_url":"/home-lab.html","labels":"dataset/documents/home-lab-printable-labels.pdf","project_id":"home-lab-v1"}}
    for slug,name,a,b in variants:
        record=project(slug,a,b);write(f"dataset/projects/{slug}.json",record)
        documents=[f"dataset/documents/{slug}-{suffix}.pdf" for suffix in ["po","delivery","allocations"]]
        pdf_record(documents[0],"Mock purchase order",["Order: DEMO-HOME-PO-001","Line L1: 2 x DEMO-PUMP (each)","UNIT-A and UNIT-B share the same model.","This document is a test record, not a supplier document."])
        pdf_record(documents[1],"Mock delivery expectation",["Shipment: DEMO-HOME-SHIP-001","Expected: 2 x DEMO-PUMP","Photographing one unit does not prove two arrived.","Use Location check for this kit; leave shipment unselected."])
        pdf_record(documents[2],"Mock installation allocations",[f"UNIT-A: {a}",f"UNIT-B: {b}","Purpose: final installation",f"Snapshot: {slug}","A discussion does not automatically change this register."])
        plan=f"dataset/plans/{slug}.png"
        image=Image.new("RGB",(1100,600),"#f4f7fc");draw=ImageDraw.Draw(image)
        font=ImageFont.truetype(r"C:\Windows\Fonts\segoeuib.ttf",30)
        draw.text((35,25),"SYNTHETIC ALLOCATION PLAN - not photo evidence",font=font,fill="#17304e")
        for x,room in [(40,"ROOM-305"),(575,"ROOM-405")]:
            draw.rounded_rectangle((x,110,x+480,490),radius=16,outline="#17304e",width=4)
            draw.text((x+25,145),room,font=font,fill="#17304e")
            for j,asset in enumerate([r["asset_id"] for r in record["allocations"] if r["location_id"]==room]):
                draw.text((x+25,245+j*60),asset,font=font,fill="#2458dd")
        draw.text((35,535),slug,font=font,fill="#536780");image.save(ROOT/plan)
        manifest["projects"].append({"id":slug,"name":name,"split":"home demo","record":f"dataset/projects/{slug}.json","documents":documents,"site_plan":plan})
    for slug,status,quote in [
        ("home-lab-conflict-v1","recorded_decision","We agreed that UNIT-A should be installed in ROOM-305."),
        ("home-lab-proposal-v1","proposal","Could we install UNIT-A in ROOM-305? This is only a suggestion; no change has been agreed.")]:
        meeting_id=slug+"-discussion"
        meeting={"meeting_id":meeting_id,"project_id":slug,"occurred_at":"2026-12-02T10:00:00+05:30",
            "synthetic":True,"extraction_method":"manual_annotations","segments":[{"segment_id":"S1","start_seconds":0,"end_seconds":8,"text":quote}],
            "decisions":[{"decision_id":meeting_id+"-D1","asset_id":"UNIT-A","topic":"installation_location","value":"ROOM-305",
                "status":status,"segment_id":"S1","quote":quote,"supersedes":None}]}
        path=f"dataset/meetings/{meeting_id}.json";write(path,meeting)
        manifest["meetings"].append({"id":meeting_id,"project_id":slug,"name":"Home lab - "+("conflicting discussion" if status=="recorded_decision" else "unapproved suggestion"),"record":path,"audio":None,"media_type":"synthetic_text","default":True})
    labels()
    write("dataset/home-lab/manifest.json",manifest)
    definitions=[
        ("H01","UNIT-A in ROOM-405","home-lab-v1","UNIT-A","ROOM-405","observed_match",{}),
        ("H02","UNIT-A in ROOM-305","home-lab-v1","UNIT-A","ROOM-305","mismatch",{}),
        ("H03","UNIT-B in ROOM-305","home-lab-v1","UNIT-B","ROOM-305","observed_match",{}),
        ("H04","UNIT-B in ROOM-405","home-lab-v1","UNIT-B","ROOM-405","mismatch",{}),
        ("H05","Cover the asset ID; keep model and room visible","home-lab-v1",None,"ROOM-405","unknown",{}),
        ("H06","Photograph UNIT-A without any room sign","home-lab-v1","UNIT-A",None,"unknown",{}),
        ("H07","UNIT-X beside ROOM-405","home-lab-v1","UNIT-X","ROOM-405","unknown",{}),
        ("H08","Show both unit labels without a unique unit-to-room link","home-lab-v1",None,"ROOM-405","unknown",{"placement_identity_ambiguous":True}),
        ("H09","Show competing room signs without one clear current room","home-lab-v1","UNIT-A",None,"unknown",{"placement_location_ambiguous":True}),
        ("H10","Use a shipping destination label instead of a current-room sign","home-lab-v1","UNIT-A",None,"unknown",{}),
        ("H11","Take a photo where the asset ID cannot be read","home-lab-v1",None,"ROOM-405","unknown",{}),
        ("H12","UNIT-A in ROOM-405 from a different readable angle","home-lab-v1","UNIT-A","ROOM-405","observed_match",{}),
        ("H13","Reuse H01 photo with changed allocations","home-lab-changed-v2","UNIT-A","ROOM-405","mismatch",{}),
        ("H14","Reuse H02 photo with changed allocations","home-lab-changed-v2","UNIT-A","ROOM-305","observed_match",{}),
        ("H15","UNIT-A in ROOM-405 with conflicting meeting","home-lab-conflict-v1","UNIT-A","ROOM-405","conflict",{}),
        ("H16","UNIT-A in ROOM-305 with conflicting meeting","home-lab-conflict-v1","UNIT-A","ROOM-305","conflict",{}),
        ("H17","UNIT-A in ROOM-405 with suggestion only","home-lab-proposal-v1","UNIT-A","ROOM-405","observed_match",{}),
        ("H18","UNIT-A in ROOM-305 with suggestion only","home-lab-proposal-v1","UNIT-A","ROOM-305","mismatch",{}),
        ("H19","UNIT-B and room readable; cover only model line","home-lab-v1","UNIT-B","ROOM-305","observed_match",{}),
        ("H20","UNIT-A in ROOM-405; manually enter UNIT-B to test disagreement","home-lab-v1","UNIT-A","ROOM-405","needs_review",{})]
    cases=[];answers=[]
    for case_id,setup,project_id,asset,room,expected,flags in definitions:
        payload={"project_id":project_id,"check_type":"placement","question":"Does this exact unit belong in this room for final installation?","purpose":"installation"}
        if case_id=="H20":payload["asset_id"]="UNIT-B"
        cases.append({"id":case_id,"setup":setup,"request":payload,"filename":case_id+".jpg"})
        photo={"observation":{"evidence_id":case_id,"provenance":"synthetic_fixture","source":source("reviewed-home-fixture",case_id),
            "model":None if case_id=="H19" else "DEMO-PUMP","item_id":asset,"visible_quantity":1,"unit":"each","quantity_basis":"individual_items","confidence":1.0,"possible_damage":[]},"visible_location_id":room,**flags}
        answers.append({"id":case_id,"expected_status":expected,"reviewed_photo_fixture":photo})
    write("dataset/home-lab/photo-cases.json",cases)
    write("dataset/home-lab/expected/answers.json",answers)
    guide=ROOT/"web/home-lab.html"
    names={p["id"]:p["name"] for p in manifest["projects"]}
    rows="".join(f'<tr><td>{html.escape(c["filename"])}</td><td>{html.escape(c["setup"])}</td><td><a href="/?project={html.escape(c["request"]["project_id"])}&amp;check=placement">{html.escape(names[c["request"]["project_id"]])}</a></td></tr>' for c in cases)
    guide.write_text(re.sub(r'<!-- HOME_CASES_START -->.*?<!-- HOME_CASES_END -->','<!-- HOME_CASES_START -->'+rows+'<!-- HOME_CASES_END -->',guide.read_text(encoding="utf-8"),flags=re.S),encoding="utf-8")
    print(f"Built {len(variants)} mock projects, 2 synthetic text meetings, 20 photo test cases and 4 printable label pages. No photos or AI calls were generated.")


if __name__=="__main__":main()
