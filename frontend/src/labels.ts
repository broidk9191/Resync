import type { AINote, AIReview, Category } from "./types";

export const AI_KIND_LABELS: Record<AINote["kind"], string> = {
  code_consideration: "Possible code consideration",
  documentation: "Documentation",
  scope_check: "Scope check",
};

export function aiNotesByRow(review: AIReview | null | undefined): Record<string, AINote[]> {
  const out: Record<string, AINote[]> = {};
  for (const n of review?.notes ?? []) (out[n.row_id] ??= []).push(n);
  return out;
}

/** Append an AI suggestion to the contractor's note without duplicating it; respects the 2000-char limit. */
export function appendToNote(note: string, addition: string, max = 2000): string {
  const add = addition.trim();
  if (!add || note.includes(add)) return note;
  const joined = note.trim() ? `${note.trim()}
${add}` : add;
  return joined.slice(0, max);
}

export const TYPE_LABELS: Record<string, string> = {
  missing_from_adjuster: "Missing from adjuster",
  missing_from_contractor: "Not in contractor estimate",
  quantity_difference: "Quantity",
  unit_price_difference: "Unit price",
  total_difference: "Line total",
  ambiguous_match: "Ambiguous match",
  incompatible_units: "Incompatible units",
  uncertain_match: "Uncertain match",
  insufficient_data: "Insufficient data",
  possible_duplicate: "Possible duplicate",
  none: "No difference",
};

export const CATEGORIES: { key: Category; title: string; blurb: string }[] = [
  {
    key: "contractor_higher",
    title: "Contractor estimate higher",
    blurb: "Confirmed differences, ranked by dollar gap (largest first).",
  },
  {
    key: "adjuster_higher",
    title: "Adjuster estimate higher",
    blurb: "Negative differences, shown separately. Includes items only in the adjuster estimate.",
  },
  {
    key: "needs_review",
    title: "Needs review",
    blurb: "Uncertain, ambiguous or unit-incompatible matches. Not counted in any gap total until you review them.",
  },
  {
    key: "possible_duplicate",
    title: "Possible duplicates",
    blurb: "Identical repeated entries within one estimate. Excluded so work is not counted twice.",
  },
  { key: "no_difference", title: "Matched, no difference", blurb: "Equivalent entries with equal totals." },
];
