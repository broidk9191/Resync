from decimal import Decimal

from resync.compare import compare_parsed
from resync.discrepancies import build_rows
from resync.matching import match_items
from resync.models import ParsedDocument

from .conftest import item


def rows_for(c, a):
    return build_rows(match_items(c, a))


def test_signed_gap_is_contractor_minus_adjuster():
    c = [item("contractor", "Air mover", 18, "EA", 32, code="WTR-AIR", id="C1"),
         item("contractor", "Baseboard", 42, "LF", 4.75, code="BSB-RR", id="C2")]
    a = [item("adjuster", "Air mover", 18, "EA", 28, code="WTR-AIR", id="A1"),
         item("adjuster", "Baseboard", 42, "LF", 4.95, code="BSB-RR", id="A2")]
    rows = {r.contractor.id: r for r in rows_for(c, a)}
    assert rows["C1"].gap == Decimal("72.00") and rows["C1"].category == "contractor_higher"
    assert rows["C2"].gap == Decimal("-8.4000") and rows["C2"].category == "adjuster_higher"
    assert rows["C1"].discrepancy_types == ["unit_price_difference"]


def test_missing_items_on_each_side():
    c = [item("contractor", "Apply antimicrobial agent", 420, "SF", 0.30, id="C1")]
    a = [item("adjuster", "Mask and prep for paint", 80, "LF", 1.10, id="A1")]
    rows = rows_for(c, a)
    by_type = {r.discrepancy_types[0]: r for r in rows}
    assert by_type["missing_from_adjuster"].gap == Decimal("126.00")
    assert by_type["missing_from_contractor"].gap == Decimal("-88.00")


def test_ranking_positive_desc_then_negative_most_negative_first():
    c = [
        item("contractor", "Alpha widget install", 1, "EA", 10, id="C1"),
        item("contractor", "Bravo gadget repair", 1, "EA", 500, id="C2"),
        item("contractor", "Charlie sprocket clean", 1, "EA", 120, id="C3"),
    ]
    a = [
        item("adjuster", "Xray membrane", 1, "EA", 5, id="A1"),
        item("adjuster", "Yankee flashing", 1, "EA", 60, id="A2"),
    ]
    rows = rows_for(c, a)
    assert [r.gap for r in rows] == [Decimal(500), Decimal(120), Decimal(10), Decimal(-60), Decimal(-5)]
    assert [r.rank for r in rows] == [1, 2, 3, None, None]


def test_quantity_and_price_difference_with_decomposition():
    c = [item("contractor", "Drywall", 160, "SF", 2.40, code="DRY-12", id="C1")]
    a = [item("adjuster", "Drywall", 120, "SF", 2.25, code="DRY-12", id="A1")]
    (row,) = rows_for(c, a)
    assert row.gap == Decimal("114.00")
    assert row.discrepancy_types == ["quantity_difference", "unit_price_difference"]
    assert any("+$90.00 comes from quantity and +$24.00 from unit price" in r for r in row.reasoning)


def test_unit_conversion_between_sy_and_sf():
    c = [item("contractor", "Vinyl floor covering", 18, "SY", 45, code="FLR-VNL", id="C1")]
    a = [item("adjuster", "Vinyl floor covering", 162, "SF", 5, code="FLR-VNL", id="A1")]
    (row,) = rows_for(c, a)
    assert row.category == "no_difference" and row.gap == 0
    assert any("converted from SF to SY" in r for r in row.reasoning)


def test_missing_unit_price_compares_totals():
    c = [item("contractor", "Haul debris", 2, "EA", 150, code="DEB-HAUL", id="C1")]
    a = [item("adjuster", "Haul debris", 1, "EA", None, total=150, code="DEB-HAUL", id="A1")]
    (row,) = rows_for(c, a)
    assert row.gap == Decimal("150")
    assert "unit_price_difference" not in row.discrepancy_types
    assert any("does not list a unit price" in r for r in row.reasoning)


def test_no_amount_at_all_needs_review():
    c = [item("contractor", "Haul debris", 2, "EA", 150, code="DEB-HAUL", id="C1")]
    a = [item("adjuster", "Haul debris", 1, "EA", None, total="missing", code="DEB-HAUL", id="A1")]
    (row,) = rows_for(c, a)
    assert row.category == "needs_review" and row.gap is None
    assert row.discrepancy_types == ["insufficient_data"]


def test_zero_quantity_is_a_real_value_not_missing():
    c = [item("contractor", "Air mover", 3, "EA", 30, code="WTR-AIR", id="C1")]
    a = [item("adjuster", "Air mover", 0, "EA", 30, code="WTR-AIR", id="A1")]
    (row,) = rows_for(c, a)
    assert row.gap == Decimal("90") and row.discrepancy_types == ["quantity_difference"]


def test_reasoning_never_invents_external_justification():
    c = [item("contractor", "Ice and water shield", 2, "SQ", 400, id="C1")]
    (row,) = rows_for(c, [])
    text = " ".join(row.reasoning).lower()
    for forbidden in ("building code", "irc", "required by", "policy", "approved"):
        assert forbidden not in text
    assert "verification" in text


def test_summary_reconciles_to_net_difference():
    c = [
        item("contractor", "Air mover", 18, "EA", 32, code="WTR-AIR", id="C1"),
        item("contractor", "Countertop laminate", 12, "LF", 42, code="CTR-LAM", id="C2"),
        item("contractor", "Cabinet reset", 14, "LF", 28.5, code="CAB-DR", id="C3"),
        item("contractor", "Cabinet reset", 14, "LF", 28.5, code="CAB-DR", id="C4"),
    ]
    a = [
        item("adjuster", "Air mover", 18, "EA", 28, code="WTR-AIR", id="A1"),
        item("adjuster", "Countertop laminate", 25, "SF", 18, code="CTR-LAM", id="A2"),
        item("adjuster", "Mask and prep", 80, "LF", 1.10, id="A3"),
    ]
    docs = [ParsedDocument(s, 1, items, [], None) for s, items in (("contractor", c), ("adjuster", a))]
    s = compare_parsed(*docs).summary
    D = Decimal
    parts = (
        D(s["confirmed_net_gap"]) + D(s["needs_review_contractor_amount"]) - D(s["needs_review_adjuster_amount"])
        + D(s["duplicate_contractor_amount"]) - D(s["duplicate_adjuster_amount"])
    )
    assert parts == D(s["net_difference"])
