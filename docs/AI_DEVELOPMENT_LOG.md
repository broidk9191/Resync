# AI-assisted development log

The course allows AI for product development but requires disclosure. This file records what was
AI-assisted and what still needs human review, so the team can write an accurate development
explanation. **Team members should add their own review and testing entries below; nothing here
claims human review that has not happened.**

## Session 1: 2026-12-08: initial MVP build

**Tool:** Claude Code (Anthropic Claude model) in VS Code, working in this repository on Henry Lo's
machine from a written MVP specification prompt and the team's project-context handoff.

**AI-generated (all of the initial code in this commit):**

| Area | Files |
|---|---|
| PDF validation and text extraction | `backend/resync/extraction.py` |
| Line-item parsing and supported layout | `backend/resync/parsing.py` |
| Normalization, units, similarity | `backend/resync/normalize.py`, `money.py` |
| Matching algorithm | `backend/resync/matching.py` |
| Discrepancy calculation, reasoning, ranking | `backend/resync/discrepancies.py` |
| Report and supplement PDFs, draft text | `backend/resync/report_pdf.py`, `supplement.py`, `pdf_common.py` |
| HTTP API and in-memory store | `backend/resync/api.py`, `store.py`, `compare.py` |
| Synthetic sample generator and demo script | `backend/scripts/*.py`, `samples/*` |
| Tests | `backend/tests/*`, `frontend/src/logic.test.ts` |
| Web UI | `frontend/src/*` |
| Documentation | `README.md`, `docs/*`, `samples/EXPECTED_RESULTS.md` |

**Verification performed during the session (automated, by the AI agent):**

* `pytest`: 93 backend tests passing (parsing, extraction errors, matching, gaps, sorting, duplicates,
  missing values, incompatible units, supplement totals, API).
* `vitest`: 5 frontend tests passing; `npm run build` (TypeScript strict) succeeds.
* Sample acceptance test: the hand-computed expected results in `samples/EXPECTED_RESULTS.md` match
  the program output exactly.
* Browser walkthrough of the built UI on localhost with the synthetic samples: upload, compare,
  search/filter, reasoning view, review-item validation, draft generation (server total $1,490.20),
  and stale-draft protection. Exports were checked with `scripts/demo_end_to_end.py` against the
  running server.
* Two defects were found and fixed during testing: (1) a same-item-code pair with unrelated
  descriptions (21% similar) was being confirmed, so the code-match formula was tightened;
  (2) the UI showed "changed from computed" for an empty amount field.

**Not verified:**

* No real insurer or contractor estimate PDFs were tested. Only the synthetic layout is known to work.
* No accuracy figures (precision/recall) on real-world documents exist. Do not quote any.
* No usability testing with contractors.

## Session 2: 2026-12-08: AI reading and AI considerations

**Request:** support real estimates (including scans) for an investor demo, and point out local
building code considerations. Team decisions: AI *flags* code points for the contractor to verify
(no section numbers it can't back up); real test files are redacted PDFs kept in the gitignored
`private_estimates/` folder.

**AI-generated:**

| Area | Files |
|---|---|
| Anthropic API client, errors | `backend/resync/ai/client.py` |
| AI line-item reading, code-side checks, cache | `backend/resync/ai/extract.py` |
| AI considerations + section-number/payment-claim filter | `backend/resync/ai/review.py` |
| Reading modes, API endpoints, report PDF notes | `compare.py`, `api.py`, `report_pdf.py`, `models.py` |
| `.env` loader, estimate check script | `backend/resync/envfile.py`, `backend/scripts/check_estimate.py` |
| UI: mode picker, privacy note, AI badges, review panel, "Add to my note" | `frontend/src/*` |
| Tests | `backend/tests/test_ai.py`, `frontend/src/logic.test.ts` |

**Verification performed (automated, by the AI agent):**

* `pytest`: 125 tests passing. The model call is replaced by fakes; a fixture blocks any real API client
  during tests.
* `vitest`: 6 tests passing; `npm run build` succeeds.
* Browser walkthrough with a fake model server: AI reading of image-only PDFs, "Read by AI" badges,
  hard-to-read flags, AI review panel, per-row notes, removal of a section number, a dropped
  "insurer must pay" note, and "Add to my note" in the supplement step. One wording defect found
  (awkward text left after removing a parenthesized section number) and fixed.

**Not verified:**

* **No live call to the Anthropic API has been made** (no key was available in the session). Reading
  accuracy, latency and cost on real estimates are unknown until the team runs
  `scripts/check_estimate.py` on the redacted PDFs.
* The quality of AI code considerations has not been reviewed by anyone with code expertise.

## Human review and testing (team to complete)

| Date | Team member | What was reviewed or tested | Result / changes |
|---|---|---|---|
| | | | |
