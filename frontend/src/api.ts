import type { AIReview, ClaimInfo, Comparison, Draft, Health, ReadingMode, SelectionState } from "./types";

export class ApiError extends Error {
  code: string;
  constructor(code: string, message: string) {
    super(message);
    this.code = code;
  }
}

async function check(res: Response): Promise<Response> {
  if (res.ok) return res;
  let code = `http_${res.status}`;
  let message = `Request failed (${res.status}).`;
  try {
    const body = await res.json();
    const d = body?.detail;
    if (d && typeof d === "object" && "message" in d) {
      code = d.code ?? code;
      message = d.message;
    } else if (Array.isArray(d)) {
      message = "The request was incomplete. Please choose both PDF files.";
    }
  } catch {
    /* non-JSON error */
  }
  throw new ApiError(code, message);
}

export async function fetchHealth(): Promise<Health | null> {
  try {
    const res = await fetch("/api/health");
    return res.ok ? res.json() : null;
  } catch {
    return null;
  }
}

export async function compareEstimates(
  contractor: File,
  adjuster: File,
  mode: ReadingMode = "auto",
): Promise<Comparison> {
  const form = new FormData();
  form.append("contractor_pdf", contractor);
  form.append("adjuster_pdf", adjuster);
  form.append("mode", mode);
  let res: Response;
  try {
    res = await fetch("/api/compare", { method: "POST", body: form });
  } catch {
    throw new ApiError("network", "Could not reach the Resync server. Is the backend running?");
  }
  return (await check(res)).json();
}

export async function requestAIReview(comparisonId: string, location: string): Promise<AIReview> {
  let res: Response;
  try {
    res = await fetch(`/api/comparisons/${comparisonId}/ai-review`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ location }),
    });
  } catch {
    throw new ApiError("network", "Could not reach the Resync server. Is the backend running?");
  }
  return (await check(res)).json();
}

export async function fetchSample(which: "contractor" | "adjuster"): Promise<File> {
  const res = await check(await fetch(`/api/samples/${which}`));
  const blob = await res.blob();
  return new File([blob], `sample_${which}_estimate.pdf`, { type: "application/pdf" });
}

export function selectionPayload(selections: Record<string, SelectionState>) {
  return Object.entries(selections)
    .filter(([, s]) => s.selected)
    .map(([row_id, s]) => ({ row_id, requested_amount: s.amount, note: s.note, reviewed: s.reviewed }));
}

export async function generateDraft(
  comparisonId: string,
  selections: Record<string, SelectionState>,
  claimInfo: ClaimInfo,
  text?: string,
): Promise<Draft> {
  const res = await fetch(`/api/comparisons/${comparisonId}/supplement`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ selections: selectionPayload(selections), claim_info: claimInfo, text: text ?? null }),
  });
  return (await check(res)).json();
}

function saveBlob(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export async function downloadReport(comparisonId: string) {
  const res = await check(await fetch(`/api/comparisons/${comparisonId}/report.pdf`));
  saveBlob(await res.blob(), "resync-comparison-report.pdf");
}

export async function downloadSupplement(
  comparisonId: string,
  format: "pdf" | "txt",
  selections: Record<string, SelectionState>,
  claimInfo: ClaimInfo,
  text: string,
) {
  const res = await fetch(`/api/comparisons/${comparisonId}/supplement.${format}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ selections: selectionPayload(selections), claim_info: claimInfo, text }),
  });
  saveBlob(await (await check(res)).blob(), `resync-supplement-draft.${format}`);
}
