"""PDF validation and text extraction.

PDFs are read from memory and never written to disk or logged.
"""

from __future__ import annotations

import io
import logging
from dataclasses import dataclass

import pdfplumber
from pdfminer.pdfdocument import PDFPasswordIncorrect
from pdfminer.pdfparser import PDFSyntaxError

MAX_FILE_BYTES = 15 * 1024 * 1024  # 15 MB
MAX_PAGES = 150
# Pages with fewer extractable characters than this are treated as image-only.
MIN_TEXT_CHARS_PER_PAGE = 20

# pdfminer is chatty about malformed PDFs; keep its logs (which can include
# document fragments) out of the application log.
logging.getLogger("pdfminer").setLevel(logging.ERROR)


class ExtractionError(Exception):
    """A user-facing problem with an uploaded file."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass
class PageText:
    number: int  # 1-based
    lines: list[str]


def validate_pdf_bytes(data: bytes, label: str) -> None:
    if not data:
        raise ExtractionError("empty_file", f"The {label} file is empty.")
    if len(data) > MAX_FILE_BYTES:
        mb = MAX_FILE_BYTES // (1024 * 1024)
        raise ExtractionError("file_too_large", f"The {label} is larger than {mb} MB.")
    if not data.lstrip()[:5] == b"%PDF-":
        raise ExtractionError("not_pdf", f"The {label} is not a PDF file. Please upload a .pdf estimate.")


def extract_pages(data: bytes, label: str) -> list[PageText]:
    """Validate and extract text lines per page.

    Raises ExtractionError with a message suitable for showing to the contractor.
    """
    validate_pdf_bytes(data, label)
    try:
        pdf = pdfplumber.open(io.BytesIO(data))
    except PDFPasswordIncorrect:
        raise ExtractionError("encrypted", f"The {label} is password-protected. Please upload an unlocked copy.")
    except (PDFSyntaxError, Exception) as exc:  # pdfminer raises many types for corrupt files
        if "password" in str(exc).lower() or "encrypt" in str(exc).lower():
            raise ExtractionError("encrypted", f"The {label} is password-protected. Please upload an unlocked copy.")
        raise ExtractionError("unreadable_pdf", f"The {label} could not be opened. The file may be damaged.")

    with pdf:
        try:
            page_count = len(pdf.pages)
        except Exception:
            raise ExtractionError("unreadable_pdf", f"The {label} could not be opened. The file may be damaged.")
        if page_count == 0:
            raise ExtractionError("no_pages", f"The {label} has no pages.")
        if page_count > MAX_PAGES:
            raise ExtractionError("too_many_pages", f"The {label} has {page_count} pages; the limit is {MAX_PAGES}.")

        pages: list[PageText] = []
        text_chars = 0
        for idx, page in enumerate(pdf.pages, start=1):
            try:
                text = page.extract_text(x_tolerance=1.5, y_tolerance=3) or ""
            except Exception:
                raise ExtractionError("unreadable_pdf", f"Page {idx} of the {label} could not be read.")
            lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
            text_chars += sum(len(ln) for ln in lines)
            pages.append(PageText(number=idx, lines=lines))

    if text_chars < MIN_TEXT_CHARS_PER_PAGE * page_count:
        raise ExtractionError(
            "no_text",
            f"The {label} has little or no selectable text. It may be a scanned or photographed document. "
            "Scanned PDFs (OCR) are not supported in this version; please upload the estimate as exported "
            "from your estimating software.",
        )
    return pages
