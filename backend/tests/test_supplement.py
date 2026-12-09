import io
from datetime import date
from decimal import Decimal

import pdfplumber
import pytest

from resync.report_pdf import build_report_pdf
from resync.supplement import (
    Selection,
    SelectionError,
    build_supplement_pdf,
    create_draft,
    itemized_summary_text,
)


def row_by_line(result, line, category=None):
    for r in result.rows:
        if r.contractor and r.contractor.line_number == line and (category is None or r.category == category):
            return r
    raise KeyError(line)


def pdf_text(data: bytes) -> str:
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        return "\n".join(p.extract_text() or "" for p in pdf.pages)


def test_only_selected_items_count_toward_total(sample_result):
    cab, dehu = row_by_line(sample_result, "6"), row_by_line(sample_result, "2")
    draft = create_draft(sample_result, [Selection(cab.id, "399.00"), Selection(dehu.id, "170.00")], today=date(2026, 12, 8))
    assert draft.total == Decimal("569.00")
    assert [i.row.id for i in draft.items] == [cab.id, dehu.id]
    assert "Total requested: $569.00" in draft.text
    assert "Air mover" not in draft.text  # not selected


def test_contractor_can_correct_amount_and_is_flagged(sample_result):
    cab = row_by_line(sample_result, "6")
    draft = create_draft(sample_result, [Selection(cab.id, "350.00", note="Measured 12.5 LF on site")])
    assert draft.total == Decimal("350.00")
    assert draft.items[0].adjusted
    assert any("differs from the computed difference" in w for w in draft.warnings)
    assert "Measured 12.5 LF on site" in draft.text


def test_review_rows_require_explicit_review(sample_result):
    counter = row_by_line(sample_result, "10", "needs_review")
    with pytest.raises(SelectionError, match="Mark it as reviewed"):
        create_draft(sample_result, [Selection(counter.id, "54.00")])
    draft = create_draft(sample_result, [Selection(counter.id, "54.00", reviewed=True)])
    assert draft.total == Decimal("54.00")


@pytest.mark.parametrize("category", ["possible_duplicate", "adjuster_higher", "no_difference"])
def test_non_requestable_rows_are_rejected(sample_result, category):
    row = next(r for r in sample_result.rows if r.category == category)
    with pytest.raises(SelectionError):
        create_draft(sample_result, [Selection(row.id, "10.00", reviewed=True)])


@pytest.mark.parametrize("amount", ["0", "-10", "abc", "", "10.555"])
def test_invalid_amounts_rejected(sample_result, amount):
    cab = row_by_line(sample_result, "6")
    with pytest.raises(SelectionError):
        create_draft(sample_result, [Selection(cab.id, amount)])


def test_empty_duplicate_and_unknown_selections_rejected(sample_result):
    cab = row_by_line(sample_result, "6")
    with pytest.raises(SelectionError):
        create_draft(sample_result, [])
    with pytest.raises(SelectionError, match="more than once"):
        create_draft(sample_result, [Selection(cab.id, "1"), Selection(cab.id, "1")])
    with pytest.raises(SelectionError, match="Unknown"):
        create_draft(sample_result, [Selection("R999", "1")])


def test_edited_text_is_kept_but_total_is_recomputed(sample_result):
    cab = row_by_line(sample_result, "6")
    draft = create_draft(sample_result, [Selection(cab.id, "399.00")], edited_text="Please pay $9,999.00 for everything.")
    assert draft.text == "Please pay $9,999.00 for everything."
    assert draft.total == Decimal("399.00")
    assert any("does not mention the computed total" in w for w in draft.warnings)
    assert "Total requested: $399.00" in itemized_summary_text(draft)


def test_draft_wording_does_not_claim_approval(sample_result):
    cab = row_by_line(sample_result, "6")
    draft = create_draft(sample_result, [Selection(cab.id, "399.00")])
    assert "not approved payments" in draft.text
    assert "approved payment of" not in draft.text.lower()


def test_supplement_pdf_total_matches_selection(sample_result):
    sels = [Selection(row_by_line(sample_result, ln).id, amt) for ln, amt in (("6", "399.00"), ("15", "225.00"), ("3", "72.00"))]
    draft = create_draft(sample_result, sels, {"claim_number": "SAMPLE-0001", "carrier": "Sample Mutual <script>"})
    text = pdf_text(build_supplement_pdf(draft))
    assert "Total requested $696.00" in text
    assert "SAMPLE-0001" in text and "Sample Mutual <script>" in text  # escaped, rendered literally


def test_report_pdf_contains_summary_totals(sample_result):
    text = pdf_text(build_report_pdf(sample_result))
    assert "+$1,436.20" in text and "-$96.40" in text and "+$1,792.80" in text
    assert "Needs review" in text and "Possible duplicate" in text
