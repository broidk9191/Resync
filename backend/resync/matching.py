"""Pair equivalent line items between the contractor and adjuster estimates.

Deterministic, explainable, one-to-one:

1. Exact duplicate entries inside one estimate are set aside (never matched or
   counted twice).
2. Every contractor/adjuster pair gets a score in [0, 1] from item code,
   description similarity and room.
3. Pairs at or above CONFIRM_THRESHOLD with compatible units are accepted
   greedily, best score first, unless a competing candidate is within
   AMBIGUITY_MARGIN (then nobody guesses: the item goes to review).
4. Remaining contractor items with candidates at or above REVIEW_THRESHOLD
   become "needs review" groups; their candidates are reserved so they are not
   also reported as missing.
5. Whatever is left is unmatched on its own side.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

from .models import Candidate, LineItem
from .normalize import (
    description_similarity,
    normalize_code,
    normalize_description,
    normalize_unit,
    rooms_relation,
    units_compatible,
)

CONFIRM_THRESHOLD = 0.80
REVIEW_THRESHOLD = 0.50
AMBIGUITY_MARGIN = 0.06
NEAR_MISS_THRESHOLD = 0.30  # mention the closest entry in reasoning for unmatched items
ROOM_MISMATCH_FACTOR = 0.6
CODE_MISMATCH_FACTOR = 0.9


@dataclass
class PairScore:
    score: float
    method: str  # "item_code" or "description"
    description_similarity: float
    units_compatible: bool
    room_relation: str


@dataclass
class ReviewGroup:
    contractor: LineItem
    candidates: list[Candidate]
    reason: str  # "ambiguous", "incompatible_units", "low_confidence"


@dataclass
class MatchResult:
    confirmed: list[tuple[LineItem, LineItem, PairScore]] = field(default_factory=list)
    review: list[ReviewGroup] = field(default_factory=list)
    unmatched_contractor: list[LineItem] = field(default_factory=list)
    unmatched_adjuster: list[LineItem] = field(default_factory=list)
    duplicates: list[tuple[LineItem, LineItem]] = field(default_factory=list)  # (duplicate, original)
    near_misses: dict[str, Candidate] = field(default_factory=dict)  # unmatched item id -> closest other-side item


def score_pair(c: LineItem, a: LineItem) -> PairScore:
    desc = description_similarity(c.description, a.description)
    cc, ac = normalize_code(c.code), normalize_code(a.code)
    if cc and ac and cc == ac:
        # Same code is strong evidence, but the descriptions must still broadly agree
        # (desc >= ~0.33 to reach CONFIRM_THRESHOLD) in case a code was reused or mistyped.
        score, method = 0.70 + 0.30 * desc, "item_code"
    elif cc and ac:
        score, method = desc * CODE_MISMATCH_FACTOR, "description"
    else:
        score, method = desc, "description"
    room = rooms_relation(c.room, a.room)
    if room == "different":
        score *= ROOM_MISMATCH_FACTOR
    compatible = units_compatible(c.unit, a.unit)
    return PairScore(round(score, 4), method, desc, compatible, room)


def duplicate_key(item: LineItem) -> tuple:
    return (
        normalize_code(item.code),
        normalize_description(item.description),
        normalize_unit(item.unit),
        item.quantity,
        item.unit_price,
        item.total,
        (item.room or "").strip().lower(),
    )


def split_duplicates(items: list[LineItem]) -> tuple[list[LineItem], list[tuple[LineItem, LineItem]]]:
    """Return (unique items, [(duplicate, first occurrence)])."""
    seen: dict[tuple, LineItem] = {}
    unique, dups = [], []
    for item in items:
        key = duplicate_key(item)
        if key in seen:
            dups.append((item, seen[key]))
        else:
            seen[key] = item
            unique.append(item)
    return unique, dups


def match_items(contractor_items: list[LineItem], adjuster_items: list[LineItem]) -> MatchResult:
    result = MatchResult()
    c_items, c_dups = split_duplicates(contractor_items)
    a_items, a_dups = split_duplicates(adjuster_items)
    result.duplicates = c_dups + a_dups

    scores: dict[tuple[str, str], PairScore] = {
        (c.id, a.id): score_pair(c, a) for c in c_items for a in a_items
    }
    c_free = {c.id: c for c in c_items}
    a_free = {a.id: a for a in a_items}

    def competing(item_id: str, side: str, best: float) -> bool:
        """Another still-free, plausible candidate is nearly as good (so picking one would be a guess)."""
        if side == "c":  # competitors for a contractor item are adjuster items
            others = (scores[(item_id, aid)] for aid in a_free)
        else:
            others = (scores[(cid, item_id)] for cid in c_free)
        close = [
            s for s in others
            if s.units_compatible and s.score >= REVIEW_THRESHOLD and best - s.score < AMBIGUITY_MARGIN
        ]
        return len(close) > 1  # the pair itself is always in the list

    # Step 3: confident one-to-one matches.
    ordered = sorted(
        scores.items(),
        key=lambda kv: (-kv[1].score, kv[0][0], kv[0][1]),
    )
    for (cid, aid), s in ordered:
        if s.score < CONFIRM_THRESHOLD:
            break
        if not s.units_compatible or cid not in c_free or aid not in a_free:
            continue
        if competing(cid, "c", s.score) or competing(aid, "a", s.score):
            continue
        result.confirmed.append((c_free.pop(cid), a_free.pop(aid), s))

    # Step 4: review groups, strongest first.
    def best_score(c: LineItem) -> float:
        return max((scores[(c.id, aid)].score for aid in a_free), default=0.0)

    for c in sorted(c_free.values(), key=lambda c: (-best_score(c), c.id)):
        cands = sorted(
            (
                Candidate(a_free[aid], scores[(c.id, aid)].score, scores[(c.id, aid)].units_compatible)
                for aid in a_free
                if scores[(c.id, aid)].score >= REVIEW_THRESHOLD
            ),
            key=lambda cand: (-cand.score, cand.item.id),
        )[:3]
        if not cands:
            continue
        top = cands[0]
        close = [x for x in cands if top.score - x.score < AMBIGUITY_MARGIN]
        if len(close) > 1:
            reason = "ambiguous"
            cands = close
        elif not top.units_compatible:
            reason = "incompatible_units"
            cands = [top]
        else:
            reason = "low_confidence"
            cands = [top]
        for cand in cands:
            a_free.pop(cand.item.id)
        c_free.pop(c.id)
        result.review.append(ReviewGroup(contractor=c, candidates=cands, reason=reason))

    # Step 5: leftovers, with the closest other-side entry noted for transparency.
    result.unmatched_contractor = sorted(c_free.values(), key=lambda i: int(i.id[1:]))
    result.unmatched_adjuster = sorted(a_free.values(), key=lambda i: int(i.id[1:]))
    for c in result.unmatched_contractor:
        best = max(a_items, key=lambda a: scores[(c.id, a.id)].score, default=None)
        if best and scores[(c.id, best.id)].score >= NEAR_MISS_THRESHOLD:
            s = scores[(c.id, best.id)]
            result.near_misses[c.id] = Candidate(best, s.score, s.units_compatible)
    for a in result.unmatched_adjuster:
        best = max(c_items, key=lambda c: scores[(c.id, a.id)].score, default=None)
        if best and scores[(best.id, a.id)].score >= NEAR_MISS_THRESHOLD:
            s = scores[(best.id, a.id)]
            result.near_misses[a.id] = Candidate(best, s.score, s.units_compatible)
    return result


def converted_quantity(item: LineItem, to_unit: str) -> Decimal | None:
    """Quantity of item expressed in to_unit (exact conversions only)."""
    from .normalize import conversion_factor

    if item.quantity is None or item.unit is None:
        return None
    return item.quantity * conversion_factor(item.unit, to_unit)
