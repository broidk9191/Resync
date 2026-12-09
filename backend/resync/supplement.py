"""Supplement request drafts built only from contractor-selected, reviewed rows.

The contractor chooses which rows to include, may correct the requested amount
and add notes. The total is always recomputed here from the validated
selections; free-text edits to the letter never change the computed total.
"""

from __future__ import annotations

import io
import re
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from xml.sax.saxutils import escape

from reportlab.lib.pagesizes import letter
from reportlab.lib.units import inch
from reportlab.platypus import KeepTogether, SimpleDocTemplate, Spacer, Table, TableStyle

from .compare import ComparisonResult
from .models import ComparisonRow, LineItem
from .money import ZERO, parse_user_amount, usd
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import Paragraph

from .pdf_common import BRAND_BLUE, BRAND_LIGHT, GRID, STYLES, P, Pm, page_decorator

SELECTABLE = {"contractor_higher", "needs_review"}
MAX_NOTE = 2000
MAX_TEXT = 100_000

CLAIM_FIELDS = [
    ("carrier", "Insurance carrier"),
    ("claim_number", "Claim number"),
    ("insured_name", "Insured"),
    ("property_address", "Property address"),
    ("date_of_loss", "Date of loss"),
    ("contractor_company", "Contractor"),
    ("contractor_contact", "Contact"),
]


class SelectionError(ValueError):
    pass


@dataclass
class Selection:
    row_id: str
    requested_amount: str | int | float
    note: str = ""
    reviewed: bool = False  # required for needs_review rows


@dataclass
class SupplementItem:
    row: ComparisonRow
    requested: Decimal
    note: str

    @property
    def computed_gap(self) -> Decimal | None:
        return self.row.gap if self.row.gap is not None else self.row.indicative_difference

    @property
    def adjusted(self) -> bool:
        return self.computed_gap is None or self.requested != self.computed_gap

    @property
    def title(self) -> str:
        item = self.row.contractor or self.row.adjuster
        return item.description if item else self.row.id

    def to_dict(self) -> dict:
        from .money import fmt

        item = self.row.contractor
        adj = self.row.adjuster
        return {
            "row_id": self.row.id,
            "title": self.title,
            "room": self.row.room,
            "category": self.row.category,
            "discrepancy_types": self.row.discrepancy_types,
            "contractor_amount": fmt(item.effective_total) if item else None,
            "adjuster_amount": fmt(adj.effective_total) if adj else None,
            "computed_gap": fmt(self.computed_gap),
            "requested_amount": fmt(self.requested),
            "adjusted_by_contractor": self.adjusted,
            "note": self.note,
            "justification": justification(self.row),
        }


@dataclass
class SupplementDraft:
    items: list[SupplementItem]
    total: Decimal
    text: str
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        from .money import fmt

        return {
            "items": [i.to_dict() for i in self.items],
            "total": fmt(self.total),
            "item_count": len(self.items),
            "text": self.text,
            "warnings": self.warnings,
        }


def validate_selections(result: ComparisonResult, selections: list[Selection]) -> list[SupplementItem]:
    if not selections:
        raise SelectionError("Select at least one discrepancy to include in the supplement.")
    seen: set[str] = set()
    items: list[SupplementItem] = []
    for sel in selections:
        row = result.row(sel.row_id)
        if row is None:
            raise SelectionError(f"Unknown discrepancy {sel.row_id!r}.")
        if sel.row_id in seen:
            raise SelectionError(f"Discrepancy {sel.row_id} was selected more than once.")
        seen.add(sel.row_id)
        if row.category not in SELECTABLE or row.contractor is None:
            raise SelectionError(
                f"Discrepancy {sel.row_id} ({row.category.replace('_', ' ')}) cannot be included in a supplement request."
            )
        if row.category == "needs_review" and not sel.reviewed:
            raise SelectionError(
                f"Discrepancy {sel.row_id} is an unconfirmed match. Mark it as reviewed before including it."
            )
        try:
            amount = parse_user_amount(sel.requested_amount)
        except ValueError as exc:
            raise SelectionError(f"{row.contractor.description}: {exc}") from exc
        note = (sel.note or "").strip()
        if len(note) > MAX_NOTE:
            raise SelectionError(f"Note for {sel.row_id} is longer than {MAX_NOTE} characters.")
        items.append(SupplementItem(row=row, requested=amount, note=note))
    # Keep the report's ranking order for a predictable draft.
    order = {r.id: i for i, r in enumerate(result.rows)}
    items.sort(key=lambda i: order[i.row.id])
    return items


def _qty(item: LineItem) -> str:
    if item.quantity is None:
        return "quantity not listed"
    return f"{item.quantity:,.2f} {item.unit or ''}".strip()


def _amounts(item: LineItem) -> str:
    price = f" at {usd(item.unit_price)}/{item.unit}" if item.unit_price is not None and item.unit else ""
    total = usd(item.effective_total) if item.effective_total is not None else "no total listed"
    return f"{_qty(item)}{price}, total {total}"


def justification(row: ComparisonRow) -> list[str]:
    """Letter-ready statements derived only from the two estimates' entries."""
    c, a = row.contractor, row.adjuster
    out: list[str] = []
    types = set(row.discrepancy_types)
    if c is None:
        return out
    ref = f"line {c.line_number}" if c.line_number else c.id
    if "missing_from_adjuster" in types:
        out.append(f"Our estimate includes this item ({ref}: {_amounts(c)}); it does not appear in the adjuster's estimate.")
    elif row.candidates:
        out.append(f"Our estimate ({ref}): {_amounts(c)}.")
        for cand in row.candidates:
            ci = cand.item
            aref = f"line {ci.line_number}" if ci.line_number else ci.id
            out.append(f"Related adjuster entry ({aref}): \"{ci.description}\", {_amounts(ci)}.")
    elif a is not None:
        aref = f"line {a.line_number}" if a.line_number else a.id
        out.append(f"Our estimate ({ref}): {_amounts(c)}.")
        out.append(f"Adjuster's estimate ({aref}): {_amounts(a)}.")
        if "quantity_difference" in types:
            out.append("The quantities differ.")
        if "unit_price_difference" in types:
            out.append("The unit prices differ.")
        if "total_difference" in types:
            out.append("The line totals differ.")
    return out


def _field(info: dict, key: str, label: str) -> str:
    value = str(info.get(key) or "").strip()
    return value if value else f"[{label}]"


def build_draft_text(items: list[SupplementItem], total: Decimal, info: dict, today: date | None = None) -> str:
    today = today or date.today()
    lines = [
        "SUPPLEMENT REQUEST (DRAFT - review and edit before sending)",
        "",
        f"Date: {today:%B %d, %Y}",
        f"To: {_field(info, 'carrier', 'Insurance carrier')}",
        f"Claim number: {_field(info, 'claim_number', 'Claim number')}",
        f"Insured: {_field(info, 'insured_name', 'Insured name')}",
        f"Property address: {_field(info, 'property_address', 'Property address')}",
        f"Date of loss: {_field(info, 'date_of_loss', 'Date of loss')}",
        f"From: {_field(info, 'contractor_company', 'Contractor company')}",
        "",
        "Re: Request for review of additional and adjusted line items",
        "",
        "We compared our repair estimate with the adjuster's estimate for this claim and ask that you review "
        f"the {len(items)} item(s) below, totaling {usd(total)}.",
        "",
    ]
    for n, it in enumerate(items, start=1):
        room = f" ({it.row.room})" if it.row.room else ""
        lines.append(f"{n}. {it.title}{room}")
        lines.append(f"   Requested amount: {usd(it.requested)}")
        for j in justification(it.row):
            lines.append(f"   - {j}")
        if it.note:
            lines.append(f"   Notes: {it.note}")
        else:
            lines.append("   Notes: [Add supporting documentation, e.g. photos, measurements or invoices]")
        lines.append("")
    lines += [
        f"Total requested: {usd(total)}",
        "",
        "These amounts are requested for your review; they are not approved payments. Supporting documentation "
        "is attached or available on request. Please contact us with any questions.",
        "",
        "Sincerely,",
        _field(info, "contractor_contact", "Name, title, phone, email"),
        _field(info, "contractor_company", "Contractor company"),
    ]
    return "\n".join(lines)


def _clean_info(info: dict | None) -> dict:
    info = info or {}
    out = {}
    for key, _ in CLAIM_FIELDS:
        value = str(info.get(key) or "").strip()
        if len(value) > 300:
            raise SelectionError(f"{key.replace('_', ' ').capitalize()} is too long.")
        out[key] = value
    return out


def create_draft(result: ComparisonResult, selections: list[Selection], info: dict | None = None,
                 edited_text: str | None = None, today: date | None = None) -> SupplementDraft:
    items = validate_selections(result, selections)
    total = sum((i.requested for i in items), ZERO)
    info = _clean_info(info)
    warnings: list[str] = []
    if edited_text is not None and edited_text.strip():
        if len(edited_text) > MAX_TEXT:
            raise SelectionError("The draft text is too long.")
        text = edited_text
        if usd(total) not in text:
            warnings.append(
                f"The edited draft text does not mention the computed total of {usd(total)}. "
                "Check that the amounts in your text match the itemized summary."
            )
    else:
        text = build_draft_text(items, total, info, today)
    for it in items:
        if it.adjusted and it.computed_gap is not None:
            warnings.append(
                f"\"{it.title}\": requested {usd(it.requested)} differs from the computed difference "
                f"{usd(it.computed_gap, signed=True)} (changed by contractor)."
            )
    return SupplementDraft(items=items, total=total, text=text, warnings=warnings)


def itemized_summary_text(draft: SupplementDraft) -> str:
    lines = ["", "", "ATTACHMENT A - ITEMIZED SUMMARY (calculated by Resync from the selected items)", ""]
    for n, it in enumerate(draft.items, start=1):
        room = f" [{it.row.room}]" if it.row.room else ""
        lines.append(f"{n:>2}. {it.title}{room}: {usd(it.requested)}")
    lines.append(f"    Total requested: {usd(draft.total)}")
    lines.append("    Requested amounts are subject to carrier review and are not approved payments.")
    return "\n".join(lines)


def build_supplement_pdf(draft: SupplementDraft) -> bytes:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf, pagesize=letter, leftMargin=0.9 * inch, rightMargin=0.9 * inch,
        topMargin=0.75 * inch, bottomMargin=0.6 * inch, title="Supplement Request (Draft)", author="Resync",
    )
    story = []
    for block in re.split(r"\n", draft.text):
        if not block.strip():
            story.append(Spacer(1, 7))
            continue
        indent = len(block) - len(block.lstrip(" "))
        text = block.strip()
        hanging = 9 if text.startswith("- ") else 0
        style = ParagraphStyle(
            f"letter_{indent}_{hanging}", parent=STYLES["letter"],
            leftIndent=indent * 4 + hanging, firstLineIndent=-hanging,
        )
        story.append(Paragraph(escape(text), style))

    header = [Pm(f"<font color='white'><b>{h}</b></font>", "cell") for h in ("#", "Item", "Room", "Our estimate", "Adjuster estimate", "Requested")]
    data = [header]
    for n, it in enumerate(draft.items, start=1):
        c, a = it.row.contractor, it.row.adjuster
        if a is not None:
            adj = usd(a.effective_total) if a.effective_total is not None else "not listed"
        elif it.row.candidates:
            adj = "see item"
        else:
            adj = "not included"
        data.append([
            P(str(n), "cell"), P(it.title, "cell"), P(it.row.room or "", "cell"),
            P(usd(c.effective_total) if c and c.effective_total is not None else "not listed", "cell_right"),
            P(adj, "cell_right"), P(usd(it.requested), "cell_right"),
        ])
    data.append(["", Pm("<b>Total requested</b>", "cell"), "", "", "", Pm(f"<b>{escape(usd(draft.total))}</b>", "cell_right")])
    table = Table(data, colWidths=[0.3 * inch, 2.6 * inch, 1.0 * inch, 0.95 * inch, 1.0 * inch, 0.85 * inch], repeatRows=1)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), BRAND_BLUE),
        ("LINEBELOW", (0, 0), (-1, -1), 0.4, GRID),
        ("BACKGROUND", (0, -1), (-1, -1), BRAND_LIGHT),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ]))
    story.append(Spacer(1, 14))
    story.append(KeepTogether([
        Pm("<b>Attachment A - Itemized summary</b>", "body"),
        P("Calculated by Resync from the items selected and reviewed by the contractor. Requested amounts are "
          "subject to carrier review and are not approved payments.", "note"),
        Spacer(1, 4),
        table,
    ]))
    doc.build(story, onFirstPage=page_decorator("Supplement Request - Draft"), onLaterPages=page_decorator("Supplement Request - Draft"))
    return buf.getvalue()
