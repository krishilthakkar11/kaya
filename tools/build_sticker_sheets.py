"""Make A4 barcode sticker sheets from the bundled project records."""
from __future__ import annotations

import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from reportlab.graphics.barcode.code128 import Code128
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "dataset"
OUTPUT = DATA / "documents" / "stickers"
STICKER_WIDTH, STICKER_HEIGHT = 60 * mm, 40 * mm
SIGN_WIDTH, SIGN_HEIGHT = 53 * mm, 25 * mm
INK = colors.HexColor("#172023")
MUTED = colors.HexColor("#42494c")
MARGIN = 42

# Fictional manufacturers and serial prefixes used only on the training sheets.
SUPPLIERS = {
    "harbor-v1": ("Harborline Pump Systems", "HLP"),
    "cedar-v1": ("CedarFlow Equipment", "CFE"),
    "meridian-v1": ("Meridian Fluid Systems", "MFS"),
    "ridge-v1": ("Ridgefield Pump Works", "RPW"),
    "atlas-v1": ("Atlas Trial Equipment", "ATE"),
    "quay-v1": ("Quay Industrial Pumps", "QIP"),
}
HOME_SUPPLIER = ("Northstar Demo Equipment", "NDE")


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def project_sheets():
    catalogues = [
        read_json(DATA / "manifest.json"),
        read_json(DATA / "home-lab" / "manifest.json"),
    ]
    scenarios = read_json(DATA / "scenarios.json")
    for project in [project for catalogue in catalogues for project in catalogue["projects"]]:
        project_id = project["id"]
        record = read_json(ROOT / project["record"])
        cases = [case for case in scenarios if case["project_id"] == project_id]
        models = {
            obs["item_id"]: obs["model"]
            for case in cases if case["kind"] == "delivery"
            for obs in case["payload"]["observations"]
            if obs.get("item_id") and obs.get("model")
        }
        company, prefix = SUPPLIERS.get(project_id, HOME_SUPPLIER)
        assets = {}
        for allocation in record["allocations"]:
            assets.setdefault(allocation["asset_id"], {})[allocation["purpose"]] = allocation["location_id"]
        stickers = []
        for asset_id, locations in sorted(assets.items()):
            # Home Lab variants describe the same two units with one shared PO model.
            model = record["order_lines"][0]["model"] if len(record["order_lines"]) == 1 else models[asset_id]
            serial = f"{prefix}-{asset_id}-024"
            stickers.append({
                "company": company,
                "model": model,
                "serial_number": serial,
                "asset_id": asset_id,
                "barcode_type": "Code 128",
                "barcode_value": asset_id,
                "assigned_locations": locations,
            })
        locations = {location for asset in assets.values() for location in asset.values()}
        locations.update(
            case["payload"]["observation"]["observed_location_id"]
            for case in cases if case["kind"] == "placement"
            and case["payload"]["observation"].get("observed_location_id")
        )
        yield {
            "project_id": project_id,
            "project_name": project["name"],
            "project_record": project["record"],
            "order_id": record["order_id"],
            "file": f"{project_id}-sticker-sheet.pdf",
            "stickers": stickers,
            "room_and_zone_markers": sorted(locations),
        }


def text(pdf, x, y, value, size=10, *, bold=False, color=INK):
    pdf.setFillColor(color)
    pdf.setFont("Helvetica-Bold" if bold else "Helvetica", size)
    pdf.drawString(x, y, value)


def cut_outline(pdf, x, y, width, height):
    pdf.setStrokeColor(colors.HexColor("#7c8688"))
    pdf.setLineWidth(0.45)
    pdf.setDash(2, 1.7)
    pdf.rect(x, y, width, height)
    pdf.setDash()


def product_sticker(pdf, x, y, record):
    cut_outline(pdf, x, y, STICKER_WIDTH, STICKER_HEIGHT)
    left, top = x + 9, y + STICKER_HEIGHT
    text(pdf, left, top - 15, record["company"], 8.3, bold=True)
    text(pdf, left, top - 25, "TRAINING SAMPLE", 6.2, color=MUTED)
    text(pdf, left, top - 44, "ASSET ID", 6.8, bold=True, color=MUTED)
    text(pdf, left + 38, top - 44, record["asset_id"], 13.5, bold=True)
    text(pdf, left, top - 56, f'MODEL  {record["model"]}', 7.3)
    text(pdf, left, top - 67, f'S/N  {record["serial_number"]}', 7.3)
    assignment = record["assigned_locations"]
    location = "   |   ".join(
        f"{label}  {assignment[purpose]}"
        for purpose, label in (("installation", "INSTALL"), ("storage", "STORE"))
        if purpose in assignment
    )
    text(pdf, left, top - 78, location, 7.0, bold=True)
    barcode = Code128(record["barcode_value"], barWidth=0.34 * mm, barHeight=8 * mm,
                      lquiet=3.4 * mm, rquiet=3.4 * mm)
    barcode.drawOn(pdf, x + (STICKER_WIDTH - barcode.width) / 2, y + 8)


def location_marker(pdf, x, y, identifier):
    cut_outline(pdf, x, y, SIGN_WIDTH, SIGN_HEIGHT)
    pdf.setFillColor(INK)
    pdf.setFont("Helvetica-Bold", 7)
    pdf.drawCentredString(x + SIGN_WIDTH / 2, y + 53, "CURRENT LOCATION")
    pdf.setFont("Helvetica-Bold", 17)
    pdf.drawCentredString(x + SIGN_WIDTH / 2, y + 30, identifier)
    pdf.setFillColor(MUTED)
    pdf.setFont("Helvetica", 7)
    pdf.drawCentredString(x + SIGN_WIDTH / 2, y + 13, "SITE CONTEXT DEMO")


def draw_sheet(path, project):
    pdf = canvas.Canvas(str(path), pagesize=A4, invariant=1)
    pdf.setTitle(f'{project["project_name"]} | Equipment stickers')
    pdf.setAuthor("Site Context")
    width, height = A4
    text(pdf, MARGIN, height - 46, "SITE CONTEXT  /  PRINT KIT", 9, bold=True, color=MUTED)
    text(pdf, MARGIN, height - 78, project["project_name"], 23, bold=True)
    text(pdf, MARGIN, height - 100, f'{project["project_id"]}   /   PO {project["order_id"]}', 10, color=MUTED)
    text(pdf, MARGIN, height - 129, "Print on A4 at Actual size (100%). Trim along the dashed lines.", 10)
    text(pdf, MARGIN, height - 160, "Equipment stickers", 12, bold=True)
    text(pdf, MARGIN + 141, height - 160, "60 × 40 mm   •   Two copies of each asset ID", 9, color=MUTED)
    top = height - 173
    for record in project["stickers"]:
        bottom = top - STICKER_HEIGHT
        for column in range(2):
            product_sticker(pdf, MARGIN + column * (STICKER_WIDTH + 15), bottom, record)
        top = bottom - 13

    text(pdf, MARGIN, top - 14, "Door and zone markers", 12, bold=True)
    text(pdf, MARGIN + 141, top - 14, "Mount these near the item’s actual location.", 9, color=MUTED)
    marker_bottom = top - 25 - SIGN_HEIGHT
    for index, identifier in enumerate(project["room_and_zone_markers"]):
        location_marker(pdf, MARGIN + index * (SIGN_WIDTH + 13), marker_bottom, identifier)

    note = marker_bottom - 31
    text(pdf, MARGIN, note, "Use the same sticker when you move the item between test rooms.", 10, bold=True)
    text(pdf, MARGIN, note - 17, "Show the equipment sticker and the separate door or zone marker in your photo or clip.", 9.4)
    text(pdf, MARGIN, note - 32, "The barcode carries the printed asset ID. INSTALL and STORE show the planned assignments.", 9.4)
    pdf.setStrokeColor(INK)
    pdf.setLineWidth(0.6)
    pdf.line(MARGIN, 55, MARGIN + 50 * mm, 55)
    for x in (MARGIN, MARGIN + 50 * mm):
        pdf.line(x, 52, x, 58)
    text(pdf, MARGIN, 40, "50 mm print scale", 8, color=MUTED)
    pdf.setFillColor(MUTED)
    pdf.setFont("Helvetica", 8)
    pdf.drawRightString(width - MARGIN, 40, "Fictional company names and serial numbers")
    pdf.save()


def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    projects = list(project_sheets())
    for project in projects:
        draw_sheet(OUTPUT / project["file"], project)
    data_path = OUTPUT / "sticker-data.json"
    data = {
        "synthetic": True,
        "equipment_sticker_size_mm": [60, 40],
        "label_print_scale_percent": 100,
        "projects": projects,
    }
    data_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    with ZipFile(OUTPUT / "all-project-sticker-sheets.zip", "w", compression=ZIP_DEFLATED) as archive:
        for path in [OUTPUT / project["file"] for project in projects] + [data_path]:
            archive.writestr(ZipInfo(path.name), path.read_bytes(), compress_type=ZIP_DEFLATED)
    print(f"Built {len(projects)} sheets and sticker data in {OUTPUT}")


if __name__ == "__main__":
    main()
