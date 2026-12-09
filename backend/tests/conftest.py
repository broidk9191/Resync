from __future__ import annotations

import io
from decimal import Decimal
from pathlib import Path

import pytest
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas

from resync.compare import compare_documents
from resync.models import LineItem

SAMPLES = Path(__file__).resolve().parents[2] / "samples"


def D(x) -> Decimal | None:
    return None if x is None else Decimal(str(x))


_counters: dict[str, int] = {}


def item(source="contractor", desc="Item", qty=1, unit="EA", price=None, total=None, code=None, room=None,
         id=None, line=None, page=1) -> LineItem:
    prefix = "C" if source == "contractor" else "A"
    if id is None:
        _counters[prefix] = _counters.get(prefix, 0) + 1
        id = f"{prefix}{_counters[prefix]}"
    q, p = D(qty), D(price)
    if total == "missing":
        t = None
    else:
        t = D(total)
        if t is None and q is not None and p is not None:
            t = q * p
    return LineItem(id=id, source=source, page=page, line_number=line, code=code, description=desc,
                    quantity=q, unit=unit, unit_price=p, total=t, room=room, raw_text=desc)


def make_pdf(pages: list[list[str]], **kwargs) -> bytes:
    """Text-based PDF with one string per line."""
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=letter, **kwargs)
    for lines in pages:
        y = 740
        c.setFont("Helvetica", 9)
        for line in lines:
            c.drawString(40, y, line)
            y -= 14
        c.showPage()
    c.save()
    return buf.getvalue()


def make_image_only_pdf() -> bytes:
    """A PDF with drawn shapes but no text, like a scanned page."""
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=letter)
    for i in range(20):
        c.rect(40, 700 - i * 30, 500, 20, fill=1)
    c.showPage()
    c.save()
    return buf.getvalue()


@pytest.fixture(scope="session")
def sample_bytes() -> tuple[bytes, bytes]:
    return (
        (SAMPLES / "sample_contractor_estimate.pdf").read_bytes(),
        (SAMPLES / "sample_adjuster_estimate.pdf").read_bytes(),
    )


@pytest.fixture(scope="session")
def sample_result(sample_bytes):
    return compare_documents(*sample_bytes)


@pytest.fixture(autouse=True)
def _no_real_ai(monkeypatch):
    """Tests never call the real AI service: AI is off unless a test enables it with a fake."""
    import resync.ai.client as ai_client

    monkeypatch.setenv("RESYNC_AI_DISABLED", "1")

    def _blocked():
        raise AssertionError("tests must not create a real Anthropic client")

    monkeypatch.setattr(ai_client, "_get_client", _blocked)
