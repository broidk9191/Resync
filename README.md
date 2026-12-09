# Resync

**Every line item. Every dollar. In minutes.**

Resync is a web app for restoration contractors. It compares a contractor's repair estimate with an
insurance adjuster's estimate line by line, shows each difference with both original entries side by
side, and helps the contractor prepare an editable supplement request from the items they review and
select.

This is an MVP built for CS175 (Team 14). It is a working end-to-end demo, not a production service.

> **What Resync does not do:** it does not email insurers, file claims, negotiate, predict whether a
> supplement will be approved, or guarantee payment. A difference between two estimates is not proof
> that more payment is owed. The contractor reviews everything and submits through their own channel.

## Features

| Step | What happens |
|---|---|
| **Upload** | Two labeled PDF slots (Contractor Estimate, Adjuster Estimate). The app checks file type and size, password protection, and whether the PDF contains readable text, and shows a clear message when a file can't be used. |
| **Compare** | Extracts line items (code, description, quantity, unit, unit price, total, source page, room) and matches equivalent items by item code, normalized description and room. Uncertain or ambiguous matches are flagged rather than guessed, incompatible units are never compared, and exact duplicate entries are not counted twice. |
| **Review Report** | Summary totals, an extraction cross-check against each estimate's printed total, and searchable, filterable tables of contractor-higher gaps (ranked), adjuster-higher gaps (shown separately), items needing review, duplicates and clean matches. Each row has a "Why?" explanation and the original text. Downloadable PDF report. |
| **AI reading (optional)** | Claude reads estimates the standard parser can't: scans, photos, and other layouts such as Xactimate or Symbility exports with tax/O&P/RCV columns and wrapped descriptions. Claude only transcribes. Resync re-checks every line's arithmetic and the printed estimate total in code, flags lines that don't add up or were hard to read, and labels the document "Read by AI". |
| **AI considerations (optional)** | For a property location you enter (city, county, state), Claude suggests where a local building code requirement *may* apply, what documentation would support a line, and possible issues in the contractor's own estimate. Each suggestion is labeled "AI · verify" and names who to verify it with. Code section numbers are removed, and any statement that the insurer must pay is dropped. |
| **Prepare Supplement** | Select, correct or exclude items, confirm review of uncertain matches, add notes and optional claim details, generate an editable draft, then download PDF or TXT. Only selected and reviewed items count toward the total, which the server recalculates. |

Gap is calculated as **contractor amount − adjuster amount**. All gaps and totals are computed in code,
never by the AI.

## Quick start

Prerequisites: **Python 3.11+** and **Node.js 18+**.

```bash
# 1. Backend
cd backend
python -m venv .venv
# Windows:  .venv\Scripts\activate      macOS/Linux:  source .venv/bin/activate
pip install -r requirements-dev.txt

# 2. Frontend (build once; the backend serves the built files)
cd ../frontend
npm install
npm run build

# 3. (Optional) enable AI features
cd ../backend
copy .env.example .env        # macOS/Linux: cp .env.example .env
#    then open backend/.env and set ANTHROPIC_API_KEY=...   (.env is gitignored)

# 4. Run
python -m resync              # http://127.0.0.1:8000  (prints "AI features: ON" or "off")
```

Without a key everything except AI reading and AI considerations works, and nothing leaves the machine.

Open <http://127.0.0.1:8000>, click **Use synthetic sample estimates**, then **Compare estimates**.

### Development mode (hot reload)

```bash
cd backend && python -m resync --reload        # API on :8000
cd frontend && npm run dev                     # UI on http://localhost:5173 (proxies /api to :8000)
```

## Demo workflow

1. Start the server (`python -m resync`) and open the app.
2. **Upload:** click *Use synthetic sample estimates*, which loads `samples/sample_*_estimate.pdf`, then *Compare estimates*.
3. **Review Report:** expect a net difference of **+$1,792.80**, **9** contractor-higher items (**+$1,436.20**),
   **2** adjuster-higher items (**−$96.40**), **2** needing review, **1** duplicate and **3** clean matches.
   Try searching "trim" and clicking *Why?* on the ambiguous match. Download the PDF report.
4. **Prepare Supplement:** *Select all confirmed*, tick *Laminate countertop*, confirm review, enter `54.00`,
   then *Generate draft*. The total should be **$1,490.20**. Edit the text and download the PDF/TXT.

Full expected results: [samples/EXPECTED_RESULTS.md](samples/EXPECTED_RESULTS.md).

### Demo with real (redacted) estimates

1. Put redacted estimate PDFs in `private_estimates/` at the repo root. The folder is gitignored, so never
   move them anywhere else in the repo.
2. Check how each one reads **before** the demo:
   ```bash
   cd backend
   python scripts/check_estimate.py ../private_estimates/contractor.pdf
   python scripts/check_estimate.py ../private_estimates/adjuster.pdf --source adjuster
   ```
   This prints every line read, the reading method, the sum vs. the printed total, and warnings.
   If the sum doesn't match the printed total, compare the flagged lines with the PDF.
3. In the app, choose **Automatic** (or **AI reading**), upload the pair and compare. AI reading takes
   roughly one to three minutes for a long estimate. Run the pair once before presenting: the same file
   is cached in memory for an hour, so the live run is instant and costs nothing extra.
4. On the report, enter the property's city/county/state under **AI considerations to verify** and
   click **Run AI review**.

Scripted version of the synthetic flow, using the same HTTP endpoints as the UI:

```bash
cd backend
python scripts/demo_end_to_end.py ../demo_output --url http://127.0.0.1:8000
```

## Tests

```bash
cd backend && python -m pytest          # 125 tests: parsing, extraction errors, matching, gaps,
                                        # sorting, duplicates, missing values, units, supplement, API,
                                        # AI reading/review with a fake model (no key, no network)
cd frontend && npm test                 # money math, selection totals, filters, file validation, AI notes
cd frontend && npm run build            # strict TypeScript type check + production build
```

## AI features: how they work and what they cost

* **Model:** `claude-opus-5-5` via the Anthropic API (change with `RESYNC_AI_MODEL`). Structured outputs
  constrain the response to a fixed schema.
* **Reading modes:** *Automatic* (default) uses the free standard parser and switches to AI only when the
  standard parser finds no items or its items don't add up to the printed total. *AI reading* always uses
  AI. *Standard only* never does.
* **Checks in code:** quantity × unit price (+ tax + O&P when printed) vs. the line total, and the sum of
  all lines vs. the printed line-item total. Mismatches show up as notes and warnings, never silently fixed.
  Values Claude marks as hard to read are flagged.
* **Long estimates** are split into 6-page chunks that are read in parallel.
* **Cost:** not measured yet. Based on list pricing ($4 / $20 per million input / output tokens), we
  *estimate* roughly $0.50–$2 per comparison for a pair of 10–20 page estimates. Check the Anthropic
  console after the first real runs.
* **Building codes:** the AI does not look up code text and is not a code authority. It is told the
  property location and asked only for points *to verify*. Section numbers are removed in code
  (`backend/resync/ai/review.py`) because the model cannot back them up and local adoption varies.

## Supported PDF layout (standard parser)

The standard parser reads **text-based** PDFs, meaning files exported from software rather than scanned. Each line item
must be on one text line in this order:

```
[#]  [CODE]  DESCRIPTION ...  QTY  UNIT  UNIT_PRICE  TOTAL
5    DRY-12  Remove & replace drywall - 1/2"   160.00  SF  2.40  384.00
     Haul debris - pickup truck load             1.00  EA  --    150.00
```

* `#` (line number) and `CODE` are optional. A code is 2–5 capital letters, a hyphen, then 1–6 letters
  or digits (e.g. `WTR-DHM`).
* Units: SF, SY, SQ, LF, EA, HR, DA, WK, CF, CY, GAL, LS, MO (plus common aliases). SF/SY/SQ and
  CF/CY are converted exactly. All other units must match exactly to be compared.
* `--` or `N/A` in a numeric column means *not listed*, which is kept distinct from zero.
* `$` and thousands separators are accepted; `(120.00)` is read as negative.
* `Room: Kitchen` (or `Area:` / `Section:`) lines assign a room to the items that follow.
* A `Line Item Total` or `Subtotal` line is used to check that every item was read.

Everything else (headers, notes, tax/O&P lines) is skipped and listed under *lines not read as line items*.

## Known limitations

* **Standard parser layouts:** only the layout above. Other layouts need AI reading.
* **AI reading accuracy is unmeasured.** The AI code paths were tested with a fake model only; no live
  API call has been made from this repository yet. Reading quality on real Xactimate / insurer PDFs
  must be checked with `scripts/check_estimate.py` before relying on it. AI can misread values; the
  code-side checks catch arithmetic and total mismatches, not every misreading (e.g. a wrong
  description or room).
* **AI considerations are suggestions,** not code determinations. They do not cite or quote code text.
* Without an API key, scanned estimates are rejected with an explanation.
* **Matching:** deterministic heuristics with fixed thresholds. There are no real-world accuracy
  measurements, and the thresholds were tuned only on synthetic data. Cross-room matches are penalized,
  so the same work recorded under different room names may show up as missing on both sides.
* **One-to-many** (one contractor line vs. several adjuster lines) is flagged for review, not resolved.
* **Supplement wording** comes only from the estimate entries. It contains no code citations or pricing
  evidence; the contractor must add support.
* **State:** comparisons are kept in server memory for up to 1 hour and are lost on restart. There are
  no accounts, history or revision tracking.
* **Deferred until the core workflow is validated:** revision history, claim management, estimating-software
  integrations, model training, accounts, subscriptions and payments.

## Privacy and security

* Uploaded PDFs are processed in memory and never written to disk.
* **AI is opt-in per server** (only when `ANTHROPIC_API_KEY` is set). When AI reading is used, that PDF is
  sent to the Anthropic API; the upload screen says so. Standard-only mode sends nothing anywhere. AI
  considerations send only line items and the location typed by the user, never claim fields.
* Only extracted line items (and AI readings, keyed by file hash) are kept, in memory, for up to an hour.
* Logs contain no claim contents, filenames, prompts or AI responses.
* The API key lives in `backend/.env` or the environment, both outside git. Do not commit real claim
  documents; use the gitignored `private_estimates/` folder.

## Project layout

```
backend/
  resync/          extraction, parsing, normalize, matching, discrepancies, compare,
                   report_pdf, supplement, store, api (FastAPI)
  resync/ai/       client (Anthropic SDK), extract (AI reading), review (considerations)
  tests/           pytest suite
  scripts/         generate_samples.py, demo_end_to_end.py, check_estimate.py
frontend/          React + TypeScript (Vite) UI
samples/           synthetic sample PDFs + EXPECTED_RESULTS.md
docs/              ARCHITECTURE.md, AI_DEVELOPMENT_LOG.md
```

Architecture and algorithm details: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).
AI-assistance disclosure record: [docs/AI_DEVELOPMENT_LOG.md](docs/AI_DEVELOPMENT_LOG.md).
