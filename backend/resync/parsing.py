"""Turn extracted text lines into structured line items.

Supported layout ("Resync standard line-item layout"), one item per text line:

    [#]  [CODE]  DESCRIPTION ...  QTY  UNIT  UNIT_PRICE  TOTAL

* ``#`` optional line number, e.g. ``12`` or ``12.``
* ``CODE`` optional item code: 2-5 capital letters, a hyphen, 1-6 letters/digits
  (e.g. ``DRY-12``, ``WTR-DHM``)
* ``QTY`` number; ``UNIT`` a known unit (SF, LF, EA, SY, SQ, HR, DA, ...)
* ``UNIT_PRICE`` and ``TOTAL`` money, ``$`` and thousands separators allowed
* any numeric column may be ``--`` / ``N/A`` to mean "not listed" (kept distinct
  from zero)
* ``Room: <name>`` / ``Area: <name>`` lines set the room for following items
* ``Line Item Total`` / ``Subtotal`` lines are read as the document's stated total
  and used as a cross-check

Lines that do not fit are returned as unparsed lines so the contractor can see
what was skipped. Nothing is guessed.
"""

from __future__ import annotations

import re
from decimal import Decimal

from .extraction import PageText
from .models import LineItem, ParsedDocument, Source, UnparsedLine
from .money import parse_number, usd
from .normalize import is_known_unit, normalize_unit

_NUM = r"\(?-?\$?[\d,]*\.?\d+\)?"
_DASH = r"(?:-{1,3}|N/A|n/a)"
_ITEM_RE = re.compile(
    rf"^(?P<lead>.+?)\s+(?P<qty>{_NUM}|{_DASH})\s+(?P<unit>[A-Za-z]{{1,5}}\.?|{_DASH})"
    rf"\s+(?P<price>{_NUM}|{_DASH})\s+(?P<total>{_NUM}|{_DASH})$"
)
_LINE_NO_RE = re.compile(r"^(?P<num>\d{1,4})[.)]?\s+(?P<rest>.+)$")
_CODE_RE = re.compile(r"^(?P<code>[A-Z]{2,5}-[A-Z0-9]{1,6})\s+(?P<rest>.+)$")
_ROOM_RE = re.compile(r"^(?:room|area|section|location)\s*[:\-]\s*(?P<room>.+)$", re.IGNORECASE)
_STATED_TOTAL_RE = re.compile(
    rf"^(?:line[\s-]*item[\s-]*total|total[\s-]*line[\s-]*items|sub[\s-]?total)\s*:?\s*(?P<amount>{_NUM})$",
    re.IGNORECASE,
)
_SUMMARY_RE = re.compile(
    r"^(?:grand\s+total|total|sales\s+tax|tax|overhead|profit|o\s*&\s*p|net\s+claim|rcv|acv|"
    r"depreciation|deductible|less\s+deductible)\b",
    re.IGNORECASE,
)

# Arithmetic tolerance: estimating software rounds unit prices, so allow a few cents.
_ARITH_ABS_TOL = Decimal("0.05")
_ARITH_REL_TOL = Decimal("0.001")


def _is_header(line: str) -> bool:
    low = line.lower()
    return "description" in low and ("qty" in low or "quantity" in low)


def parse_item_line(text: str) -> dict | None:
    """Parse one text line. Returns field dict or None if it is not a line item."""
    m = _ITEM_RE.match(text)
    if not m:
        return None
    unit_tok = m["unit"]
    if re.fullmatch(_DASH, unit_tok):
        unit = None
    elif is_known_unit(unit_tok.rstrip(".")):
        unit = normalize_unit(unit_tok.rstrip("."))
    else:
        return None
    try:
        qty = parse_number(m["qty"])
        price = parse_number(m["price"])
        total = parse_number(m["total"])
    except ValueError:
        return None
    if qty is None and price is None and total is None:
        return None

    lead = m["lead"].strip()
    line_number = None
    ln = _LINE_NO_RE.match(lead)
    if ln:
        line_number, lead = ln["num"], ln["rest"].strip()
    code = None
    cm = _CODE_RE.match(lead)
    if cm:
        code, lead = cm["code"], cm["rest"].strip()
    description = lead.strip(" -:")
    if not re.search(r"[A-Za-z]", description):
        return None
    return {
        "line_number": line_number,
        "code": code,
        "description": description,
        "quantity": qty,
        "unit": unit,
        "unit_price": price,
        "total": total,
    }


def _arithmetic_note(qty: Decimal | None, price: Decimal | None, total: Decimal | None) -> str | None:
    if qty is None or price is None or total is None:
        return None
    expected = qty * price
    diff = total - expected
    tol = max(_ARITH_ABS_TOL, abs(expected) * _ARITH_REL_TOL)
    if abs(diff) > tol:
        return (
            f"Printed total {usd(total)} does not equal quantity x unit price "
            f"({usd(expected)}); the printed total is used."
        )
    return None


def parse_document(pages: list[PageText], source: Source) -> ParsedDocument:
    prefix = "C" if source == "contractor" else "A"
    items: list[LineItem] = []
    unparsed: list[UnparsedLine] = []
    stated_total: Decimal | None = None
    room: str | None = None

    for page in pages:
        for text in page.lines:
            rm = _ROOM_RE.match(text)
            if rm:
                room = rm["room"].strip()
                continue
            st = _STATED_TOTAL_RE.match(text)
            if st:
                if stated_total is None:
                    try:
                        stated_total = parse_number(st["amount"])
                    except ValueError:
                        pass
                continue
            if _is_header(text):
                continue
            fields = parse_item_line(text)
            if fields is None:
                # Summary lines (tax, O&P, grand total...) are recognized, not line items.
                if not _SUMMARY_RE.match(text):
                    unparsed.append(UnparsedLine(page=page.number, text=text))
                continue
            notes = []
            for name, label in (("quantity", "Quantity"), ("unit", "Unit"), ("unit_price", "Unit price"), ("total", "Total")):
                if fields[name] is None:
                    notes.append(f"{label} not listed on the estimate.")
            arith = _arithmetic_note(fields["quantity"], fields["unit_price"], fields["total"])
            if arith:
                notes.append(arith)
            items.append(
                LineItem(
                    id=f"{prefix}{len(items) + 1}",
                    source=source,
                    page=page.number,
                    room=room,
                    raw_text=text,
                    notes=notes,
                    **fields,
                )
            )

    doc = ParsedDocument(
        source=source,
        page_count=len(pages),
        items=items,
        unparsed_lines=unparsed,
        stated_total=stated_total,
    )
    if stated_total is not None and abs(stated_total - doc.items_total) >= Decimal("0.01"):
        doc.warnings.append(
            f"The estimate's stated line item total ({usd(stated_total)}) differs from the sum of the "
            f"line items Resync read ({usd(doc.items_total)}). Some lines may not have been recognized; "
            "check the unrecognized lines below."
        )
    if stated_total is None:
        doc.warnings.append(
            "No 'Line Item Total' or 'Subtotal' line was found, so the extracted items could not be "
            "cross-checked against a printed total."
        )
    return doc
