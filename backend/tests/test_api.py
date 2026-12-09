import pytest
from fastapi.testclient import TestClient

from resync.api import app

from .conftest import make_image_only_pdf


@pytest.fixture(scope="module")
def client():
    return TestClient(app)


@pytest.fixture(scope="module")
def comparison(client, sample_bytes):
    files = {
        "contractor_pdf": ("c.pdf", sample_bytes[0], "application/pdf"),
        "adjuster_pdf": ("a.pdf", sample_bytes[1], "application/pdf"),
    }
    r = client.post("/api/compare", files=files)
    assert r.status_code == 200, r.text
    return r.json()


def test_health(client):
    assert client.get("/api/health").json()["status"] == "ok"


def test_compare_returns_rows_and_summary(comparison):
    assert comparison["summary"]["net_difference"] == "1792.80"
    assert len(comparison["rows"]) == 17
    first = comparison["rows"][0]
    assert first["rank"] == 1 and first["gap"] == "399.00"
    assert first["contractor"]["raw_text"].startswith("6 CAB-DR")


def test_compare_rejects_bad_uploads(client, sample_bytes):
    r = client.post("/api/compare", files={
        "contractor_pdf": ("c.pdf", sample_bytes[0], "application/pdf"),
        "adjuster_pdf": ("a.docx", b"PK\x03\x04 word file", "application/octet-stream"),
    })
    assert r.status_code == 422
    assert r.json()["detail"]["code"] == "not_pdf"

    r = client.post("/api/compare", files={
        "contractor_pdf": ("c.pdf", make_image_only_pdf(), "application/pdf"),
        "adjuster_pdf": ("a.pdf", sample_bytes[1], "application/pdf"),
    })
    assert r.status_code == 422 and r.json()["detail"]["code"] == "no_text"


def test_missing_file_field(client, sample_bytes):
    r = client.post("/api/compare", files={"contractor_pdf": ("c.pdf", sample_bytes[0], "application/pdf")})
    assert r.status_code == 422


def test_get_and_report(client, comparison):
    cid = comparison["comparison_id"]
    assert client.get(f"/api/comparisons/{cid}").json()["summary"] == comparison["summary"]
    r = client.get(f"/api/comparisons/{cid}/report.pdf")
    assert r.status_code == 200 and r.content.startswith(b"%PDF")
    assert client.get("/api/comparisons/doesnotexist").status_code == 404


def test_supplement_flow(client, comparison):
    cid = comparison["comparison_id"]
    rows = comparison["rows"]
    pick = [r for r in rows if r["category"] == "contractor_higher"][:2]
    body = {
        "selections": [{"row_id": r["id"], "requested_amount": r["gap"]} for r in pick],
        "claim_info": {"claim_number": "SAMPLE-0001"},
    }
    r = client.post(f"/api/comparisons/{cid}/supplement", json=body)
    assert r.status_code == 200, r.text
    draft = r.json()
    assert draft["total"] == "624.00" and draft["item_count"] == 2
    assert "SAMPLE-0001" in draft["text"]

    body["text"] = draft["text"] + "\nExtra line added by contractor."
    pdf = client.post(f"/api/comparisons/{cid}/supplement.pdf", json=body)
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    txt = client.post(f"/api/comparisons/{cid}/supplement.txt", json=body)
    assert "Extra line added by contractor." in txt.text and "Total requested: $624.00" in txt.text


def test_supplement_validation_error(client, comparison):
    cid = comparison["comparison_id"]
    dup = next(r for r in comparison["rows"] if r["category"] == "possible_duplicate")
    r = client.post(f"/api/comparisons/{cid}/supplement", json={"selections": [{"row_id": dup["id"], "requested_amount": "10"}]})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "invalid_selection"


def test_sample_download(client):
    r = client.get("/api/samples/contractor")
    assert r.status_code == 200 and r.content.startswith(b"%PDF")
    assert client.get("/api/samples/../../etc").status_code == 404
