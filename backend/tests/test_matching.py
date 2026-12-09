from decimal import Decimal

from resync.discrepancies import build_rows
from resync.matching import match_items

from .conftest import item


def ids(pairs):
    return sorted((c.id, a.id) for c, a, _ in pairs)


def test_item_code_match_despite_different_wording():
    c = [item("contractor", "Remove & replace baseboard", 42, "LF", 4.75, code="BSB-RR", id="C1")]
    a = [item("adjuster", "Baseboard - R&R, paint grade", 42, "LF", 4.75, code="BSB-RR", id="A1")]
    m = match_items(c, a)
    assert ids(m.confirmed) == [("C1", "A1")]
    assert m.confirmed[0][2].method == "item_code"


def test_description_match_without_codes():
    c = [item("contractor", "Seal & paint walls - two coats", 480, "SF", 1.15, id="C1")]
    a = [item("adjuster", "Paint walls - seal & 2 coats", 480, "SF", 1.15, id="A1")]
    m = match_items(c, a)
    assert ids(m.confirmed) == [("C1", "A1")]
    assert m.confirmed[0][2].method == "description"


def test_unrelated_items_are_not_matched():
    c = [item("contractor", "Air mover (per 24 hr)", 18, "EA", 32, id="C1")]
    a = [item("adjuster", "Carpet pad", 420, "SF", 0.68, id="A1")]
    m = match_items(c, a)
    assert m.confirmed == [] and m.review == []
    assert [i.id for i in m.unmatched_contractor] == ["C1"]
    assert [i.id for i in m.unmatched_adjuster] == ["A1"]


def test_ambiguous_candidates_go_to_review_instead_of_guessing():
    c = [item("contractor", "Paint trim - two coats", 64, "LF", 1.40, id="C1")]
    a = [
        item("adjuster", "Paint baseboard - two coats", 42, "LF", 1.40, id="A1"),
        item("adjuster", "Paint door/window trim - two coats", 22, "LF", 1.40, id="A2"),
    ]
    m = match_items(c, a)
    assert m.confirmed == []
    assert len(m.review) == 1 and m.review[0].reason == "ambiguous"
    assert sorted(x.item.id for x in m.review[0].candidates) == ["A1", "A2"]
    # Reserved candidates are not also reported as missing from the contractor estimate.
    assert m.unmatched_adjuster == []


def test_incompatible_units_are_never_compared():
    c = [item("contractor", "Laminate countertop", 12, "LF", 42, code="CTR-LAM", id="C1")]
    a = [item("adjuster", "Countertop - laminate", 25, "SF", 18, code="CTR-LAM", id="A1")]
    m = match_items(c, a)
    assert m.confirmed == []
    assert m.review[0].reason == "incompatible_units"
    row = build_rows(m)[0]
    assert row.category == "needs_review" and row.gap is None
    assert row.indicative_difference == Decimal("54")


def test_same_code_but_unrelated_description_needs_review():
    c = [item("contractor", "Water extraction from carpet", 100, "SF", 1, code="WTR-EXT", id="C1")]
    a = [item("adjuster", "Haul debris pickup truck", 100, "SF", 1, code="WTR-EXT", id="A1")]
    m = match_items(c, a)
    assert m.confirmed == []
    assert m.review and m.review[0].reason == "low_confidence"


def test_room_mismatch_prevents_cross_room_matching():
    c = [
        item("contractor", "Paint walls - two coats", 100, "SF", 1, room="Kitchen", id="C1"),
        item("contractor", "Paint walls - two coats", 200, "SF", 1, room="Bedroom", id="C2"),
    ]
    a = [
        item("adjuster", "Paint walls - two coats", 200, "SF", 1, room="Bedroom", id="A1"),
        item("adjuster", "Paint walls - two coats", 90, "SF", 1, room="Kitchen", id="A2"),
    ]
    m = match_items(c, a)
    assert ids(m.confirmed) == [("C1", "A2"), ("C2", "A1")]


def test_one_to_one_assignment_never_reuses_an_item():
    c = [item("contractor", "Drywall 1/2\"", 100, "SF", 2, code="DRY-12", id=f"C{i}") for i in (1, 2)]
    c[1].quantity = Decimal(50)  # not an exact duplicate
    c[1].total = Decimal(100)
    a = [item("adjuster", "Drywall 1/2\"", 100, "SF", 2, code="DRY-12", id="A1")]
    m = match_items(c, a)
    used_a = [a_.id for _, a_, _ in m.confirmed] + [x.item.id for g in m.review for x in g.candidates]
    assert len(used_a) == len(set(used_a)) <= 1


def test_exact_duplicates_are_set_aside_and_not_counted_twice():
    c = [
        item("contractor", "Detach & reset base cabinets", 14, "LF", 28.5, code="CAB-DR", room="Kitchen", id="C1"),
        item("contractor", "Detach & reset base cabinets", 14, "LF", 28.5, code="CAB-DR", room="Kitchen", id="C2"),
    ]
    a = [item("adjuster", "Detach & reset base cabinets", 14, "LF", 28.5, code="CAB-DR", room="Kitchen", id="A1")]
    m = match_items(c, a)
    assert ids(m.confirmed) == [("C1", "A1")]
    assert [(d.id, o.id) for d, o in m.duplicates] == [("C2", "C1")]
    rows = build_rows(m)
    dup = [r for r in rows if r.category == "possible_duplicate"]
    assert len(dup) == 1 and dup[0].gap is None
    assert sum(r.gap for r in rows if r.gap is not None) == 0
