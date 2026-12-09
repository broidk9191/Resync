import { useRef, useState } from "react";
import { fetchSample } from "../api";
import type { ReadingMode } from "../types";

const MODES: { value: ReadingMode; label: string; hint: string }[] = [
  {
    value: "auto",
    label: "Automatic",
    hint: "Standard parser first. AI reads an estimate only if it is scanned, in another layout, or its lines don't add up to the printed total.",
  },
  { value: "ai", label: "AI reading", hint: "AI reads both estimates (scans, any estimating software)." },
  { value: "standard", label: "Standard only", hint: "No AI. Text PDFs in the supported layout; nothing leaves this server." },
];

const MAX_MB = 15;

export function validateFile(file: File): string | null {
  const isPdf = file.type === "application/pdf" || file.name.toLowerCase().endsWith(".pdf");
  if (!isPdf) return "Please choose a PDF file (.pdf).";
  if (file.size === 0) return "This file is empty.";
  if (file.size > MAX_MB * 1024 * 1024) return `This file is larger than ${MAX_MB} MB.`;
  return null;
}

function DropZone(props: {
  label: string;
  hint: string;
  file: File | null;
  onFile: (f: File | null) => void;
}) {
  const input = useRef<HTMLInputElement>(null);
  const [error, setError] = useState<string | null>(null);
  const [over, setOver] = useState(false);

  const accept = (f: File | undefined) => {
    if (!f) return;
    const err = validateFile(f);
    setError(err);
    props.onFile(err ? null : f);
  };

  return (
    <div
      className={`dropzone ${over ? "dropzone-over" : ""} ${props.file ? "dropzone-filled" : ""}`}
      onDragOver={(e) => {
        e.preventDefault();
        setOver(true);
      }}
      onDragLeave={() => setOver(false)}
      onDrop={(e) => {
        e.preventDefault();
        setOver(false);
        accept(e.dataTransfer.files[0]);
      }}
    >
      <div className="dropzone-label">{props.label}</div>
      <div className="dropzone-hint">{props.hint}</div>
      {props.file ? (
        <div className="file-chip">
          <span className="file-icon" aria-hidden>
            PDF
          </span>
          <span className="file-name">{props.file.name}</span>
          <span className="file-size">{(props.file.size / 1024).toFixed(0)} KB</span>
          <button className="link-btn" onClick={() => props.onFile(null)}>
            Remove
          </button>
        </div>
      ) : (
        <button className="btn btn-secondary" onClick={() => input.current?.click()}>
          Choose PDF
        </button>
      )}
      <span className="dropzone-or">{props.file ? "" : "or drag and drop here"}</span>
      <input
        ref={input}
        type="file"
        accept="application/pdf,.pdf"
        hidden
        aria-label={`${props.label} PDF`}
        onChange={(e) => {
          accept(e.target.files?.[0]);
          e.target.value = "";
        }}
      />
      {error && (
        <div className="field-error" role="alert">
          {error}
        </div>
      )}
    </div>
  );
}

export function UploadStep(props: {
  contractor: File | null;
  adjuster: File | null;
  setContractor: (f: File | null) => void;
  setAdjuster: (f: File | null) => void;
  onCompare: () => void;
  error: string | null;
  aiAvailable: boolean;
  aiModel: string | null;
  mode: ReadingMode;
  setMode: (m: ReadingMode) => void;
}) {
  const [loadingSamples, setLoadingSamples] = useState(false);
  const [sampleError, setSampleError] = useState<string | null>(null);

  const loadSamples = async () => {
    setLoadingSamples(true);
    setSampleError(null);
    try {
      const [c, a] = await Promise.all([fetchSample("contractor"), fetchSample("adjuster")]);
      props.setContractor(c);
      props.setAdjuster(a);
    } catch (e) {
      setSampleError(e instanceof Error ? e.message : "Could not load the sample estimates.");
    } finally {
      setLoadingSamples(false);
    }
  };

  return (
    <section className="card">
      <h2>Upload the two estimates</h2>
      <p className="muted">
        Upload your own estimate and the insurance adjuster's estimate for the same claim. Resync compares them
        line by line and shows every difference with the original entries side by side.
      </p>
      <div className="dropzones">
        <DropZone
          label="Contractor Estimate"
          hint="Your company's repair estimate"
          file={props.contractor}
          onFile={props.setContractor}
        />
        <DropZone
          label="Adjuster Estimate"
          hint="The insurance company's estimate"
          file={props.adjuster}
          onFile={props.setAdjuster}
        />
      </div>
      <fieldset className="mode-picker">
        <legend>How should Resync read the estimates?</legend>
        {props.aiAvailable ? (
          <div className="mode-options">
            {MODES.map((m) => (
              <label key={m.value} className={`mode-option ${props.mode === m.value ? "mode-option-on" : ""}`}>
                <input
                  type="radio"
                  name="reading-mode"
                  value={m.value}
                  checked={props.mode === m.value}
                  onChange={() => props.setMode(m.value)}
                />
                <span>
                  <strong>{m.label}</strong>
                  <span className="muted small"> {m.hint}</span>
                </span>
              </label>
            ))}
          </div>
        ) : (
          <p className="muted small">
            AI reading is off on this server (no API key configured), so only text PDFs in the supported layout can
            be read. Scanned estimates need AI reading.
          </p>
        )}
        {props.aiAvailable && props.mode !== "standard" && (
          <p className="small privacy-note">
            When AI reading is used, that PDF is sent to Anthropic's API ({props.aiModel ?? "Claude"}) to be read.
            Upload redacted copies if the estimate contains information you are not allowed to share.
          </p>
        )}
      </fieldset>
      {props.error && (
        <div className="alert alert-error" role="alert">
          <strong>We couldn't compare these files.</strong> {props.error}
        </div>
      )}
      {sampleError && <div className="alert alert-error">{sampleError}</div>}
      <div className="actions">
        <button className="btn btn-ghost" onClick={loadSamples} disabled={loadingSamples}>
          {loadingSamples ? "Loading samples…" : "Use synthetic sample estimates"}
        </button>
        <button className="btn btn-primary" disabled={!props.contractor || !props.adjuster} onClick={props.onCompare}>
          Compare estimates →
        </button>
      </div>
      <details className="fineprint">
        <summary>Supported files and privacy</summary>
        <ul>
          <li>
            Text-based PDFs exported from estimating software, with one line item per row: description, quantity,
            unit, unit price and total (item codes and room headings are optional). See the README for the exact
            layout.
          </li>
          <li>
            Scanned or photographed PDFs, and other estimate layouts, need AI reading. AI reads the values; Resync
            re-checks every line's arithmetic and the printed totals in code and flags anything that doesn't add up.
          </li>
          <li>Maximum {MAX_MB} MB per file.</li>
          <li>
            Files are processed in memory on the Resync server and are not saved. Extracted line items are kept
            for up to one hour so you can download reports, then discarded. With AI reading, the PDF is also sent to
            Anthropic's API for that request.
          </li>
        </ul>
      </details>
    </section>
  );
}
