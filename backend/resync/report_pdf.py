"""Comparison report PDF (landscape) built from a stored ComparisonResult."""

from __future__ import annotations

import io
from datetime import datetime, timezone
from decimal import Decimal
from xml.sax.saxutils import escape

from reportlab.lib.pagesizes import landscape, letter
from reportlab.lib.units import inch
from reportlab.platypus import KeepTogether, SimpleDocTemplate, Spacer, Table, TableStyle

from .compare import ComparisonResult
from .models import ComparisonRow, LineItem
from .money import usd
from .pdf_common import BRAND_BLUE, BRAND_LIGHT, GRID, NEGATIVE, POSITIVE, P, Pm, page_decorator

TYPE_LABELS = {
    "missing_from_adjuster": "Missing from adjuster estimate",
    "missing_from_contractor": "Not in contractor estimate",
    "quantity_difference": "Quantity difference",
    "unit_price_difference": "Unit price difference",
    "total_difference": "Total difference",
    "ambiguous_match": "Ambiguous match",
    "incompatible_units": "Incompatible units",
    "uncertain_match": "Uncertain match",
    "insufficient_data": "Insufficient data",
    "possible_duplicate": "Possible duplicate",
    "none": "No difference",
}

SECTIONS = [
    ("contractor_higher", "Contractor estimate higher (ranked by dollar gap)",
     "Confirmed differences where the contractor amount exceeds the adjuster amount. Largest gap first."),
    ("adjuster_higher", "Adjuster estimate higher (negative differences)",
     "Confirmed differences where the adjuster amount is higher, including items only in the adjuster estimate."),
    ("needs_review", "Needs review (not confirmed)",
     "Uncertain, ambiguous or unit-incompatible matches. These are not included in any gap total until the "
     "contractor reviews them."),
    ("possible_duplicate", "Possible duplicate entries",
     "Repeated identical entries within one estimate. Excluded from totals so work is not counted twice."),
    ("no_difference", "Matched with no difference", "Equivalent entries with equal line totals."),
]


def _items(n: int) -> str:
    return f"{n} item" if n == 1 else f"{n} items"


def type_label(t: str) -> str:
    return TYPE_LABELS.get(t, t.replace("_", " ").capitalize())


def _entry_cell(item: LineItem | None, empty: str):
    if item is None:
        return Pm(f"<i>{escape(empty)}</i>", "cell")
    head = f"<b>{escape(item.description)}</b>"
    code = f"{escape(item.code)} · " if item.code else ""
    line = f"line {escape(item.line_number)}, " if item.line_number else ""
    qty = f"{item.quantity:,.2f}" if item.quantity is not None else "qty n/l"
    unit = f" {escape(item.unit)}" if item.unit else ""
    price = usd(item.unit_price) if item.unit_price is not None else "price n/l"
    room = f"<br/>{escape(item.room)}" if item.room else ""
    return Pm(f"{head}<br/>{code}{line}p.{item.page} · {qty}{unit} @ {price}{room}", "cell")


def _amount(item: LineItem | None) -> str:
    if item is None:
        return "—"
    t = item.effective_total
    if t is None:
        return "not listed"
    return usd(t) + (" *" if item.total_is_derived else "")


def _gap_cell(row: ComparisonRow):
    if row.gap is None:
        if row.indicative_difference is not None:
            return Pm(f"<i>{escape(usd(row.indicative_difference, signed=True))}<br/>unconfirmed</i>", "cell_right")
        return Pm("<i>n/a</i>", "cell_right")
    color = POSITIVE if row.gap > 0 else (NEGATIVE if row.gap < 0 else None)
    text = escape(usd(row.gap, signed=True))
    if color is not None:
        return Pm(f"<font color='{color.hexval()}'><b>{text}</b></font>", "cell_right")
    return Pm(text, "cell_right")


WIDTHS = [0.45 * inch, 2.75 * inch, 2.75 * inch, 1.3 * inch, 0.95 * inch, 0.95 * inch, 0.85 * inch]


def _adjuster_side(r: ComparisonRow):
    if r.adjuster is None and r.candidates:
        cell = Pm(
            "<br/>".join(
                f"<b>{escape(c.item.description)}</b> ({escape(c.item.label.replace('Adjuster Estimate ', ''))}, "
                f"{escape(_amount(c.item))}, {round(c.score * 100)}%)"
                for c in r.candidates
            ),
            "cell",
        )
        amount = usd(sum((c.item.effective_total or Decimal(0) for c in r.candidates), Decimal(0))) + " (cand.)"
        return cell, amount
    empty = "Not in adjuster estimate" if r.contractor else "—"
    return _entry_cell(r.adjuster, empty), _amount(r.adjuster)


AI_KIND_LABELS = {
    "code_consideration": "Possible code consideration",
    "documentation": "Documentation",
    "scope_check": "Scope check",
}


def _ai_notes_markup(notes: list[dict]) -> str:
    return "".join(
        f"<br/><font color='#7a4b00'><b>AI suggestion (verify) - {escape(AI_KIND_LABELS.get(n['kind'], n['kind']))}:</b> "
        f"{escape(n['text'])} <i>Verify with: {escape(n['verify_with'])}.</i></font>"
        for n in notes
    )


def _section_tables(rows: list[ComparisonRow], ai_notes: dict[str, list[dict]] | None = None) -> list:
    """Header table plus one small table per row, so a row never splits from its reasoning."""
    header = Table(
        [[Pm(h, "header_cell") for h in ("#", "Contractor entry", "Adjuster entry", "Type", "Contractor $", "Adjuster $", "Gap")]],
        colWidths=WIDTHS,
    )
    header.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), BRAND_BLUE)]))
    out: list = [header]
    for r in rows:
        adj_cell, adj_amount = _adjuster_side(r)
        data = [
            [
                P(str(r.rank) if r.rank else r.id, "cell"),
                _entry_cell(r.contractor, "Not in contractor estimate"),
                adj_cell,
                P(", ".join(type_label(t) for t in r.discrepancy_types), "cell"),
                P(_amount(r.contractor), "cell_right"),
                P(adj_amount, "cell_right"),
                _gap_cell(r),
            ],
            ["", Pm(" ".join(escape(x) for x in r.reasoning) + _ai_notes_markup((ai_notes or {}).get(r.id, [])),
                    "reason"), "", "", "", "", ""],
        ]
        t = Table(data, colWidths=WIDTHS)
        t.setStyle(TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("SPAN", (1, 1), (-1, 1)),
            ("LINEBELOW", (0, 1), (-1, 1), 0.4, GRID),
            ("LEFTPADDING", (0, 0), (-1, -1), 4),
            ("RIGHTPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 1), (-1, 1), 6),
        ]))
        out.append(t)
    return out


def _kv_table(pairs: list[tuple[str, str]], widths=(2.6 * inch, 1.6 * inch)) -> Table:
    t = Table([[P(k, "cell_bold"), P(v, "cell_right")] for k, v in pairs], colWidths=list(widths))
    t.setStyle(TableStyle([
        ("LINEBELOW", (0, 0), (-1, -1), 0.4, GRID),
        ("BACKGROUND", (0, 0), (0, -1), BRAND_LIGHT),
    ]))
    return t


def build_report_pdf(result: ComparisonResult) -> bytes:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf, pagesize=landscape(letter), leftMargin=0.5 * inch, rightMargin=0.5 * inch,
        topMargin=0.6 * inch, bottomMargin=0.5 * inch, title="Resync Comparison Report",
        author="Resync",
    )
    s = result.summary
    counts = s["counts"]
    story = [
        P("Estimate Comparison Report", "title"),
        P(
            f"Generated {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC · Comparison {result.id[:8]} · "
            "Gap = contractor amount minus adjuster amount.",
            "subtitle",
        ),
        Spacer(1, 6),
        P(
            "This report lists differences between two estimates. A difference is not proof that additional "
            "payment is owed, and no amount in this report is an approved payment. The contractor should verify "
            "every item against the original documents before using it in a supplement request.",
            "note",
        ),
        P("Summary", "h2"),
    ]
    summary_pairs = [
        ("Contractor estimate total (items read)", usd(Decimal(s["contractor_total"]))),
        ("Adjuster estimate total (items read)", usd(Decimal(s["adjuster_total"]))),
        ("Net difference", usd(Decimal(s["net_difference"]), signed=True)),
        (f"Contractor higher ({_items(counts['contractor_higher'])})", usd(Decimal(s["contractor_higher_total"]), signed=True)),
        (f"Adjuster higher ({_items(counts['adjuster_higher'])})", usd(Decimal(s["adjuster_higher_total"]), signed=True)),
        (f"Needs review ({_items(counts['needs_review'])}, contractor amount)", usd(Decimal(s["needs_review_contractor_amount"]))),
        (f"Possible duplicates ({_items(counts['possible_duplicate'])}, excluded)", usd(Decimal(s["duplicate_contractor_amount"]) + Decimal(s["duplicate_adjuster_amount"]))),
        ("Matched with no difference", _items(counts["no_difference"])),
    ]
    checks = []
    for d in (result.contractor, result.adjuster):
        dd = d.to_dict()
        stated = "not found" if dd["stated_total"] is None else usd(Decimal(dd["stated_total"]))
        ok = {True: "matches", False: "DOES NOT MATCH", None: "not checked"}[dd["stated_total_matches"]]
        checks.append((f"{dd['label']}: read by", "AI (Claude)" if d.method == "ai" else "Standard parser"))
        checks.append((f"{dd['label']}: pages / items read", f"{dd['page_count']} / {dd['item_count']}"))
        checks.append((f"{dd['label']}: stated total", f"{stated} ({ok})"))
        checks.append((f"{dd['label']}: unrecognized lines", str(len(dd["unparsed_lines"]))))
    story.append(Table(
        [[_kv_table(summary_pairs), _kv_table(checks, widths=(2.9 * inch, 1.6 * inch))]],
        colWidths=[4.6 * inch, 4.8 * inch],
        style=TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0)]),
    ))
    warnings = result.contractor.warnings + result.adjuster.warnings
    for w in warnings:
        story.append(Spacer(1, 3))
        story.append(P(f"Note: {w}", "note"))

    ai_notes: dict[str, list[dict]] = {}
    if result.ai_review:
        review = result.ai_review
        for n in review["notes"]:
            ai_notes.setdefault(n["row_id"], []).append(n)
        where = f" for {review['location']}" if review.get("location") else ""
        story.append(P(f"AI considerations to verify{where}", "h2"))
        story.append(P(review["disclaimer"], "note"))
        story.append(Spacer(1, 3))
        story.append(P(review["summary"], "cell"))

    for cat, title, blurb in SECTIONS:
        rows = [r for r in result.rows if r.category == cat]
        if not rows:
            continue
        tables = _section_tables(rows, ai_notes)
        story.append(KeepTogether([P(f"{title} ({len(rows)})", "h2"), P(blurb, "note"), Spacer(1, 3)] + tables[:2]))
        story.extend(KeepTogether([t]) for t in tables[2:])
    story.append(Spacer(1, 8))
    story.append(P("* Total computed from quantity x unit price because the estimate did not print a line total. "
                   "n/l = not listed on the estimate. Percentages are description similarity scores.", "note"))
    doc.build(story, onFirstPage=page_decorator("Comparison Report"), onLaterPages=page_decorator("Comparison Report"))
    return buf.getvalue()
