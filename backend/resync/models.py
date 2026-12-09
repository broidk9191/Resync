"""Data structures shared by the pipeline. Plain dataclasses; JSON via to_dict()."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Literal

from .money import fmt, fmt_qty

Source = Literal["contractor", "adjuster"]

SOURCE_LABEL = {"contractor": "Contractor Estimate", "adjuster": "Adjuster Estimate"}


@dataclass
class LineItem:
    id: str  # stable id, e.g. "C7" / "A12"
    source: Source
    page: int  # 1-based page in the uploaded PDF
    line_number: str | None  # the "#" printed on the estimate, if any
    code: str | None
    description: str
    quantity: Decimal | None  # None = not listed (distinct from 0)
    unit: str | None  # canonical unit, e.g. "SF"
    unit_price: Decimal | None
    total: Decimal | None  # as printed; None if not listed
    room: str | None
    raw_text: str  # original extracted line, unmodified
    notes: list[str] = field(default_factory=list)

    @property
    def effective_total(self) -> Decimal | None:
        """Printed total, or quantity x unit price when the total is not listed."""
        if self.total is not None:
            return self.total
        if self.quantity is not None and self.unit_price is not None:
            return self.quantity * self.unit_price
        return None

    @property
    def total_is_derived(self) -> bool:
        return self.total is None and self.effective_total is not None

    @property
    def label(self) -> str:
        num = f"line {self.line_number}" if self.line_number else f"item {self.id}"
        return f"{SOURCE_LABEL[self.source]} {num} (page {self.page})"

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "source": self.source,
            "page": self.page,
            "line_number": self.line_number,
            "code": self.code,
            "description": self.description,
            "quantity": fmt_qty(self.quantity),
            "unit": self.unit,
            "unit_price": fmt(self.unit_price),
            "total": fmt(self.total),
            "effective_total": fmt(self.effective_total),
            "total_is_derived": self.total_is_derived,
            "room": self.room,
            "raw_text": self.raw_text,
            "notes": list(self.notes),
        }


@dataclass
class UnparsedLine:
    page: int
    text: str

    def to_dict(self) -> dict:
        return {"page": self.page, "text": self.text}


@dataclass
class ParsedDocument:
    source: Source
    page_count: int
    items: list[LineItem]
    unparsed_lines: list[UnparsedLine]
    stated_total: Decimal | None  # "Line Item Total" printed on the estimate, if found
    warnings: list[str] = field(default_factory=list)
    method: str = "standard"  # "standard" (rule-based parser) or "ai" (read by Claude)

    @property
    def items_total(self) -> Decimal:
        return sum((i.effective_total for i in self.items if i.effective_total is not None), Decimal(0))

    def to_dict(self) -> dict:
        stated = self.stated_total
        return {
            "source": self.source,
            "label": SOURCE_LABEL[self.source],
            "method": self.method,
            "page_count": self.page_count,
            "item_count": len(self.items),
            "items_total": fmt(self.items_total),
            "stated_total": fmt(stated),
            "stated_total_matches": None if stated is None else abs(stated - self.items_total) < Decimal("0.01"),
            "unparsed_lines": [u.to_dict() for u in self.unparsed_lines],
            "warnings": list(self.warnings),
        }


RowCategory = Literal[
    "contractor_higher",  # positive gap: contractor amount exceeds adjuster amount
    "adjuster_higher",  # negative gap
    "needs_review",  # uncertain / ambiguous / incompatible units / insufficient data
    "possible_duplicate",  # repeated identical entry within one estimate
    "no_difference",  # confirmed match, amounts agree
]


@dataclass
class Candidate:
    item: LineItem
    score: float
    units_compatible: bool

    def to_dict(self) -> dict:
        return {"item": self.item.to_dict(), "score": round(self.score, 3), "units_compatible": self.units_compatible}


@dataclass
class ComparisonRow:
    id: str
    category: RowCategory
    discrepancy_types: list[str]
    contractor: LineItem | None
    adjuster: LineItem | None
    gap: Decimal | None  # contractor amount - adjuster amount; None when not confirmed
    match_status: Literal["confirmed", "uncertain", "unmatched"]
    match_method: str | None  # "item_code", "description", or None
    match_score: float | None
    reasoning: list[str]
    candidates: list[Candidate] = field(default_factory=list)  # for needs_review rows
    rank: int | None = None  # 1 = largest positive gap
    # needs_review only: contractor total minus candidate total(s); informational, never summed as a gap
    indicative_difference: Decimal | None = None

    @property
    def room(self) -> str | None:
        return (self.contractor and self.contractor.room) or (self.adjuster and self.adjuster.room) or None

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "category": self.category,
            "discrepancy_types": list(self.discrepancy_types),
            "contractor": self.contractor.to_dict() if self.contractor else None,
            "adjuster": self.adjuster.to_dict() if self.adjuster else None,
            "gap": fmt(self.gap),
            "match_status": self.match_status,
            "match_method": self.match_method,
            "match_score": None if self.match_score is None else round(self.match_score, 3),
            "reasoning": list(self.reasoning),
            "candidates": [c.to_dict() for c in self.candidates],
            "rank": self.rank,
            "indicative_difference": fmt(self.indicative_difference),
            "room": self.room,
        }
