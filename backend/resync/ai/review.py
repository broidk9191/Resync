"""AI "considerations to verify": possible code, documentation and scope points
for the contractor to check before sending a supplement.

Guardrails (the model is instructed, and the output is filtered in code):
* no code section numbers (they vary by jurisdiction and adopted edition and
  the model cannot back them up) - any that slip through are replaced;
* phrased as "may require ... verify with ...", never as a requirement;
* never states that the insurer must pay or approve anything (such notes are dropped);
* notes may only refer to rows that exist in this comparison.

Only line item data and the location the user types are sent; no claim
numbers, names or addresses.
"""

from __future__ import annotations

import json
import re
from typing import Literal

from pydantic import BaseModel, Field

from ..models import ComparisonRow, LineItem
from ..money import fmt, fmt_qty
from .client import call_structured, model_name

MAX_ROWS = 150
MAX_LOCATION_CHARS = 120


class RowNote(BaseModel):
    row_id: str = Field(description="id of the comparison row this note is about")
    kind: Literal["code_consideration", "documentation", "scope_check"]
    text: str = Field(description="One or two plain sentences for the contractor")
    verify_with: str = Field(description="Who or what to verify with, e.g. 'local building department'")


class ReviewOut(BaseModel):
    summary: str = Field(description="Two to four sentences: the main things to verify before sending")
    notes: list[RowNote]


SYSTEM_PROMPT = """You help a restoration contractor prepare to discuss differences between their repair \
estimate and an insurance adjuster's estimate. You receive the compared line items and the property's \
general location. Point out what the contractor should verify before asking for more money.

Kinds of notes:
- code_consideration: where a building code requirement in that area may apply to the work (for example \
drip edge, ice barrier, underlayment, smoke/CO alarms, GFCI/AFCI protection, egress, insulation, \
permits). Building codes are adopted and amended locally and the adopted edition varies, so you do not \
know exactly what applies.
- documentation: what evidence would support the line (photos, measurements, moisture readings, \
manufacturer installation instructions, invoices, permit records).
- scope_check: possible issues in the contractor's own lines (possible duplicate, unit or quantity that \
looks inconsistent, an item the adjuster may have combined into another line).

Strict rules:
- Never cite code section numbers, table numbers or edition years. Name at most the code family \
(e.g. "the residential code", "the electrical code").
- Phrase code points as possibilities: "may require", "check whether". Every code_consideration must say \
to verify with the local building department or permit office.
- Never state or imply that the insurer must pay, owes, or should approve an amount. Never invent prices, \
policy terms, or facts about the property that are not in the data.
- Only write notes for rows where you have something specific and useful to say; skip the rest. Use the \
row ids exactly as given.
- Plain, short sentences. No marketing language."""


_CODE_FAMILIES = r"IRC|IBC|IECC|IPC|IMC|IFC|IEBC|NEC|NFPA|UPC|UMC|CBC|CRC|CEC|FBC"
_SECTION_PATTERNS = [
    # Edition years first ("2021 IRC"), while the code name is still there to anchor them.
    re.compile(r"\b(?:19|20)\d\d\s+(?=(?:" + _CODE_FAMILIES + r"|edition)\b)", re.IGNORECASE),
    re.compile(r"§+\s*[\w.\-()]+"),
    re.compile(r"\b(?:Section|Sec\.|Table|Chapter|Article)\s+[A-Z]?\d[\w.\-()]*", re.IGNORECASE),
    re.compile(r"\b(?:IRC|IBC|IECC|IPC|IMC|IFC|IEBC|NEC|NFPA|UPC|UMC|CBC|CRC|CEC|FBC)[\s-]*(?:20\d\d\s*)?"
               r"(?:[A-Z]{0,2}\d+(?:\.\d+)*(?:\([\w]+\))*)", re.IGNORECASE),
    re.compile(r"\b[RMNEPG]\d{3}(?:\.\d+)+(?:\([\w]+\))*"),
    re.compile(r"\bR\d{3}\b"),  # residential-code style "R302" (R-values like R38 have two digits)
]
_PAYMENT_CLAIM = re.compile(
    r"\b(?:insurer|carrier|adjuster|insurance company|they)\b[^.]{0,40}\b(?:must|has to|is required to|"
    r"is obligated to|owes?|should)\b[^.]{0,20}\b(?:pay|cover|approve|reimburse)", re.IGNORECASE)


def strip_section_numbers(text: str) -> tuple[str, int]:
    count = 0
    started_upper = text[:1].isupper()
    # A reference in parentheses, e.g. "(IRC R905.2.8.5)", is dropped together with the parentheses.
    def _drop_parenthetical(m: re.Match) -> str:
        nonlocal count
        inner = m.group(1)
        if any(p.search(inner) for p in _SECTION_PATTERNS):
            count += 1
            return ""
        return m.group(0)

    text = re.sub(r"\s*\(([^()]*(?:\([^()]*\)[^()]*)*)\)", _drop_parenthetical, text)
    for pattern in _SECTION_PATTERNS:
        text, n = pattern.subn(_code_ref, text)
        count += n
    text = re.sub(r"(?i)\b(?:the\s+)?(" + _CODE_FAMILIES + r")\s+the locally adopted code", r"the \1 as locally adopted",
                  text)
    text = re.sub(r"\b(the)\s+the\b", r"\1", text, flags=re.IGNORECASE)
    text = re.sub(r"\s{2,}", " ", text).replace(" ,", ",").replace(" .", ".").replace(" )", ")").strip()
    if started_upper and text[:1].islower():
        text = text[0].upper() + text[1:]
    return text, count


def _code_ref(match: re.Match) -> str:
    raw = match.group(0)
    family = re.match(r"(?i)(IRC|IBC|IECC|IPC|IMC|IFC|IEBC|NEC|NFPA|UPC|UMC|CBC|CRC|CEC|FBC)", raw)
    if family:
        return f"the {family.group(1).upper()} as locally adopted "
    return "the locally adopted code "


def _item(item: LineItem | None) -> dict | None:
    if item is None:
        return None
    return {
        "description": item.description,
        "code": item.code,
        "room": item.room,
        "quantity": fmt_qty(item.quantity) if item.quantity is not None else None,
        "unit": item.unit,
        "unit_price": fmt(item.unit_price) if item.unit_price is not None else None,
        "total": fmt(item.effective_total) if item.effective_total is not None else None,
    }


def rows_payload(rows: list[ComparisonRow]) -> list[dict]:
    selected = [r for r in rows if r.category != "no_difference"][:MAX_ROWS]
    return [
        {
            "row_id": r.id,
            "category": r.category,
            "difference_types": r.discrepancy_types,
            "gap_contractor_minus_adjuster": fmt(r.gap) if r.gap is not None else None,
            "contractor_line": _item(r.contractor),
            "adjuster_line": _item(r.adjuster),
        }
        for r in selected
    ]


def clean_location(location: str) -> str:
    return re.sub(r"\s+", " ", location or "").strip()[:MAX_LOCATION_CHARS]


def review_rows(rows: list[ComparisonRow], location: str) -> dict:
    """Ask the model for considerations; return a filtered, JSON-ready dict."""
    location = clean_location(location)
    payload = {"property_location": location or "not provided", "rows": rows_payload(rows)}
    content = [{"type": "text", "text": "Compared estimate lines (JSON):\n" + json.dumps(payload, indent=1)}]
    out = call_structured(system=SYSTEM_PROMPT, content=content, schema=ReviewOut, max_tokens=16000)
    return filter_review(out, {r.id for r in rows}, location)


def filter_review(out: ReviewOut, valid_ids: set[str], location: str) -> dict:
    notes: list[dict] = []
    removed_refs = 0
    dropped = 0
    for note in out.notes:
        if note.row_id not in valid_ids:
            dropped += 1
            continue
        text, n = strip_section_numbers(note.text)
        removed_refs += n
        if _PAYMENT_CLAIM.search(text) or not text:
            dropped += 1
            continue
        verify_with, n2 = strip_section_numbers(note.verify_with)
        removed_refs += n2
        if note.kind == "code_consideration" and not verify_with:
            verify_with = "local building department"
        notes.append({"row_id": note.row_id, "kind": note.kind, "text": text,
                      "verify_with": verify_with or "contractor records"})
    summary, n3 = strip_section_numbers(out.summary)
    removed_refs += n3
    if _PAYMENT_CLAIM.search(summary):
        summary = "Review the notes below and verify each point before including it in a supplement."
    return {
        "location": location,
        "model": model_name(),
        "summary": summary,
        "notes": notes,
        "section_references_removed": removed_refs,
        "notes_dropped": dropped,
        "disclaimer": (
            "AI suggestions, not code determinations. Building codes are adopted and amended locally; "
            "verify every point with the local building department, the manufacturer's instructions or your "
            "own records before using it."
        ),
    }
