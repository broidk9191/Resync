from decimal import Decimal

import pytest

from resync.extraction import PageText
from resync.money import parse_number, parse_user_amount
from resync.normalize import (
    conversion_factor,
    description_similarity,
    normalize_unit,
    units_compatible,
)
from resync.parsing import parse_document, parse_item_line


# --- money -------------------------------------------------------------------

@pytest.mark.parametrize("token,expected", [
    ("1,234.50", Decimal("1234.50")), ("$99", Decimal("99")), ("(120.00)", Decimal("-120.00")),
    ("-5.5", Decimal("-5.5")), ("0", Decimal("0")), ("0.00", Decimal("0.00")),
])
def test_parse_number(token, expected):
    assert parse_number(token) == expected


@pytest.mark.parametrize("token", ["--", "-", "N/A", "n/a", "TBD"])
def test_missing_tokens_are_none_not_zero(token):
    assert parse_number(token) is None


def test_parse_number_rejects_text():
    with pytest.raises(ValueError):
        parse_number("abc")


@pytest.mark.parametrize("raw", ["0", "-5", "abc", "", None, "1.234", "NaN", "Infinity"])
def test_user_amount_rejects_invalid(raw):
    with pytest.raises(ValueError):
        parse_user_amount(raw)


def test_user_amount_accepts_money_strings():
    assert parse_user_amount("$1,250.50") == Decimal("1250.50")
    assert parse_user_amount(10) == Decimal("10")


# --- normalization -----------------------------------------------------------

def test_unit_aliases_and_compatibility():
    assert normalize_unit("sq ft") == "SF"
    assert units_compatible("SF", "SY")
    assert units_compatible("SQ", "SF")
    assert not units_compatible("LF", "SF")
    assert not units_compatible("EA", "HR")
    assert not units_compatible("DA", "HR")  # not an exact conversion
    assert not units_compatible(None, "SF")
    assert conversion_factor("SY", "SF") == 9
    assert conversion_factor("SQ", "SF") == 100


def test_description_similarity_handles_abbreviations_and_order():
    assert description_similarity("R&R drywall 1/2\"", "Remove & replace drywall - 1/2\"") > 0.9
    assert description_similarity("Baseboard - remove & replace", "Remove and replace baseboard") > 0.85
    assert description_similarity("Carpet pad", "Air mover (per 24 hr)") < 0.3


# --- line parsing ------------------------------------------------------------

def test_parse_full_line():
    f = parse_item_line('5 DRY-12 Remove & replace drywall - 1/2" 160.00 SF 2.40 384.00')
    assert f == {
        "line_number": "5", "code": "DRY-12", "description": 'Remove & replace drywall - 1/2"',
        "quantity": Decimal("160.00"), "unit": "SF", "unit_price": Decimal("2.40"), "total": Decimal("384.00"),
    }


def test_parse_line_without_number_or_code_and_with_money_symbols():
    f = parse_item_line("Carpet - mid grade 1,050.00 SF $3.10 $3,255.00")
    assert f["line_number"] is None and f["code"] is None
    assert f["description"] == "Carpet - mid grade"
    assert f["quantity"] == Decimal("1050.00") and f["total"] == Decimal("3255.00")


def test_missing_values_are_distinct_from_zero():
    f = parse_item_line("14 DEB-HAUL Haul debris 1.00 EA -- 150.00")
    assert f["unit_price"] is None
    assert f["total"] == Decimal("150.00")
    z = parse_item_line("3 Air mover 0.00 EA 28.00 0.00")
    assert z["quantity"] == Decimal("0") and z["total"] == Decimal("0")


def test_description_with_numbers_is_kept_whole():
    f = parse_item_line("2 WTR-DHM Dehumidifier (per 24 hr period) - large 6.00 EA 85.00 510.00")
    assert f["description"] == "Dehumidifier (per 24 hr period) - large"
    assert f["quantity"] == Decimal("6.00")


@pytest.mark.parametrize("line", [
    "Claim: SAMPLE-0001 Insured: Jordan Sample",
    "Page 1 of 2",
    "Paint walls 480.00 ZZ 1.15 552.00",  # unknown unit
    "12.00 SF 1.00 12.00",  # no description
    "Line Item Total 5,398.10",
])
def test_non_item_lines_are_rejected(line):
    assert parse_item_line(line) is None


def test_parse_document_rooms_totals_and_unparsed():
    pages = [
        PageText(1, [
            "CONTRACTOR ESTIMATE", "# Code Description Qty Unit Unit Price Total",
            "Room: Kitchen", "1 DRY-12 Drywall 10.00 SF 2.00 20.00", "Some note without numbers",
        ]),
        PageText(2, ["Room: Bath", "2 Paint walls 5.00 SF 1.00 5.00", "Sales Tax 1.20", "Line Item Total 25.00"]),
    ]
    doc = parse_document(pages, "contractor")
    assert [(i.id, i.room, i.page) for i in doc.items] == [("C1", "Kitchen", 1), ("C2", "Bath", 2)]
    assert doc.stated_total == Decimal("25.00")
    assert doc.items_total == Decimal("25.00")
    assert doc.warnings == []
    assert [u.text for u in doc.unparsed_lines] == ["CONTRACTOR ESTIMATE", "Some note without numbers"]


def test_parse_document_warns_when_stated_total_differs():
    doc = parse_document([PageText(1, ["1 Drywall 10.00 SF 2.00 20.00", "Line Item Total 99.00"])], "adjuster")
    assert doc.to_dict()["stated_total_matches"] is False
    assert any("differs" in w for w in doc.warnings)


def test_arithmetic_inconsistency_is_noted_and_printed_total_kept():
    doc = parse_document([PageText(1, ["1 Drywall 10.00 SF 2.00 25.00"])], "adjuster")
    item = doc.items[0]
    assert item.total == Decimal("25.00")
    assert any("does not equal" in n for n in item.notes)


def test_missing_total_is_derived_but_flagged():
    doc = parse_document([PageText(1, ["1 Drywall 10.00 SF 2.00 --"])], "adjuster")
    item = doc.items[0]
    assert item.total is None
    assert item.effective_total == Decimal("20.00")
    assert item.total_is_derived
