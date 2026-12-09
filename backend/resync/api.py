"""HTTP API. Run with:  python -m resync  (or uvicorn resync.api:app)."""

from __future__ import annotations

import logging
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import __version__
from .ai.client import AIError, ai_available, model_name
from .compare import READING_MODES, compare_documents
from .extraction import MAX_FILE_BYTES, ExtractionError
from .report_pdf import build_report_pdf
from .store import ComparisonStore
from .supplement import Selection, SelectionError, build_supplement_pdf, create_draft, itemized_summary_text

ROOT = Path(__file__).resolve().parents[2]
SAMPLES_DIR = ROOT / "samples"
FRONTEND_DIST = ROOT / "frontend" / "dist"
SAMPLE_FILES = {
    "contractor": "sample_contractor_estimate.pdf",
    "adjuster": "sample_adjuster_estimate.pdf",
}

# Never log request bodies or file contents: estimates contain claim information.
log = logging.getLogger("resync")

app = FastAPI(title="Resync MVP API", version=__version__)
store = ComparisonStore()


class SelectionIn(BaseModel):
    row_id: str = Field(max_length=20)
    requested_amount: str | float | int | None = None
    note: str = Field(default="", max_length=2000)
    reviewed: bool = False


class AIReviewIn(BaseModel):
    location: str = Field(default="", max_length=200)


class SupplementIn(BaseModel):
    selections: list[SelectionIn] = Field(max_length=500)
    claim_info: dict[str, str] = Field(default_factory=dict)
    text: str | None = Field(default=None, max_length=100_000)


def _get(comparison_id: str):
    result = store.get(comparison_id)
    if result is None:
        raise HTTPException(
            404, detail={"code": "comparison_not_found", "message": "This comparison has expired or does not exist. Please upload the estimates again."}
        )
    return result


async def _read_upload(upload: UploadFile, label: str) -> bytes:
    if upload is None or not upload.filename:
        raise ExtractionError("missing_file", f"Please choose the {label} PDF.")
    data = await upload.read(MAX_FILE_BYTES + 1)
    return data


@app.exception_handler(ExtractionError)
async def _extraction_error(_, exc: ExtractionError):
    return JSONResponse(status_code=422, content={"detail": {"code": exc.code, "message": exc.message}})


@app.exception_handler(SelectionError)
async def _selection_error(_, exc: SelectionError):
    return JSONResponse(status_code=422, content={"detail": {"code": "invalid_selection", "message": str(exc)}})


_AI_STATUS = {"ai_not_configured": 503, "ai_rate_limited": 429, "ai_refused": 422, "ai_bad_request": 422,
              "ai_too_long": 422}


@app.exception_handler(AIError)
async def _ai_error(_, exc: AIError):
    status = _AI_STATUS.get(exc.code, 502)
    log.warning("AI error: %s", exc.code)
    return JSONResponse(status_code=status, content={"detail": {"code": exc.code, "message": exc.message}})


@app.get("/api/health")
def health():
    available = ai_available()
    return {"status": "ok", "version": __version__, "ai_available": available,
            "ai_model": model_name() if available else None}


@app.post("/api/compare")
async def compare(
    contractor_pdf: UploadFile = File(...),
    adjuster_pdf: UploadFile = File(...),
    mode: str = Form("auto"),
):
    if mode not in READING_MODES:
        raise ExtractionError("invalid_mode", "Reading mode must be auto, standard or ai.")
    contractor = await _read_upload(contractor_pdf, "Contractor Estimate")
    adjuster = await _read_upload(adjuster_pdf, "Adjuster Estimate")
    # AI reading can take a minute or more; keep the event loop free.
    result = await run_in_threadpool(compare_documents, contractor, adjuster, mode)  # type: ignore[arg-type]
    store.put(result)
    log.info("comparison %s created: %d rows", result.id[:8], len(result.rows))
    return result.to_dict()


@app.get("/api/comparisons/{comparison_id}")
def get_comparison(comparison_id: str):
    return _get(comparison_id).to_dict()


@app.post("/api/comparisons/{comparison_id}/ai-review")
async def ai_review(comparison_id: str, body: AIReviewIn):
    """AI suggestions (code / documentation / scope) for the contractor to verify."""
    from .ai.review import review_rows

    result = _get(comparison_id)
    result.ai_review = await run_in_threadpool(review_rows, result.rows, body.location)
    return result.ai_review


@app.get("/api/comparisons/{comparison_id}/report.pdf")
def report_pdf(comparison_id: str):
    pdf = build_report_pdf(_get(comparison_id))
    return Response(
        pdf, media_type="application/pdf",
        headers={"Content-Disposition": 'attachment; filename="resync-comparison-report.pdf"'},
    )


def _draft(comparison_id: str, body: SupplementIn, use_text: bool):
    result = _get(comparison_id)
    selections = [Selection(s.row_id, s.requested_amount, s.note, s.reviewed) for s in body.selections]
    return create_draft(result, selections, body.claim_info, body.text if use_text else None)


@app.post("/api/comparisons/{comparison_id}/supplement")
def supplement(comparison_id: str, body: SupplementIn):
    """Generate (or re-validate edited) draft text and the code-computed total."""
    return _draft(comparison_id, body, use_text=bool(body.text)).to_dict()


@app.post("/api/comparisons/{comparison_id}/supplement.pdf")
def supplement_pdf(comparison_id: str, body: SupplementIn):
    draft = _draft(comparison_id, body, use_text=True)
    return Response(
        build_supplement_pdf(draft), media_type="application/pdf",
        headers={"Content-Disposition": 'attachment; filename="resync-supplement-draft.pdf"'},
    )


@app.post("/api/comparisons/{comparison_id}/supplement.txt")
def supplement_txt(comparison_id: str, body: SupplementIn):
    draft = _draft(comparison_id, body, use_text=True)
    return Response(
        draft.text + itemized_summary_text(draft) + "\n", media_type="text/plain; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="resync-supplement-draft.txt"'},
    )


@app.get("/api/samples/{which}")
def sample(which: str):
    name = SAMPLE_FILES.get(which)
    if name is None or not (SAMPLES_DIR / name).is_file():
        raise HTTPException(404, detail={"code": "sample_not_found", "message": "Sample estimate not found."})
    return FileResponse(SAMPLES_DIR / name, media_type="application/pdf", filename=name)


# Serve the built frontend (npm run build) from the same origin when present.
if FRONTEND_DIST.is_dir():
    app.mount("/", StaticFiles(directory=FRONTEND_DIST, html=True), name="frontend")
