# Resync MVP: architecture

## Overview

```
Browser (React + TypeScript, Vite)
  Upload → Compare → Review Report → Prepare Supplement
        │  multipart PDFs / JSON selections
        ▼
FastAPI (backend/resync/api.py)
        │
        ├─ extraction.py    validate PDF (type, size, encryption, text present) → text lines per page (pdfplumber)
        ├─ parsing.py       text lines → LineItem records (code, description, qty, unit, unit price, total, page, room)
        ├─ normalize.py     unit aliases and exact conversions, description normalization, similarity
        ├─ matching.py      duplicate detection, pair scoring, one-to-one matching, review groups
        ├─ discrepancies.py signed gaps, discrepancy types, reasoning text, ranking, summary
        ├─ compare.py       orchestrates the above → ComparisonResult
        ├─ store.py         in-memory results (1 hour TTL, max 50; PDFs are never stored)
        ├─ report_pdf.py    comparison report PDF (reportlab)
        └─ supplement.py    validate contractor selections → draft text, computed total, PDF/TXT export
```

Each stage is a plain Python module with no web dependencies, so it can be unit-tested on its own.
The API layer only does I/O and error mapping.

## Data flow

1. **Upload.** `POST /api/compare` receives `contractor_pdf` and `adjuster_pdf`. Bytes stay in memory.
2. **Extract.** pdfplumber reads each page's text. The request is rejected with a specific code
   (`not_pdf`, `encrypted`, `no_text`, `file_too_large`, `no_line_items`, ...) and a readable message
   if the file can't be used. Image-only PDFs are rejected because OCR is not implemented.
3. **Parse.** Each line is matched right-to-left against `QTY UNIT UNIT_PRICE TOTAL`, followed by an
   optional line number, an optional item code and the description. `--` / `N/A` mean "not listed" and
   become `None`, which is different from `0`. `Room:` lines set the room. `Line Item Total` is used to
   cross-check that every item was read. Lines that aren't recognized are returned so the user can see
   them.
4. **Match** (`matching.py`).
   * Exact duplicates within one estimate (same code, description, room, quantity, price, total) are
     set aside.
   * Pair score: same item code → `0.70 + 0.30 × description similarity`; otherwise description
     similarity (×0.9 if both have different codes); ×0.6 if both rooms are known and differ.
     Description similarity combines token Dice overlap and character sequence ratio after
     normalizing abbreviations (`R&R` → remove replace, `1/2"`, plurals, ...).
   * Pairs ≥ 0.80 with compatible units are accepted greedily, best first. A pair is **not** accepted
     if another free candidate scoring ≥ 0.50 is within 0.06, because picking one would be a guess.
   * Remaining contractor items with candidates ≥ 0.50 become *needs review* groups (ambiguous,
     incompatible units, or low confidence). Their candidates are reserved so they aren't also
     reported as missing.
   * Anything left is missing on one side. The closest entry is mentioned when its score is ≥ 0.30.
5. **Discrepancies** (`discrepancies.py`). For confirmed pairs: `gap = contractor total − adjuster total`
   (Decimal). Quantities and unit prices are compared after exact unit conversion (SF/SY/SQ,
   CF/CY only). When both differ, the gap is split into quantity and price effects. Reasoning
   sentences are built only from the two entries. No codes, policies or prices are invented, and every
   positive gap carries a "contractor verification needed" note. Rows are ranked: positive gaps
   largest first, then negative gaps, review, duplicates, no difference.
6. **Report.** The JSON goes to the UI. `GET /api/comparisons/{id}/report.pdf` renders the same data.
7. **Supplement.** `POST /api/comparisons/{id}/supplement` takes `{row_id, requested_amount, note,
   reviewed}` selections. The server checks that each row is selectable (contractor-higher, or
   needs-review with `reviewed: true`), selected once, and has a positive amount with at most 2
   decimals. It then computes the total itself and builds the draft. Edited text is accepted for
   export, but the attached itemized summary and total are always recomputed from the selections.
   The server warns if the edited text no longer mentions the computed total.

## AI features (`backend/resync/ai/`)

* `client.py`: one streamed Messages call (`client.beta.messages.stream`) with `output_format=<pydantic
  model>` (structured outputs), adaptive thinking at `RESYNC_AI_EFFORT` (default medium), and the
  server-side fallback beta. Every SDK error, `refusal` and `max_tokens` stop maps to an `AIError(code,
  message)` that the API returns as 422/429/502/503. Nothing is logged except error codes.
* `extract.py`: splits the PDF into 6-page chunks (pypdf) and sends each as a base64 `document` block
  in parallel. The schema asks for strings as printed (`quantity`, `unit_price`, `tax`,
  `overhead_profit`, `total`, `room`, `uncertain`...). Conversion to `LineItem` reuses `parse_number` and
  `normalize_unit`; missing stays `None`. Code re-checks qty × price (+ tax + O&P) against the total and
  the item sum against the printed total. Results are cached in memory by SHA-256 + source for 1 hour.
* `compare.read_document(mode)`: `standard`, `ai`, or `auto` (standard first; AI if standard finds no
  items or doesn't reconcile with the printed total; if AI then fails, the standard reading is kept with
  a warning). Both documents are read concurrently. `ParsedDocument.method` records which reader was used.
* `review.py`: sends the non-trivial rows (descriptions, quantities, units, prices, gaps) and the typed
  location, never claim fields. The model returns a summary plus notes of kind `code_consideration`,
  `documentation` or `scope_check`. Code then replaces section/table/edition references, drops notes
  for unknown rows or notes claiming the insurer must pay/approve, and adds a disclaimer. The result is
  stored on the comparison and rendered as "AI suggestion (verify)" in the UI and report PDF. The
  contractor can copy a suggestion into their supplement note.

## Design choices

* **Deterministic first.** No ML model or paid API is needed for the core flow; AI is an optional
  reader and advisor, and never computes gaps or totals. Every match and amount can be explained,
  and the thresholds are constants at the top of `matching.py`.
* **Decimal money.** All arithmetic uses `decimal.Decimal`. JSON carries amounts as strings, and the
  UI uses integer cents for its live (display-only) total.
* **Don't guess.** Ambiguous and unit-incompatible matches go to review and are excluded from totals.
  Missing values stay missing.
* **Single origin.** In production mode FastAPI serves the built frontend (`frontend/dist`), so the demo
  is one process. In development, Vite proxies `/api` to the backend.
* **Privacy.** PDFs are processed in memory and not written to disk. Only extracted line items are kept,
  in memory for at most an hour. Nothing is sent to external services unless AI is configured and used
  (see above). Logs record only the
  comparison id and row count, never claim contents or filenames.

## API

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/health` | liveness, `ai_available`, `ai_model` |
| POST | `/api/compare` | multipart `contractor_pdf`, `adjuster_pdf`, optional `mode` (`auto`/`standard`/`ai`) → comparison JSON |
| POST | `/api/comparisons/{id}/ai-review` | `{location}` → AI considerations (stored on the comparison) |
| GET | `/api/comparisons/{id}` | stored comparison JSON |
| GET | `/api/comparisons/{id}/report.pdf` | comparison report PDF |
| POST | `/api/comparisons/{id}/supplement` | selections (+ optional edited text) → draft JSON with computed total and warnings |
| POST | `/api/comparisons/{id}/supplement.pdf` | same body → supplement PDF (edited text + itemized summary) |
| POST | `/api/comparisons/{id}/supplement.txt` | same body → plain-text draft + itemized summary |
| GET | `/api/samples/{contractor\|adjuster}` | synthetic sample PDFs for the demo |

Errors return `{"detail": {"code": "...", "message": "..."}}` with HTTP 422 (bad input), 404
(unknown or expired comparison), or for AI problems 503 (`ai_not_configured`), 429 (`ai_rate_limited`)
or 502 (service errors).

## Frontend

`src/App.tsx` holds the step state, files, comparison result, selections and claim details.
`components/UploadStep`, `ReportStep` and `SupplementStep` render the stages. `filter.ts` (search
and category filters) and `money.ts` (cents math) are pure and unit-tested with Vitest.
