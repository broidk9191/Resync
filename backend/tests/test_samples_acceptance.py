"""Acceptance test: the synthetic sample estimates produce the documented results.

Expected values were worked out by hand from the sample data and are listed in
samples/EXPECTED_RESULTS.md. If this test fails, either the code or that
document is wrong.
"""

from decimal import Decimal

# (contractor line #, adjuster line # or None, category, discrepancy types, gap)
EXPECTED_CONFIRMED = [
    ("6", None, "contractor_higher", ["missing_from_adjuster"], "399.00"),
    ("15", None, "contractor_higher", ["missing_from_adjuster"], "225.00"),
    ("2", "2", "contractor_higher", ["quantity_difference"], "170.00"),
    ("16", "14", "contractor_higher", ["quantity_difference"], "150.00"),
    ("12", "10", "contractor_higher", ["quantity_difference"], "130.20"),
    ("4", None, "contractor_higher", ["missing_from_adjuster"], "126.00"),
    ("5", "4", "contractor_higher", ["quantity_difference", "unit_price_difference"], "114.00"),
    ("3", "3", "contractor_higher", ["unit_price_difference"], "72.00"),
    ("9", "7", "contractor_higher", ["quantity_difference", "unit_price_difference"], "50.00"),
    (None, "6", "adjuster_higher", ["missing_from_contractor"], "-88.00"),
    ("13", "11", "adjuster_higher", ["unit_price_difference"], "-8.40"),
]


def _ln(item):
    return item.line_number if item else None


def test_documents_read_completely(sample_result):
    c, a = sample_result.contractor.to_dict(), sample_result.adjuster.to_dict()
    assert (c["item_count"], c["items_total"], c["stated_total_matches"]) == (16, "7190.90", True)
    assert (a["item_count"], a["items_total"], a["stated_total_matches"]) == (14, "5398.10", True)


def test_confirmed_differences_in_ranked_order(sample_result):
    confirmed = [r for r in sample_result.rows if r.category in ("contractor_higher", "adjuster_higher")]
    got = [(_ln(r.contractor), _ln(r.adjuster), r.category, r.discrepancy_types, f"{r.gap:.2f}") for r in confirmed]
    assert got == EXPECTED_CONFIRMED
    assert [r.rank for r in confirmed[:9]] == list(range(1, 10))


def test_review_duplicate_and_clean_matches(sample_result):
    review = {_ln(r.contractor): r for r in sample_result.rows if r.category == "needs_review"}
    assert set(review) == {"10", "14"}
    assert review["10"].discrepancy_types == ["incompatible_units"]
    assert [_ln(c.item) for c in review["10"].candidates] == ["8"]
    assert review["10"].indicative_difference == Decimal("54.00")
    assert review["14"].discrepancy_types == ["ambiguous_match"]
    assert sorted(_ln(c.item) for c in review["14"].candidates) == ["12", "13"]
    assert all(r.gap is None for r in review.values())

    dups = [r for r in sample_result.rows if r.category == "possible_duplicate"]
    assert [_ln(r.contractor) for r in dups] == ["7"]

    clean = sorted((_ln(r.contractor), _ln(r.adjuster)) for r in sample_result.rows if r.category == "no_difference")
    assert clean == [("1", "1"), ("11", "9"), ("8", "5")]


def test_summary_totals(sample_result):
    s = sample_result.summary
    assert s["contractor_total"] == "7190.90"
    assert s["adjuster_total"] == "5398.10"
    assert s["net_difference"] == "1792.80"
    assert s["contractor_higher_total"] == "1436.20"
    assert s["adjuster_higher_total"] == "-96.40"
    assert s["needs_review_contractor_amount"] == "593.60"
    assert s["needs_review_adjuster_amount"] == "539.60"
    assert s["duplicate_contractor_amount"] == "399.00"
    assert s["counts"] == {
        "contractor_higher": 9, "adjuster_higher": 2, "needs_review": 2, "possible_duplicate": 1, "no_difference": 3,
    }


def test_every_item_appears_exactly_once(sample_result):
    seen = []
    for r in sample_result.rows:
        for it in [r.contractor, r.adjuster] + [c.item for c in r.candidates]:
            if it is not None:
                seen.append(it.id)
    assert len(seen) == len(set(seen)) == 16 + 14
