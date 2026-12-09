"""Pipeline orchestration: PDF bytes -> comparison result."""

from __future__ import annotations

import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timezone
from decimal import Decimal
from typing import Literal

from .discrepancies import build_rows, summarize
from .extraction import ExtractionError, extract_pages
from .matching import match_items
from .models import SOURCE_LABEL, ComparisonRow, ParsedDocument
from .parsing import parse_document

ReadingMode = Literal["auto", "standard", "ai"]
READING_MODES = ("auto", "standard", "ai")


@dataclass
class ComparisonResult:
    id: str
    created_at: datetime
    contractor: ParsedDocument
    adjuster: ParsedDocument
    rows: list[ComparisonRow]
    summary: dict = field(default_factory=dict)
    ai_review: dict | None = None

    def row(self, row_id: str) -> ComparisonRow | None:
        return next((r for r in self.rows if r.id == row_id), None)

    def to_dict(self) -> dict:
        return {
            "comparison_id": self.id,
            "created_at": self.created_at.isoformat(),
            "documents": {"contractor": self.contractor.to_dict(), "adjuster": self.adjuster.to_dict()},
            "summary": self.summary,
            "rows": [r.to_dict() for r in self.rows],
            "ai_review": self.ai_review,
        }


def parse_pdf(data: bytes, source: str) -> ParsedDocument:
    label = SOURCE_LABEL[source]
    pages = extract_pages(data, label)
    doc = parse_document(pages, source)  # type: ignore[arg-type]
    if not doc.items:
        raise ExtractionError(
            "no_line_items",
            f"No line items were recognized in the {label}. Resync currently supports text-based estimates "
            "with one line item per row (description, quantity, unit, unit price, total). See the README for "
            "the supported layout.",
        )
    return doc


def standard_reconciles(doc: ParsedDocument) -> bool:
    """True when the rule-based reading adds up to the total printed on the estimate."""
    return doc.stated_total is not None and abs(doc.stated_total - doc.items_total) < Decimal("0.01")


def read_document(data: bytes, source: str, mode: ReadingMode = "auto") -> ParsedDocument:
    """Read one estimate.

    standard: rule-based parser only (free, exact, text PDFs in the supported layout).
    ai:       Claude reads the PDF (scans and other layouts); amounts re-checked in code.
    auto:     standard first; switch to AI when standard finds nothing or its lines do not
              add up to the printed total, and AI is configured.
    """
    from .ai.client import AIError, ai_available
    from .ai.extract import extract_with_ai

    if mode == "standard":
        return parse_pdf(data, source)
    if mode == "ai":
        return extract_with_ai(data, source)  # type: ignore[arg-type]

    standard: ParsedDocument | None = None
    standard_error: ExtractionError | None = None
    try:
        standard = parse_pdf(data, source)
    except ExtractionError as exc:
        if exc.code not in {"no_text", "no_line_items"}:
            raise  # damaged, encrypted, too large ... AI would not help
        standard_error = exc
    if standard is not None and standard_reconciles(standard):
        return standard
    if not ai_available():
        if standard is not None:
            return standard
        assert standard_error is not None
        raise ExtractionError(
            standard_error.code,
            standard_error.message + " AI reading (for scanned or other estimate layouts) is not configured on "
            "this server.",
        )
    try:
        return extract_with_ai(data, source)  # type: ignore[arg-type]
    except AIError as exc:
        if standard is None:
            raise
        standard.warnings.append(f"AI reading was tried because the totals did not reconcile, but failed: "
                                 f"{exc.message} Showing the standard reading.")
        return standard


def compare_documents(contractor_pdf: bytes, adjuster_pdf: bytes, mode: ReadingMode = "auto") -> ComparisonResult:
    if mode not in READING_MODES:
        raise ExtractionError("invalid_mode", f"Unknown reading mode {mode!r}.")
    # Both estimates are read at the same time (AI reading takes a while per document).
    with ThreadPoolExecutor(max_workers=2) as pool:
        c = pool.submit(read_document, contractor_pdf, "contractor", mode)
        a = pool.submit(read_document, adjuster_pdf, "adjuster", mode)
        contractor, adjuster = c.result(), a.result()
    return compare_parsed(contractor, adjuster)


def compare_parsed(contractor: ParsedDocument, adjuster: ParsedDocument) -> ComparisonResult:
    match = match_items(contractor.items, adjuster.items)
    rows = build_rows(match)
    return ComparisonResult(
        id=uuid.uuid4().hex,
        created_at=datetime.now(timezone.utc),
        contractor=contractor,
        adjuster=adjuster,
        rows=rows,
        summary=summarize(rows, contractor, adjuster),
    )
