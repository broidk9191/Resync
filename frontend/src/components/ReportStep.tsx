import { Fragment, useMemo, useState } from "react";
import { downloadReport, requestAIReview } from "../api";
import { filterRows } from "../filter";
import { AI_KIND_LABELS, CATEGORIES, TYPE_LABELS, aiNotesByRow } from "../labels";
import { usd } from "../money";
import type { AINote, AIReview, Category, Comparison, DocumentInfo, LineItem, Row } from "../types";

function AINoteList({ notes }: { notes: AINote[] }) {
  return (
    <ul className="ai-notes">
      {notes.map((n, i) => (
        <li key={i}>
          <span className="badge badge-ai">AI · verify</span> <strong>{AI_KIND_LABELS[n.kind]}:</strong> {n.text}{" "}
          <span className="muted">Verify with: {n.verify_with}.</span>
        </li>
      ))}
    </ul>
  );
}

function Entry({ item, empty }: { item: LineItem | null; empty: string }) {
  if (!item) return <span className="entry-empty">{empty}</span>;
  return (
    <div className="entry">
      <div className="entry-desc">{item.description}</div>
      <div className="entry-meta">
        {item.code && <span className="code">{item.code}</span>}
        {item.line_number ? `Line ${item.line_number}` : item.id} · p.{item.page}
        {item.room && <> · {item.room}</>}
      </div>
      <div className="entry-qty">
        {item.quantity ?? <em>qty not listed</em>} {item.unit ?? ""} ×{" "}
        {item.unit_price != null ? usd(item.unit_price) : <em>price not listed</em>}
      </div>
    </div>
  );
}

function amountOf(item: LineItem | null) {
  if (!item) return "—";
  if (item.effective_total == null) return "not listed";
  return usd(item.effective_total) + (item.total_is_derived ? "*" : "");
}

function GapCell({ row }: { row: Row }) {
  if (row.gap != null) {
    const cls = row.gap.startsWith("-") ? "neg" : row.gap === "0.00" ? "zero" : "pos";
    return <span className={`gap gap-${cls}`}>{usd(row.gap, true)}</span>;
  }
  if (row.indicative_difference != null) {
    return (
      <span className="gap gap-unconfirmed" title="Unconfirmed: not included in any total">
        {usd(row.indicative_difference, true)}
        <small>unconfirmed</small>
      </span>
    );
  }
  return <span className="gap gap-unconfirmed">n/a</span>;
}

function RowView({ row, aiNotes }: { row: Row; aiNotes: AINote[] }) {
  const [open, setOpen] = useState(false);
  const adjusterCell =
    row.adjuster || row.candidates.length === 0 ? (
      <Entry item={row.adjuster} empty={row.contractor ? "Not in adjuster estimate" : "—"} />
    ) : (
      <div className="candidates">
        <div className="candidates-title">
          {row.candidates.length > 1 ? `${row.candidates.length} possible matches` : "Possible match"}
        </div>
        {row.candidates.map((c) => (
          <div key={c.item.id} className="candidate">
            <Entry item={c.item} empty="" />
            <div className="candidate-meta">
              {amountOf(c.item)} · {Math.round(c.score * 100)}% similar
              {!c.units_compatible && <span className="badge badge-warn">units differ</span>}
            </div>
          </div>
        ))}
      </div>
    );
  return (
    <Fragment>
      <tr className={`row row-${row.category}`}>
        <td className="col-rank">{row.rank ?? <span className="muted">{row.id}</span>}</td>
        <td>
          <Entry item={row.contractor} empty="Not in contractor estimate" />
        </td>
        <td>{adjusterCell}</td>
        <td>
          {row.discrepancy_types.map((t) => (
            <span key={t} className={`badge badge-${t}`}>
              {TYPE_LABELS[t] ?? t}
            </span>
          ))}
        </td>
        <td className="num">{amountOf(row.contractor)}</td>
        <td className="num">
          {row.candidates.length > 0 && !row.adjuster
            ? row.candidates.length > 1
              ? "see matches"
              : amountOf(row.candidates[0].item)
            : amountOf(row.adjuster)}
        </td>
        <td className="num">
          <GapCell row={row} />
        </td>
        <td>
          <button className="link-btn" aria-expanded={open} onClick={() => setOpen(!open)}>
            {open ? "Hide" : "Why?"}
          </button>
          {aiNotes.length > 0 && (
            <span className="badge badge-ai" title="AI suggestions to verify">
              AI {aiNotes.length}
            </span>
          )}
        </td>
      </tr>
      {open && (
        <tr className="row-detail">
          <td />
          <td colSpan={7}>
            <ul className="reasoning">
              {row.reasoning.map((r, i) => (
                <li key={i}>{r}</li>
              ))}
            </ul>
            {aiNotes.length > 0 && <AINoteList notes={aiNotes} />}
            <div className="raw">
              {[row.contractor, row.adjuster, ...row.candidates.map((c) => c.item)]
                .filter((x): x is LineItem => !!x)
                .map((i) => (
                  <div key={i.id}>
                    <span className="raw-label">
                      {i.source === "contractor" ? "Contractor" : "Adjuster"} p.{i.page} original text:
                    </span>{" "}
                    <code>{i.raw_text}</code>
                  </div>
                ))}
            </div>
          </td>
        </tr>
      )}
    </Fragment>
  );
}

function DocCheck({ doc }: { doc: DocumentInfo }) {
  const ok = doc.stated_total_matches;
  return (
    <div className="doccheck">
      <div className="doccheck-title">
        {doc.label}
        {doc.method === "ai" ? (
          <span className="badge badge-ai">Read by AI (Claude)</span>
        ) : (
          <span className="badge badge-muted">Standard parser</span>
        )}
        <span className={`badge ${ok ? "badge-ok" : ok === false ? "badge-warn" : "badge-muted"}`}>
          {ok ? "Totals reconcile" : ok === false ? "Total mismatch" : "Not cross-checked"}
        </span>
      </div>
      <div className="muted small">
        {doc.page_count} pages · {doc.item_count} line items read · {usd(doc.items_total)}
        {doc.stated_total != null && <> · stated total {usd(doc.stated_total)}</>}
      </div>
      {doc.warnings.map((w, i) => (
        <div key={i} className="alert alert-warn small">
          {w}
        </div>
      ))}
      {doc.unparsed_lines.length > 0 && (
        <details className="small">
          <summary>{doc.unparsed_lines.length} lines not read as line items (headers, notes, etc.)</summary>
          <ul className="unparsed">
            {doc.unparsed_lines.map((u, i) => (
              <li key={i}>
                <span className="muted">p.{u.page}</span> {u.text}
              </li>
            ))}
          </ul>
        </details>
      )}
    </div>
  );
}

function AIReviewPanel({
  data,
  onReview,
}: {
  data: Comparison;
  onReview: (r: AIReview) => void;
}) {
  const [location, setLocation] = useState(data.ai_review?.location ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const review = data.ai_review;
  const rowsWithNotes = new Set(review?.notes.map((n) => n.row_id)).size;

  const run = async () => {
    setBusy(true);
    setError(null);
    try {
      onReview(await requestAIReview(data.comparison_id, location));
    } catch (e) {
      setError(e instanceof Error ? e.message : "AI review failed.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="card ai-panel">
      <div className="section-head">
        <h3>
          AI considerations to verify <span className="badge badge-ai">AI</span>
        </h3>
      </div>
      <p className="muted small">
        AI points out where a local building code requirement may apply, what documentation would support a line, and
        possible problems in your own estimate. These are suggestions, not code determinations: no code section
        numbers are given, and every point must be verified (for example with the local building department) before
        you use it. Only line items and the location you enter are sent; no names, claim numbers or addresses.
      </p>
      <div className="ai-form">
        <label className="field">
          <span>Property location (city, county, state; no street address)</span>
          <input
            value={location}
            maxLength={120}
            placeholder="e.g. Riverside, Riverside County, CA"
            onChange={(e) => setLocation(e.target.value)}
          />
        </label>
        <button className="btn btn-secondary" onClick={run} disabled={busy}>
          {busy ? "AI is reviewing… (up to a minute)" : review ? "Run AI review again" : "Run AI review"}
        </button>
      </div>
      {error && <div className="alert alert-error">{error}</div>}
      {review && (
        <div className="ai-result">
          <p>{review.summary}</p>
          <p className="muted small">
            {review.notes.length} suggestion{review.notes.length === 1 ? "" : "s"} on {rowsWithNotes} line
            {rowsWithNotes === 1 ? "" : "s"}. Open "Why?" on a row marked <span className="badge badge-ai">AI</span> to
            see them.
            {review.section_references_removed > 0 &&
              ` ${review.section_references_removed} code section reference(s) were removed because they could not be verified.`}
          </p>
          <p className="muted small">{review.disclaimer}</p>
        </div>
      )}
    </section>
  );
}

export function ReportStep({
  data,
  aiAvailable,
  onAIReview,
  onNext,
  onRestart,
}: {
  data: Comparison;
  aiAvailable: boolean;
  onAIReview: (r: AIReview) => void;
  onNext: () => void;
  onRestart: () => void;
}) {
  const s = data.summary;
  const aiNotes = useMemo(() => aiNotesByRow(data.ai_review), [data.ai_review]);
  const [query, setQuery] = useState("");
  const [cats, setCats] = useState<Set<Category>>(new Set(CATEGORIES.map((c) => c.key)));
  const [downloading, setDownloading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const visible = useMemo(() => filterRows(data.rows, query, cats), [data.rows, query, cats]);

  const toggle = (k: Category) => {
    const next = new Set(cats);
    if (next.has(k)) next.delete(k);
    else next.add(k);
    setCats(next);
  };

  const download = async () => {
    setDownloading(true);
    setError(null);
    try {
      await downloadReport(data.comparison_id);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Download failed.");
    } finally {
      setDownloading(false);
    }
  };

  return (
    <>
      <section className="summary-grid">
        <div className="stat">
          <div className="stat-label">Contractor estimate</div>
          <div className="stat-value">{usd(s.contractor_total)}</div>
        </div>
        <div className="stat">
          <div className="stat-label">Adjuster estimate</div>
          <div className="stat-value">{usd(s.adjuster_total)}</div>
        </div>
        <div className="stat">
          <div className="stat-label">Net difference</div>
          <div className="stat-value">{usd(s.net_difference, true)}</div>
        </div>
        <div className="stat stat-pos">
          <div className="stat-label">Contractor higher · {s.counts.contractor_higher} items</div>
          <div className="stat-value">{usd(s.contractor_higher_total, true)}</div>
        </div>
        <div className="stat stat-neg">
          <div className="stat-label">Adjuster higher · {s.counts.adjuster_higher} items</div>
          <div className="stat-value">{usd(s.adjuster_higher_total, true)}</div>
        </div>
        <div className="stat stat-review">
          <div className="stat-label">Needs review · {s.counts.needs_review} items</div>
          <div className="stat-value">{usd(s.needs_review_contractor_amount)}</div>
          <div className="stat-sub">contractor amount, unconfirmed</div>
        </div>
      </section>
      <p className="muted small disclaimer">
        Gap = contractor amount − adjuster amount. A difference is not proof that more payment is owed and is not an
        approved amount. Duplicates ({s.counts.possible_duplicate}) and items needing review are excluded from the
        confirmed totals.
      </p>

      <section className="card">
        <h3>Extraction check</h3>
        <div className="doccheck-grid">
          <DocCheck doc={data.documents.contractor} />
          <DocCheck doc={data.documents.adjuster} />
        </div>
      </section>

      {aiAvailable && <AIReviewPanel data={data} onReview={onAIReview} />}

      <section className="card">
        <div className="toolbar">
          <input
            className="search"
            type="search"
            placeholder="Search items, codes, rooms…"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            aria-label="Search discrepancies"
          />
          <div className="chips" role="group" aria-label="Filter by category">
            {CATEGORIES.map((c) => (
              <button
                key={c.key}
                className={`chip chip-${c.key} ${cats.has(c.key) ? "chip-on" : ""}`}
                aria-pressed={cats.has(c.key)}
                onClick={() => toggle(c.key)}
              >
                {c.title} ({s.counts[c.key]})
              </button>
            ))}
          </div>
        </div>
        {error && <div className="alert alert-error">{error}</div>}
        {CATEGORIES.map((c) => {
          const rows = visible.filter((r) => r.category === c.key);
          if (!rows.length) return null;
          return (
            <div key={c.key} className="section">
              <h3>
                {c.title} <span className="muted">({rows.length})</span>
              </h3>
              <p className="muted small">{c.blurb}</p>
              <div className="table-wrap">
                <table className="rows">
                  <thead>
                    <tr>
                      <th>#</th>
                      <th>Contractor entry</th>
                      <th>Adjuster entry</th>
                      <th>Type</th>
                      <th className="num">Contractor</th>
                      <th className="num">Adjuster</th>
                      <th className="num">Gap</th>
                      <th />
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map((r) => (
                      <RowView key={r.id} row={r} aiNotes={aiNotes[r.id] ?? []} />
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          );
        })}
        {visible.length === 0 && <p className="muted">No rows match the current search and filters.</p>}
        <p className="muted small">* Total computed from quantity × unit price (not printed on the estimate).</p>
      </section>

      <div className="actions sticky-actions">
        <button className="btn btn-ghost" onClick={onRestart}>
          ← New comparison
        </button>
        <button className="btn btn-secondary" onClick={download} disabled={downloading}>
          {downloading ? "Preparing PDF…" : "Download comparison report (PDF)"}
        </button>
        <button className="btn btn-primary" onClick={onNext}>
          Prepare supplement →
        </button>
      </div>
    </>
  );
}
