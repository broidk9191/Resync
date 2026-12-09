import pytest

from resync.compare import compare_documents, parse_pdf
from resync.extraction import MAX_FILE_BYTES, ExtractionError, extract_pages

from .conftest import make_image_only_pdf, make_pdf


def _code(fn, *args):
    with pytest.raises(ExtractionError) as exc:
        fn(*args)
    return exc.value.code


def test_rejects_empty_file():
    assert _code(extract_pages, b"", "Contractor Estimate") == "empty_file"


def test_rejects_non_pdf():
    assert _code(extract_pages, b"PK\x03\x04 this is a zip or docx", "Contractor Estimate") == "not_pdf"


def test_rejects_oversized_file():
    assert _code(extract_pages, b"%PDF-" + b"0" * MAX_FILE_BYTES, "Adjuster Estimate") == "file_too_large"


def test_rejects_corrupt_pdf():
    assert _code(extract_pages, b"%PDF-1.4\n garbage garbage", "Adjuster Estimate") == "unreadable_pdf"


def test_rejects_image_only_pdf_with_ocr_message():
    with pytest.raises(ExtractionError) as exc:
        extract_pages(make_image_only_pdf(), "Adjuster Estimate")
    assert exc.value.code == "no_text"
    assert "scanned" in exc.value.message


def test_rejects_password_protected_pdf():
    pdf = make_pdf([["1 Drywall 10.00 SF 2.00 20.00"] * 5], encrypt="secret")
    assert _code(extract_pages, pdf, "Contractor Estimate") == "encrypted"


def test_rejects_text_pdf_without_line_items():
    pdf = make_pdf([["This is a letter, not an estimate."] * 5])
    assert _code(parse_pdf, pdf, "contractor") == "no_line_items"


def test_error_message_names_the_document():
    with pytest.raises(ExtractionError) as exc:
        compare_documents(make_pdf([["1 Drywall 10.00 SF 2.00 20.00"] * 3]), b"not a pdf")
    assert "Adjuster Estimate" in exc.value.message


def test_sample_pages_and_source_pages(sample_bytes):
    pages = extract_pages(sample_bytes[0], "Contractor Estimate")
    assert len(pages) == 2
    doc = parse_pdf(sample_bytes[0], "contractor")
    assert {i.page for i in doc.items} == {1, 2}
    assert doc.items[0].raw_text == "1 WTR-EXT Water extraction from carpeted floor 420.00 SF 0.95 399.00"
