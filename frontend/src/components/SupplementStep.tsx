import { useMemo, useState } from "react";
import { downloadSupplement, generateDraft, selectionPayload } from "../api";
import { AI_KIND_LABELS, TYPE_LABELS, aiNotesByRow, appendToNote } from "../labels";
import { formatCents, toCents, usd, validAmount } from "../money";
import type { ClaimInfo, Comparison, Draft, Row, SelectionState } from "../types";

export const SELECTABLE = new Set(["contractor_higher", "needs_review"]);

export function initialSelections(rows: Row[]): Record<string, SelectionState> {
  const out: Record<string, SelectionState> = {};
  for (const r of rows) {
    if (!SELECTABLE.has(r.category) || !r.contractor) continue;
    out[r.id] = { selected: false, amount: r.gap ?? "", note: "", reviewed: false };
  }
  return out;
}

/** Live total of selected rows with valid amounts (display only; the server recomputes). */
export function liveTotalCents(sel: Record<string, SelectionState>): number {
  return Object.values(sel)
    .filter((s) => s.selected && validAmount(s.amount) == null)
    .reduce((acc, s) => acc + (toCents(s.amount) ?? 0), 0);
}

const CLAIM_FIELDS: { key: keyof ClaimInfo; label: string; placeholder: string }[] = [
  { key: "carrier", label: "Insurance carrier", placeholder: "Carrier name" },
  { key: "claim_number", label: "Claim number", placeholder: "e.g. 12-3456-789" },
  { key: "insured_name", label: "Insured", placeholder: "Policyholder name" },
  { key: "property_address", label: "Property address", placeholder: "Street, city" },
  { key: "date_of_loss", label: "Date of loss", placeholder: "MM/DD/YYYY" },
  { key: "contractor_company", label: "Your company", placeholder: "Company name" },
  { key: "contractor_contact", label: "Signature / contact", placeholder: "Name, title, phone, email" },
];

export function SupplementStep(props: {
  data: Comparison;
  selections: Record<string, SelectionState>;
  setSelections: (s: Record<string, SelectionState>) => void;
  claimInfo: ClaimInfo;
  setClaimInfo: (c: ClaimInfo) => void;
  onBack: () => void;
}) {
  const { data, selections, setSelections, claimInfo, setClaimInfo } = props;
  const rows = data.rows.filter((r) => selections[r.id]);
  const aiNotes = useMemo(() => aiNotesByRow(data.ai_review), [data.ai_review]);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [text, setText] = useState("");
  const [draftKey, setDraftKey] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [showErrors, setShowErrors] = useState(false);

  const currentKey = JSON.stringify([selectionPayload(selections), claimInfo]);
  const stale = draft != null && draftKey !== currentKey;
  const total = liveTotalCents(selections);
  const selectedCount = Object.values(selections).filter((s) => s.selected).length;

  const problems = useMemo(() => {
    const p: Record<string, string> = {};
    for (const [id, s] of Object.entries(selections)) {
      if (!s.selected) continue;
      const amountErr = validAmount(s.amount);
      if (amountErr) p[id] = amountErr;
      else if (data.rows.find((r) => r.id === id)?.category === "needs_review" && !s.reviewed)
        p[id] = "Confirm you reviewed this match";
    }
    return p;
  }, [selections, data.rows]);

  const update = (id: string, patch: Partial<SelectionState>) =>
    setSelections({ ...selections, [id]: { ...selections[id], ...patch } });

  const selectAllConfirmed = () => {
    const next = { ...selections };
    for (const r of rows) if (r.category === "contractor_higher") next[r.id] = { ...next[r.id], selected: true };
    setSelections(next);
  };
  const clearAll = () => {
    const next = { ...selections };
    for (const id of Object.keys(next)) next[id] = { ...next[id], selected: false };
    setSelections(next);
  };

  const generate = async () => {
    setShowErrors(true);
    setError(null);
    if (selectedCount === 0) return setError("Select at least one discrepancy to include.");
    if (Object.keys(problems).length) return setError("Fix the highlighted items before generating the draft.");
    setBusy("generate");
    try {
      const d = await generateDraft(data.comparison_id, selections, claimInfo);
      setDraft(d);
      setText(d.text);
      setDraftKey(currentKey);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not generate the draft.");
    } finally {
      setBusy(null);
    }
  };

  const recheck = async () => {
    setBusy("check");
    setError(null);
    try {
      const d = await generateDraft(data.comparison_id, selections, claimInfo, text);
      setDraft(d);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Check failed.");
    } finally {
      setBusy(null);
    }
  };

  const download = async (format: "pdf" | "txt") => {
    setBusy(format);
    setError(null);
    try {
      await downloadSupplement(data.comparison_id, format, selections, claimInfo, text);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Download failed.");
    } finally {
      setBusy(null);
    }
  };

  return (
    <>
      <div className="alert alert-info">
        Choose the differences you want to request, correct amounts if needed, and add your supporting notes. Resync
        does not send anything to the insurer: you review the draft and submit it through your usual channel.
        Requested amounts are not approved payments.
      </div>
      <div className="supplement-layout">
        <section className="card">
          <div className="section-head">
            <h3>1. Select and review items</h3>
            <div>
              <button className="link-btn" onClick={selectAllConfirmed}>
                Select all confirmed
              </button>{" "}
              ·{" "}
              <button className="link-btn" onClick={clearAll}>
                Clear
              </button>
            </div>
          </div>
          <ul className="pick-list">
            {rows.map((r) => {
              const s = selections[r.id];
              const review = r.category === "needs_review";
              const err = showErrors ? problems[r.id] : undefined;
              const computed = r.gap ?? r.indicative_difference;
              const changed =
                s.selected && computed != null && validAmount(s.amount) == null && toCents(s.amount) !== toCents(computed);
              return (
                <li key={r.id} className={`pick ${s.selected ? "pick-on" : ""} ${review ? "pick-review" : ""}`}>
                  <label className="pick-main">
                    <input
                      type="checkbox"
                      checked={s.selected}
                      onChange={(e) => update(r.id, { selected: e.target.checked })}
                    />
                    <span>
                      <span className="pick-title">{r.contractor!.description}</span>
                      <span className="pick-meta">
                        {r.room && <>{r.room} · </>}
                        {r.discrepancy_types.map((t) => TYPE_LABELS[t] ?? t).join(", ")} ·{" "}
                        {r.gap != null ? (
                          <>computed gap {usd(r.gap, true)}</>
                        ) : (
                          <>unconfirmed difference {usd(r.indicative_difference, true)}</>
                        )}
                      </span>
                    </span>
                  </label>
                  {s.selected && (
                    <div className="pick-fields">
                      {review && (
                        <label className="checkline">
                          <input
                            type="checkbox"
                            checked={s.reviewed}
                            onChange={(e) => update(r.id, { reviewed: e.target.checked })}
                          />
                          I compared the original entries and confirm this item should be requested
                        </label>
                      )}
                      <label className="field">
                        <span>Requested amount ($)</span>
                        <input
                          inputMode="decimal"
                          value={s.amount}
                          placeholder={review ? "Enter after review" : ""}
                          onChange={(e) => update(r.id, { amount: e.target.value })}
                          aria-invalid={!!err}
                        />
                      </label>
                      {changed && <div className="hint">Changed from computed {usd(computed, true)}</div>}
                      <label className="field">
                        <span>Supporting note (optional)</span>
                        <textarea
                          rows={2}
                          value={s.note}
                          maxLength={2000}
                          placeholder="e.g. photos 4-7 show cabinet removal; measured 14 LF on site"
                          onChange={(e) => update(r.id, { note: e.target.value })}
                        />
                      </label>
                      {(aiNotes[r.id] ?? []).map((n, i) => (
                        <div key={i} className="ai-suggestion small">
                          <span className="badge badge-ai">AI · verify</span> <strong>{AI_KIND_LABELS[n.kind]}:</strong>{" "}
                          {n.text} <span className="muted">Verify with: {n.verify_with}.</span>{" "}
                          <button
                            className="link-btn"
                            onClick={() => update(r.id, { note: appendToNote(s.note, n.text) })}
                            disabled={s.note.includes(n.text.trim())}
                          >
                            {s.note.includes(n.text.trim()) ? "Added" : "Add to my note"}
                          </button>
                        </div>
                      ))}
                      {err && <div className="field-error">{err}</div>}
                    </div>
                  )}
                </li>
              );
            })}
          </ul>
          <div className="total-bar">
            <span>
              {selectedCount} selected · proposed supplement total
            </span>
            <strong>{formatCents(total)}</strong>
          </div>

          <h3>2. Claim details (optional)</h3>
          <div className="claim-grid">
            {CLAIM_FIELDS.map((f) => (
              <label key={f.key} className="field">
                <span>{f.label}</span>
                <input
                  value={claimInfo[f.key]}
                  placeholder={f.placeholder}
                  maxLength={300}
                  onChange={(e) => setClaimInfo({ ...claimInfo, [f.key]: e.target.value })}
                />
              </label>
            ))}
          </div>
          {error && (
            <div className="alert alert-error" role="alert">
              {error}
            </div>
          )}
          <div className="actions">
            <button className="btn btn-ghost" onClick={props.onBack}>
              ← Back to report
            </button>
            <button className="btn btn-primary" onClick={generate} disabled={busy != null}>
              {busy === "generate" ? "Generating…" : draft ? "Regenerate draft" : "Generate draft"}
            </button>
          </div>
        </section>

        <section className="card draft-card">
          <h3>3. Edit the draft</h3>
          {!draft ? (
            <p className="muted">Select items and click “Generate draft”. The draft appears here for editing.</p>
          ) : (
            <>
              {stale && (
                <div className="alert alert-warn">
                  Your selections or claim details changed. Regenerate the draft (this replaces your text edits) before
                  downloading.
                </div>
              )}
              <div className="draft-total">
                Server-verified total: <strong>{usd(draft.total)}</strong> for {draft.item_count} item(s)
              </div>
              {draft.warnings.map((w, i) => (
                <div key={i} className="alert alert-warn small">
                  {w}
                </div>
              ))}
              <textarea
                className="draft-text"
                value={text}
                onChange={(e) => setText(e.target.value)}
                aria-label="Supplement draft text"
                spellCheck
              />
              <p className="muted small">
                Downloads include your edited text plus an itemized summary that Resync calculates from the selected
                items.
              </p>
              <div className="actions">
                <button className="btn btn-ghost" onClick={recheck} disabled={busy != null || stale}>
                  {busy === "check" ? "Checking…" : "Check edits"}
                </button>
                <button className="btn btn-secondary" onClick={() => download("txt")} disabled={busy != null || stale}>
                  {busy === "txt" ? "Preparing…" : "Download .txt"}
                </button>
                <button className="btn btn-primary" onClick={() => download("pdf")} disabled={busy != null || stale}>
                  {busy === "pdf" ? "Preparing…" : "Download PDF"}
                </button>
              </div>
            </>
          )}
        </section>
      </div>
    </>
  );
}
