"""Read estimate line items with Claude (works for scanned PDFs and layouts the
rule-based parser does not support).

The model only transcribes. Every number it returns is parsed and re-checked
in code: quantity x unit price (+ tax + O&P) against the printed line total,
and the sum of all lines against the estimate's printed line-item total.
"""

from __future__ import annotations

import base64
import hashlib
import io
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

from pydantic import BaseModel, Field
from pypdf import PdfReader, PdfWriter

from ..extraction import ExtractionError, validate_pdf_bytes
from ..models import SOURCE_LABEL, LineItem, ParsedDocument, Source
from ..money import parse_number, usd
from ..normalize import normalize_unit
from .client import AIError, call_structured

PAGES_PER_CHUNK = 6
MAX_PARALLEL_CALLS = 6
MAX_PAGES = 150
_ARITH_ABS_TOL = Decimal("0.05")
_ARITH_REL_TOL = Decimal("0.002")


# --- Output schema (what the model must return) --------------------------------

class ExtractedItem(BaseModel):
    page: int = Field(description="1-based page number within the pages provided in this request")
    line_number: str | None = Field(description="Line number printed for the item, or null")
    code: str | None = Field(description="Item/selector code printed for the item, or null")
    description: str = Field(description="Item description exactly as printed (join wrapped lines)")
    quantity: str | None = Field(description="Quantity as a plain number, e.g. '160.00'; null if not printed")
    unit: str | None = Field(description="Unit abbreviation as printed, e.g. SF, LF, EA, SQ, SY, HR; null if none")
    unit_price: str | None = Field(description="Unit price as a plain number, e.g. '2.40'; null if not printed")
    tax: str | None = Field(description="Tax amount printed on this line, or null")
    overhead_profit: str | None = Field(description="O&P amount printed on this line, or null")
    total: str | None = Field(description="The line's total / RCV as printed (before depreciation); null if not printed")
    room: str | None = Field(description="Room or area heading this item is listed under, or null if unknown")
    source_text: str = Field(description="The item's printed row as plain text, values separated by spaces")
    uncertain: bool = Field(description="true if any value on this line was hard to read")
    uncertainty_note: str | None = Field(description="What was hard to read, or null")


class ExtractedChunk(BaseModel):
    is_repair_estimate: bool = Field(description="false if these pages are not a repair/construction estimate")
    items: list[ExtractedItem]
    stated_line_item_total: str | None = Field(
        description="If these pages print the total of all line items (RCV, before tax summary/depreciation "
        "adjustments where shown separately), that amount as a plain number; otherwise null"
    )


SYSTEM_PROMPT = """You transcribe line items from construction and restoration repair estimates \
(Xactimate, Symbility, insurer and contractor estimates, typed or scanned) into structured data.

Rules:
- Transcribe only what is printed. Never calculate, estimate, infer or fill in a value that is not \
printed; use null instead. A blank cell is null, not zero.
- Numbers: plain decimals without $ or thousands separators ("1432.20"); negative values with a \
leading "-" (a value in parentheses is negative).
- One item per priced line item. Join a description that wraps onto several printed lines. Do not \
output headings, notes, subtotal/total rows, tax or O&P summary rows, or depreciation summaries as items.
- "total" is the line's total replacement cost (RCV) as printed. If the line also shows tax and/or \
O&P columns, report them in "tax" and "overhead_profit"; do not use ACV as the total.
- "room" is the room/area heading the item appears under (e.g. "Kitchen"). If items at the top of the \
first page continue a room from an earlier page you were not given, use null.
- If a value is hard to read (scan quality, handwriting), give your best reading, set uncertain=true \
and explain in uncertainty_note.
- page numbers are 1-based within the pages you were given."""


# --- Small in-memory cache so re-uploading the same PDF doesn't re-bill ---------

_CACHE_TTL = 60 * 60
_cache: dict[str, tuple[float, list[tuple[int, ExtractedChunk]]]] = {}
_cache_lock = threading.Lock()


def _cache_get(key: str):
    with _cache_lock:
        entry = _cache.get(key)
        if entry and time.monotonic() - entry[0] < _CACHE_TTL:
            return entry[1]
        _cache.pop(key, None)
        return None


def _cache_put(key: str, value) -> None:
    with _cache_lock:
        _cache[key] = (time.monotonic(), value)
        if len(_cache) > 100:
            oldest = min(_cache, key=lambda k: _cache[k][0])
            _cache.pop(oldest, None)


# --- PDF chunking ---------------------------------------------------------------

def split_pdf(data: bytes, label: str) -> tuple[list[tuple[int, bytes]], int]:
    """Return ([(first_page_number, chunk_pdf_bytes)], page_count); chunks hold at most PAGES_PER_CHUNK pages."""
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise ExtractionError("encrypted", f"The {label} is password-protected. Please upload an unlocked copy.")
        n = len(reader.pages)
    except ExtractionError:
        raise
    except Exception:
        raise ExtractionError("unreadable_pdf", f"The {label} could not be opened. The file may be damaged.")
    if n == 0:
        raise ExtractionError("no_pages", f"The {label} has no pages.")
    if n > MAX_PAGES:
        raise ExtractionError("too_many_pages", f"The {label} has {n} pages; the limit is {MAX_PAGES}.")
    chunks = []
    for start in range(0, n, PAGES_PER_CHUNK):
        writer = PdfWriter()
        for i in range(start, min(start + PAGES_PER_CHUNK, n)):
            writer.add_page(reader.pages[i])
        buf = io.BytesIO()
        writer.write(buf)
        chunks.append((start + 1, buf.getvalue()))
    return chunks, n


def _extract_chunk(first_page: int, chunk: bytes, label: str) -> ExtractedChunk:
    b64 = base64.standard_b64encode(chunk).decode("ascii")
    content = [
        {"type": "document", "source": {"type": "base64", "media_type": "application/pdf", "data": b64}},
        {"type": "text", "text": f"These are pages of a {label.lower()}. Transcribe every priced line item."},
    ]
    return call_structured(system=SYSTEM_PROMPT, content=content, schema=ExtractedChunk)


# --- Conversion and verification -------------------------------------------------

def _num(raw: str | None, field_name: str, notes: list[str]) -> Decimal | None:
    if raw is None or not str(raw).strip():
        return None
    try:
        return parse_number(str(raw).strip())
    except ValueError:
        notes.append(f"AI returned an unreadable {field_name} ({raw!r}); treated as not listed.")
        return None


def to_document(chunks: list[tuple[int, ExtractedChunk]], source: Source, page_count: int) -> ParsedDocument:
    prefix = "C" if source == "contractor" else "A"
    items: list[LineItem] = []
    stated_total: Decimal | None = None
    warnings: list[str] = []
    last_room: str | None = None
    non_estimate_chunks = 0

    for first_page, chunk in sorted(chunks, key=lambda c: c[0]):
        if not chunk.is_repair_estimate:
            non_estimate_chunks += 1
        if chunk.stated_line_item_total and stated_total is None:
            stated_total = _num(chunk.stated_line_item_total, "line item total", warnings)
        for ex in chunk.items:
            notes: list[str] = []
            qty = _num(ex.quantity, "quantity", notes)
            price = _num(ex.unit_price, "unit price", notes)
            tax = _num(ex.tax, "tax", notes)
            op = _num(ex.overhead_profit, "O&P", notes)
            total = _num(ex.total, "total", notes)
            if qty is None and price is None and total is None:
                continue  # not a priced line
            room = (ex.room or "").strip() or last_room
            last_room = room
            unit = normalize_unit(ex.unit) if ex.unit and ex.unit.strip() else None
            if ex.uncertain:
                notes.append(f"AI flagged this line as hard to read: {ex.uncertainty_note or 'check the original'}.")
            if tax or op:
                parts = [f"tax {usd(tax)}" if tax else "", f"O&P {usd(op)}" if op else ""]
                notes.append("Line total includes " + " and ".join(p for p in parts if p) + ".")
            if qty is not None and price is not None and total is not None:
                expected = qty * price + (tax or 0) + (op or 0)
                if abs(total - expected) > max(_ARITH_ABS_TOL, abs(expected) * _ARITH_REL_TOL):
                    notes.append(
                        f"Read total {usd(total)} does not equal quantity x unit price"
                        f"{' + tax/O&P' if (tax or op) else ''} ({usd(expected)}). Check this line on the original."
                    )
            for name in ("quantity", "unit", "unit price", "total"):
                value = {"quantity": qty, "unit": unit, "unit price": price, "total": total}[name]
                if value is None:
                    notes.append(f"{name.capitalize()} not listed on the estimate.")
            page = first_page + max(ex.page, 1) - 1
            items.append(LineItem(
                id=f"{prefix}{len(items) + 1}", source=source, page=min(page, page_count),
                line_number=(ex.line_number or "").strip() or None, code=(ex.code or "").strip() or None,
                description=ex.description.strip(), quantity=qty, unit=unit, unit_price=price, total=total,
                room=room, raw_text=ex.source_text.strip(), notes=notes,
            ))

    doc = ParsedDocument(source=source, page_count=page_count, items=items, unparsed_lines=[],
                         stated_total=stated_total, method="ai")
    doc.warnings.append(
        "Line items were read by AI (Claude). AI reading can make mistakes; compare important lines with "
        "the original PDF before relying on them."
    )
    if non_estimate_chunks == len(chunks):
        doc.warnings.append(f"The AI did not recognize this {SOURCE_LABEL[source].lower()} as a repair estimate.")
    if stated_total is not None and abs(stated_total - doc.items_total) >= Decimal("0.01"):
        doc.warnings.append(
            f"The printed line item total ({usd(stated_total)}) differs from the sum of the lines read "
            f"({usd(doc.items_total)}). Some lines may have been missed or misread; check before relying on totals."
        )
    elif stated_total is None:
        doc.warnings.append("No printed line item total was found, so the AI reading could not be cross-checked.")
    doc.warnings.extend(warnings)
    uncertain = sum(1 for i in items if any("hard to read" in n for n in i.notes))
    if uncertain:
        doc.warnings.append(f"{uncertain} line(s) were hard to read; they are marked in the report.")
    return doc


def extract_with_ai(data: bytes, source: Source, pool: ThreadPoolExecutor | None = None) -> ParsedDocument:
    label = SOURCE_LABEL[source]
    validate_pdf_bytes(data, label)
    key = hashlib.sha256(data).hexdigest() + source
    cached = _cache_get(key)
    pieces, page_count = split_pdf(data, label)
    if cached is None:
        own_pool = pool is None
        pool = pool or ThreadPoolExecutor(max_workers=MAX_PARALLEL_CALLS)
        try:
            futures = [(first, pool.submit(_extract_chunk, first, chunk, label)) for first, chunk in pieces]
            cached = [(first, f.result()) for first, f in futures]
        finally:
            if own_pool:
                pool.shutdown(wait=False)
        _cache_put(key, cached)
    doc = to_document(cached, source, page_count)
    if not doc.items:
        raise ExtractionError(
            "no_line_items",
            f"No priced line items were found in the {label}, even with AI reading. Check that this is the "
            "correct estimate file.",
        )
    return doc


__all__ = ["AIError", "ExtractedChunk", "ExtractedItem", "extract_with_ai", "split_pdf", "to_document"]
