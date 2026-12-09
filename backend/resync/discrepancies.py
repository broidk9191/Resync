"""Classify matched/unmatched items into report rows with signed dollar gaps.

Gap convention: gap = contractor amount - adjuster amount.
  * positive  -> contractor estimate is higher (candidate for a supplement)
  * negative  -> adjuster estimate is higher (shown separately)
  * None      -> not a confirmed difference (needs review / duplicate)

Reasoning text is built only from the two estimates' own entries. Resync does
not add building codes, pricing evidence or insurer policy claims.
"""

from __future__ import annotations

from decimal import Decimal

from .matching import MatchResult, PairScore, ReviewGroup
from .models import ComparisonRow, LineItem, ParsedDocument
from .money import ZERO, fmt, q2, usd
from .normalize import conversion_factor

QTY_TOL = Decimal("0.005")
PRICE_TOL = Decimal("0.005")
GAP_TOL = Decimal("0.005")

VERIFY_NOTE = (
    "The estimates themselves do not show why the amounts differ. Contractor verification "
    "(e.g. measurements, photos, invoices) is needed before requesting this amount."
)


def _pct(x: float) -> str:
    return f"{round(x * 100)}%"


def _entry(item: LineItem) -> str:
    qty = f"{item.quantity:,.2f}" if item.quantity is not None else "qty not listed"
    unit = f" {item.unit}" if item.unit else ""
    price = usd(item.unit_price) if item.unit_price is not None else "unit price not listed"
    total = usd(item.effective_total) if item.effective_total is not None else "total not listed"
    derived = " (computed)" if item.total_is_derived else ""
    room = f", {item.room}" if item.room else ""
    return f"\"{item.description}\" ({qty}{unit} x {price} = {total}{derived}{room})"


def _signed(value: Decimal, unit: str = "") -> str:
    v = q2(value)
    sign = "+" if v > 0 else ("-" if v < 0 else "")
    return f"{sign}{abs(v):,.2f}{(' ' + unit) if unit else ''}"


def _match_basis(s: PairScore, c: LineItem) -> str:
    if s.method == "item_code":
        basis = f"Matched by item code {c.code} (descriptions {_pct(s.description_similarity)} similar)"
    else:
        basis = f"Matched by description (similarity {_pct(s.description_similarity)})"
    if s.room_relation == "same":
        basis += f", same room ({c.room})"
    return basis + "."


def _confirmed_row(row_id: str, c: LineItem, a: LineItem, s: PairScore) -> ComparisonRow:
    reasons = [_match_basis(s, c)]
    types: list[str] = []
    ct, at = c.effective_total, a.effective_total
    if ct is None or at is None:
        missing = "contractor" if ct is None else "adjuster"
        reasons.append(
            f"The {missing} entry has no total and not enough quantity/price data to compute one, "
            "so the dollar difference cannot be calculated."
        )
        return ComparisonRow(
            id=row_id, category="needs_review", discrepancy_types=["insufficient_data"],
            contractor=c, adjuster=a, gap=None, match_status="confirmed",
            match_method=s.method, match_score=s.score, reasoning=reasons,
        )

    gap = ct - at
    unit = c.unit or a.unit or ""
    factor = None
    if c.unit and a.unit:
        factor = conversion_factor(a.unit, c.unit)  # 1 adjuster unit = factor contractor units
        if factor != 1:
            reasons.append(f"Adjuster quantities converted from {a.unit} to {c.unit} for comparison.")

    qa = a.quantity * factor if (a.quantity is not None and factor is not None) else None
    pa = a.unit_price / factor if (a.unit_price is not None and factor is not None) else None

    qty_diff = c.quantity - qa if (c.quantity is not None and qa is not None) else None
    price_diff = c.unit_price - pa if (c.unit_price is not None and pa is not None) else None

    if qty_diff is not None and abs(qty_diff) > QTY_TOL:
        types.append("quantity_difference")
        reasons.append(
            f"Quantity differs: contractor {c.quantity:,.2f} {unit} vs adjuster {qa:,.2f} {unit} "
            f"({_signed(qty_diff, unit)})."
        )
    elif qty_diff is None:
        reasons.append("Quantities could not be compared because one estimate does not list a quantity or unit.")

    if price_diff is not None and abs(price_diff) > PRICE_TOL:
        types.append("unit_price_difference")
        reasons.append(
            f"Unit price differs: contractor {usd(c.unit_price)}/{unit} vs adjuster {usd(pa)}/{unit} "
            f"({usd(price_diff, signed=True)} per {unit})."
        )
    elif price_diff is None:
        who = "contractor" if c.unit_price is None else "adjuster"
        reasons.append(f"The {who} estimate does not list a unit price for this line, so the comparison uses line totals.")

    if (
        "quantity_difference" in types and "unit_price_difference" in types
        and c.total is not None and a.total is not None
    ):
        qty_effect = q2(qty_diff * pa)
        price_effect = q2(price_diff * c.quantity)
        if abs((qty_effect + price_effect) - gap) <= Decimal("0.05"):
            reasons.append(
                f"Of the {usd(gap, signed=True)} gap, about {usd(qty_effect, signed=True)} comes from quantity "
                f"and {usd(price_effect, signed=True)} from unit price."
            )

    if abs(gap) > GAP_TOL and not types:
        types.append("total_difference")
        reasons.append(
            "Quantity and unit price agree but the line totals differ; check the arithmetic on both estimates."
        )

    for item in (c, a):
        for note in item.notes:
            if note.endswith("not listed on the estimate.") and not note.startswith("Total"):
                continue  # already explained by the quantity/unit price comparison above
            reasons.append(f"{'Contractor' if item.source == 'contractor' else 'Adjuster'} entry: {note}")

    if abs(gap) <= GAP_TOL:
        category = "no_difference"
        gap = ZERO
        if types:
            reasons.append("The differences offset each other; line totals are equal.")
        else:
            types.append("none")
            reasons.append(f"Both estimates list {usd(ct)} for this item.")
    elif gap > 0:
        category = "contractor_higher"
        reasons.append(f"Contractor total {usd(ct)} vs adjuster total {usd(at)}: gap {usd(gap, signed=True)}.")
        reasons.append(VERIFY_NOTE)
    else:
        category = "adjuster_higher"
        reasons.append(
            f"Adjuster total {usd(at)} is higher than contractor total {usd(ct)}: gap {usd(gap, signed=True)}."
        )

    return ComparisonRow(
        id=row_id, category=category, discrepancy_types=types, contractor=c, adjuster=a,
        gap=gap, match_status="confirmed", match_method=s.method, match_score=s.score, reasoning=reasons,
    )


def _review_row(row_id: str, g: ReviewGroup) -> ComparisonRow:
    c = g.contractor
    reasons: list[str] = []
    cand_desc = "; ".join(
        f"{cand.item.label}: {_entry(cand.item)} (similarity {_pct(cand.score)})" for cand in g.candidates
    )
    if g.reason == "ambiguous":
        types = ["ambiguous_match"]
        reasons.append(
            f"{len(g.candidates)} adjuster entries are similarly close to this contractor entry, so Resync "
            f"does not guess which one (if any) is equivalent. Candidates: {cand_desc}."
        )
    elif g.reason == "incompatible_units":
        types = ["incompatible_units"]
        cand = g.candidates[0]
        reasons.append(
            f"Possible match: {cand_desc}. The units cannot be compared "
            f"(contractor {c.unit or 'not listed'} vs adjuster {cand.item.unit or 'not listed'}), "
            "so quantities and unit prices are not compared."
        )
    else:
        types = ["uncertain_match"]
        reasons.append(f"Possible match below the confirmation threshold: {cand_desc}.")

    ct = c.effective_total
    cand_totals = [cand.item.effective_total for cand in g.candidates]
    indicative = None
    if ct is not None and all(t is not None for t in cand_totals):
        cand_sum = sum(cand_totals, ZERO)
        indicative = ct - cand_sum
        label = "combined candidate total" if len(cand_totals) > 1 else "candidate total"
        reasons.append(
            f"Contractor total {usd(ct)} vs adjuster {label} {usd(cand_sum)}: "
            f"difference {usd(indicative, signed=True)} (unconfirmed, not included in gap totals)."
        )
    reasons.append("Review the original entries and confirm or reject the match before using this item in a supplement.")
    row = ComparisonRow(
        id=row_id, category="needs_review", discrepancy_types=types, contractor=c, adjuster=None, gap=None,
        match_status="uncertain", match_method=None, match_score=g.candidates[0].score,
        reasoning=reasons, candidates=list(g.candidates), indicative_difference=indicative,
    )
    return row


def build_rows(match: MatchResult) -> list[ComparisonRow]:
    rows: list[ComparisonRow] = []
    counter = iter(range(1, 100_000))

    def next_id() -> str:
        return f"R{next(counter)}"

    for c, a, s in match.confirmed:
        rows.append(_confirmed_row(next_id(), c, a, s))

    for g in match.review:
        rows.append(_review_row(next_id(), g))

    for c in match.unmatched_contractor:
        reasons = [f"No matching entry was found in the Adjuster Estimate for {_entry(c)}."]
        near = match.near_misses.get(c.id)
        if near:
            reasons.append(
                f"The closest adjuster entry, {near.item.label} \"{near.item.description}\" "
                f"(similarity {_pct(near.score)}), was not similar enough to treat as the same item."
            )
        for note in c.notes:
            reasons.append(f"Contractor entry: {note}")
        total = c.effective_total
        if total is None:
            reasons.append("The contractor entry has no amount, so no dollar gap can be calculated.")
            rows.append(ComparisonRow(
                id=next_id(), category="needs_review", discrepancy_types=["missing_from_adjuster", "insufficient_data"],
                contractor=c, adjuster=None, gap=None, match_status="unmatched", match_method=None,
                match_score=None, reasoning=reasons,
            ))
            continue
        reasons.append(f"Gap {usd(total, signed=True)} (full contractor amount).")
        reasons.append(VERIFY_NOTE)
        rows.append(ComparisonRow(
            id=next_id(), category="contractor_higher" if total > 0 else "adjuster_higher",
            discrepancy_types=["missing_from_adjuster"], contractor=c, adjuster=None, gap=total,
            match_status="unmatched", match_method=None, match_score=None, reasoning=reasons,
        ))

    for a in match.unmatched_adjuster:
        reasons = [f"This entry appears only in the Adjuster Estimate: {_entry(a)}."]
        near = match.near_misses.get(a.id)
        if near:
            reasons.append(
                f"The closest contractor entry, {near.item.label} \"{near.item.description}\" "
                f"(similarity {_pct(near.score)}), was not similar enough to treat as the same item."
            )
        for note in a.notes:
            reasons.append(f"Adjuster entry: {note}")
        total = a.effective_total
        if total is None:
            reasons.append("The adjuster entry has no amount, so no dollar gap can be calculated.")
            rows.append(ComparisonRow(
                id=next_id(), category="needs_review", discrepancy_types=["missing_from_contractor", "insufficient_data"],
                contractor=None, adjuster=a, gap=None, match_status="unmatched", match_method=None,
                match_score=None, reasoning=reasons,
            ))
            continue
        reasons.append(
            f"Gap {usd(-total, signed=True)}. The contractor may want to check whether this work belongs in their estimate."
        )
        rows.append(ComparisonRow(
            id=next_id(), category="adjuster_higher" if total > 0 else "contractor_higher",
            discrepancy_types=["missing_from_contractor"], contractor=None, adjuster=a, gap=-total,
            match_status="unmatched", match_method=None, match_score=None, reasoning=reasons,
        ))

    for dup, original in match.duplicates:
        side = "contractor" if dup.source == "contractor" else "adjuster"
        rows.append(ComparisonRow(
            id=next_id(), category="possible_duplicate", discrepancy_types=["possible_duplicate"],
            contractor=dup if side == "contractor" else None, adjuster=dup if side == "adjuster" else None,
            gap=None, match_status="unmatched", match_method=None, match_score=None,
            reasoning=[
                f"Identical to {original.label} in the same estimate (same code, description, room, quantity, "
                "unit price and total).",
                "It is excluded from gap totals so the same work is not counted twice. If the work really "
                "occurs twice, review it manually.",
            ],
        ))

    return sort_rows(rows)


_CATEGORY_ORDER = {
    "contractor_higher": 0, "adjuster_higher": 1, "needs_review": 2, "possible_duplicate": 3, "no_difference": 4,
}


def _item_order(row: ComparisonRow) -> tuple:
    item = row.contractor or row.adjuster
    return (item.source != "contractor", int(item.id[1:])) if item else (True, 0)


def sort_rows(rows: list[ComparisonRow]) -> list[ComparisonRow]:
    """Positive gaps largest first, negative gaps most negative first, others by document order."""

    def key(r: ComparisonRow):
        cat = _CATEGORY_ORDER[r.category]
        if r.category == "contractor_higher":
            return (cat, -r.gap, _item_order(r))
        if r.category == "adjuster_higher":
            return (cat, r.gap, _item_order(r))
        return (cat, Decimal(0), _item_order(r))

    ordered = sorted(rows, key=key)
    rank = 0
    for r in ordered:
        if r.category == "contractor_higher":
            rank += 1
            r.rank = rank
    return ordered


def summarize(rows: list[ComparisonRow], contractor: ParsedDocument, adjuster: ParsedDocument) -> dict:
    def total(cat: str) -> Decimal:
        return sum((r.gap for r in rows if r.category == cat and r.gap is not None), ZERO)

    def count(cat: str) -> int:
        return sum(1 for r in rows if r.category == cat)

    review_rows = [r for r in rows if r.category == "needs_review"]
    review_contractor = sum(
        (r.contractor.effective_total for r in review_rows if r.contractor and r.contractor.effective_total is not None),
        ZERO,
    )
    review_adjuster = sum(
        (
            item.effective_total
            for r in review_rows
            for item in ([c.item for c in r.candidates] + ([r.adjuster] if r.adjuster else []))
            if item.effective_total is not None
        ),
        ZERO,
    )
    dup_rows = [r for r in rows if r.category == "possible_duplicate"]
    dup_contractor = sum(
        (r.contractor.effective_total for r in dup_rows if r.contractor and r.contractor.effective_total is not None), ZERO
    )
    dup_adjuster = sum(
        (r.adjuster.effective_total for r in dup_rows if r.adjuster and r.adjuster.effective_total is not None), ZERO
    )
    c_total, a_total = contractor.items_total, adjuster.items_total
    positive, negative = total("contractor_higher"), total("adjuster_higher")
    return {
        "contractor_total": fmt(c_total),
        "adjuster_total": fmt(a_total),
        "net_difference": fmt(c_total - a_total),
        "contractor_higher_total": fmt(positive),
        "adjuster_higher_total": fmt(negative),
        "confirmed_net_gap": fmt(positive + negative),
        "needs_review_contractor_amount": fmt(review_contractor),
        "needs_review_adjuster_amount": fmt(review_adjuster),
        "duplicate_contractor_amount": fmt(dup_contractor),
        "duplicate_adjuster_amount": fmt(dup_adjuster),
        "counts": {
            "contractor_higher": count("contractor_higher"),
            "adjuster_higher": count("adjuster_higher"),
            "needs_review": count("needs_review"),
            "possible_duplicate": count("possible_duplicate"),
            "no_difference": count("no_difference"),
        },
    }
