"""Generate the two SYNTHETIC sample estimate PDFs used for the demo and tests.

    python scripts/generate_samples.py            # writes ../samples/*.pdf

All companies, people, addresses and claim numbers are fictional. The expected
comparison results are documented in samples/EXPECTED_RESULTS.md.
"""

from __future__ import annotations

import sys
from decimal import Decimal
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

OUT = Path(__file__).resolve().parents[2] / "samples"

# (line, code, description, qty, unit, unit_price, total)  -- None unit_price prints "--"
CONTRACTOR = {
    "title": "CONTRACTOR ESTIMATE",
    "company": "Sample Restoration Co. (fictional)",
    "file": "sample_contractor_estimate.pdf",
    "pages": [
        [
            ("ROOM", "Water Mitigation"),
            ("1", "WTR-EXT", "Water extraction from carpeted floor", "420.00", "SF", "0.95", "399.00"),
            ("2", "WTR-DHM", "Dehumidifier (per 24 hr period) - large", "6.00", "EA", "85.00", "510.00"),
            ("3", "WTR-AIR", "Air mover (per 24 hr period)", "18.00", "EA", "32.00", "576.00"),
            ("4", "WTR-ANT", "Apply antimicrobial agent to affected area", "420.00", "SF", "0.30", "126.00"),
            ("ROOM", "Kitchen"),
            ("5", "DRY-12", 'Remove & replace drywall - 1/2"', "160.00", "SF", "2.40", "384.00"),
            ("6", "CAB-DR", "Detach & reset base cabinets", "14.00", "LF", "28.50", "399.00"),
            ("7", "CAB-DR", "Detach & reset base cabinets", "14.00", "LF", "28.50", "399.00"),
            ("8", "PNT-WL", "Seal & paint walls - two coats", "480.00", "SF", "1.15", "552.00"),
            ("9", "FLR-VNL", "Vinyl floor covering - sheet goods", "18.00", "SY", "45.00", "810.00"),
            ("10", "CTR-LAM", "Laminate countertop - remove & replace", "12.00", "LF", "42.00", "504.00"),
        ],
        [
            ("ROOM", "Living Room"),
            ("11", "CPT-PAD", "Carpet pad - replace", "420.00", "SF", "0.68", "285.60"),
            ("12", "CPT-MID", "Carpet - mid grade (incl. 10% waste)", "462.00", "SF", "3.10", "1,432.20"),
            ("13", "BSB-RR", "Remove & replace baseboard", "42.00", "LF", "4.75", "199.50"),
            ("14", "", "Paint trim - two coats", "64.00", "LF", "1.40", "89.60"),
            ("ROOM", "General"),
            ("15", "CON-MOV", "Contents - move out then reset", "1.00", "EA", "225.00", "225.00"),
            ("16", "DEB-HAUL", "Haul debris - per pickup truck load", "2.00", "EA", "150.00", "300.00"),
        ],
    ],
    "stated_total": "7,190.90",
}

ADJUSTER = {
    "title": "ADJUSTER ESTIMATE",
    "company": "Sample Mutual Insurance (fictional)",
    "file": "sample_adjuster_estimate.pdf",
    "pages": [
        [
            ("ROOM", "Water Mitigation"),
            ("1", "WTR-EXT", "Water extraction - carpeted floor", "420.00", "SF", "0.95", "399.00"),
            ("2", "WTR-DHM", "Dehumidifier - large (per 24 hr)", "4.00", "EA", "85.00", "340.00"),
            ("3", "WTR-AIR", "Air mover (per 24 hr)", "18.00", "EA", "28.00", "504.00"),
            ("ROOM", "Kitchen"),
            ("4", "DRY-12", 'R&R drywall 1/2" - hung, taped, ready for texture', "120.00", "SF", "2.25", "270.00"),
            ("5", "", "Paint walls - seal & two coats", "480.00", "SF", "1.15", "552.00"),
            ("6", "", "Mask and prep for paint - plastic, paper, tape", "80.00", "LF", "1.10", "88.00"),
            ("7", "FLR-VNL", "Vinyl floor covering (sheet goods)", "160.00", "SF", "4.75", "760.00"),
            ("8", "CTR-LAM", "Countertop - laminate", "25.00", "SF", "18.00", "450.00"),
        ],
        [
            ("ROOM", "Living Room"),
            ("9", "CPT-PAD", "Carpet pad", "420.00", "SF", "0.68", "285.60"),
            ("10", "CPT-MID", "Carpet - mid grade", "420.00", "SF", "3.10", "1,302.00"),
            ("11", "BSB-RR", "Baseboard - remove & replace", "42.00", "LF", "4.95", "207.90"),
            ("12", "", "Paint baseboard - two coats", "42.00", "LF", "1.40", "58.80"),
            ("13", "", "Paint door/window trim - two coats", "22.00", "LF", "1.40", "30.80"),
            ("ROOM", "General"),
            ("14", "DEB-HAUL", "Haul debris - pickup truck load", "1.00", "EA", None, "150.00"),
        ],
    ],
    "stated_total": "5,398.10",
}

NAVY = colors.HexColor("#1F2937")


def _check_totals(spec: dict) -> None:
    total = Decimal(0)
    for page in spec["pages"]:
        for row in page:
            if row[0] == "ROOM":
                continue
            _, _, _, qty, _, price, line_total = row
            lt = Decimal(line_total.replace(",", ""))
            if price is not None:
                assert Decimal(qty) * Decimal(price) == lt, f"arithmetic error in {row}"
            total += lt
    assert total == Decimal(spec["stated_total"].replace(",", "")), f"stated total mismatch: {total}"


def draw(spec: dict, path: Path) -> None:
    _check_totals(spec)
    c = canvas.Canvas(str(path), pagesize=letter)
    c.setTitle(f"{spec['title'].title()} - synthetic sample")
    c.setAuthor("Resync sample generator")
    w, h = letter
    n_pages = len(spec["pages"])
    for p_idx, rows in enumerate(spec["pages"], start=1):
        y = h - 50
        c.setFont("Helvetica-Bold", 15)
        c.setFillColor(NAVY)
        c.drawString(40, y, spec["title"])
        c.setFont("Helvetica-Bold", 9)
        c.setFillColor(colors.HexColor("#B91C1C"))
        c.drawRightString(w - 40, y, "SYNTHETIC SAMPLE - NOT A REAL CLAIM")
        c.setFillColor(NAVY)
        c.setFont("Helvetica", 9)
        y -= 16
        c.drawString(40, y, spec["company"])
        y -= 12
        c.drawString(40, y, "Claim: SAMPLE-0001    Insured: Jordan Sample    Loss type: Water")
        y -= 12
        c.drawString(40, y, "Property: 100 Example Way, Riverside, CA (fictional)")
        y -= 22
        c.setFont("Helvetica-Bold", 8.5)
        c.drawString(40, y, "#")
        c.drawString(60, y, "Code")
        c.drawString(118, y, "Description")
        c.drawRightString(418, y, "Qty")
        c.drawString(426, y, "Unit")
        c.drawRightString(500, y, "Unit Price")
        c.drawRightString(w - 40, y, "Total")
        y -= 5
        c.line(40, y, w - 40, y)
        y -= 14
        for row in rows:
            if row[0] == "ROOM":
                y -= 4
                c.setFont("Helvetica-Bold", 9.5)
                c.drawString(40, y, f"Room: {row[1]}")
                y -= 15
                continue
            line, code, desc, qty, unit, price, total = row
            c.setFont("Helvetica", 8.5)
            c.drawString(40, y, line)
            if code:
                c.drawString(60, y, code)
            c.drawString(118, y, desc)
            c.drawRightString(418, y, qty)
            c.drawString(426, y, unit)
            c.drawRightString(500, y, price if price is not None else "--")
            c.drawRightString(w - 40, y, total)
            y -= 14
        if p_idx == n_pages:
            y -= 6
            c.line(40, y + 8, w - 40, y + 8)
            c.setFont("Helvetica-Bold", 9.5)
            c.drawString(40, y - 4, "Line Item Total")
            c.drawRightString(w - 40, y - 4, spec["stated_total"])
            c.setFont("Helvetica", 8)
            c.drawString(40, y - 24, "Notes: Synthetic data created for software testing. Prices are illustrative only.")
        c.setFont("Helvetica", 7.5)
        c.drawRightString(w - 40, 30, f"Page {p_idx} of {n_pages}")
        c.showPage()
    c.save()


def main(out_dir: Path = OUT) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    for spec in (CONTRACTOR, ADJUSTER):
        draw(spec, out_dir / spec["file"])
        print("wrote", out_dir / spec["file"])


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else OUT)
