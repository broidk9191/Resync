import type { Category, Row } from "./types";

/** Case-insensitive search across descriptions, codes, rooms, raw text and discrepancy types. */
export function filterRows(rows: Row[], query: string, categories: Set<Category>): Row[] {
  const q = query.trim().toLowerCase();
  return rows.filter((r) => {
    if (!categories.has(r.category)) return false;
    if (!q) return true;
    const items = [r.contractor, r.adjuster, ...r.candidates.map((c) => c.item)].filter(Boolean);
    const haystack = [
      ...items.flatMap((i) => [i!.description, i!.code ?? "", i!.room ?? "", i!.raw_text]),
      ...r.discrepancy_types,
      r.id,
    ]
      .join(" ")
      .toLowerCase();
    return q.split(/\s+/).every((term) => haystack.includes(term));
  });
}
