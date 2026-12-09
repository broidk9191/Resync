import { describe, expect, it } from "vitest";
import { initialSelections, liveTotalCents } from "./components/SupplementStep";
import { validateFile } from "./components/UploadStep";
import { filterRows } from "./filter";
import { formatCents, toCents, validAmount } from "./money";
import type { Category, Row } from "./types";

const ALL = new Set<Category>(["contractor_higher", "adjuster_higher", "needs_review", "possible_duplicate", "no_difference"]);

function row(id: string, category: Category, desc: string, gap: string | null): Row {
  return {
    id,
    category,
    discrepancy_types: [],
    contractor: {
      id: "C" + id, source: "contractor", page: 1, line_number: "1", code: null, description: desc,
      quantity: "1.00", unit: "EA", unit_price: gap, total: gap, effective_total: gap, total_is_derived: false,
      room: "Kitchen", raw_text: desc, notes: [],
    },
    adjuster: null, gap, match_status: "unmatched", match_method: null, match_score: null, reasoning: [],
    candidates: [], rank: null, room: "Kitchen", indicative_difference: null,
  };
}

describe("money", () => {
  it("converts to cents without float error", () => {
    expect(toCents("0.10")! + toCents("0.20")!).toBe(30);
    expect(toCents("1,432.20")).toBe(143220);
    expect(toCents("-8.4")).toBe(-840);
    expect(toCents("abc")).toBeNull();
    expect(formatCents(143620, true)).toBe("+$1,436.20");
    expect(formatCents(-9640)).toBe("-$96.40");
  });
  it("validates requested amounts", () => {
    expect(validAmount("")).not.toBeNull();
    expect(validAmount("0")).not.toBeNull();
    expect(validAmount("-5")).not.toBeNull();
    expect(validAmount("12.345")).not.toBeNull();
    expect(validAmount("12.34")).toBeNull();
  });
});

describe("supplement selection", () => {
  it("only selected rows with valid amounts count toward the live total", () => {
    const rows = [
      row("R1", "contractor_higher", "Cabinets", "399.00"),
      row("R2", "contractor_higher", "Dehumidifier", "170.00"),
      row("R3", "possible_duplicate", "Cabinets", null),
      row("R4", "adjuster_higher", "Mask", "-88.00"),
    ];
    const sel = initialSelections(rows);
    expect(Object.keys(sel)).toEqual(["R1", "R2"]); // duplicates / negative rows are not selectable
    expect(liveTotalCents(sel)).toBe(0); // nothing selected by default
    sel.R1.selected = true;
    expect(liveTotalCents(sel)).toBe(39900);
    sel.R2.selected = true;
    sel.R2.amount = "oops";
    expect(liveTotalCents(sel)).toBe(39900);
  });
});

describe("filterRows", () => {
  const rows = [row("R1", "contractor_higher", "Detach & reset base cabinets", "399.00"), row("R2", "no_difference", "Carpet pad", "0.00")];
  it("searches descriptions and respects category filters", () => {
    expect(filterRows(rows, "cabinets", ALL).map((r) => r.id)).toEqual(["R1"]);
    expect(filterRows(rows, "kitchen", ALL)).toHaveLength(2);
    expect(filterRows(rows, "", new Set<Category>(["no_difference"])).map((r) => r.id)).toEqual(["R2"]);
  });
});

describe("validateFile", () => {
  it("rejects non-PDF and empty files", () => {
    expect(validateFile(new File(["x"], "a.docx", { type: "application/msword" }))).toMatch(/PDF/);
    expect(validateFile(new File([], "a.pdf", { type: "application/pdf" }))).toMatch(/empty/);
    expect(validateFile(new File(["%PDF-"], "a.pdf", { type: "application/pdf" }))).toBeNull();
  });
});

describe("AI notes", () => {
  it("groups notes by row and appends suggestions once", async () => {
    const { aiNotesByRow, appendToNote } = await import("./labels");
    const grouped = aiNotesByRow({
      location: "",
      model: "m",
      summary: "",
      disclaimer: "",
      section_references_removed: 0,
      notes_dropped: 0,
      notes: [
        { row_id: "R1", kind: "documentation", text: "Photos.", verify_with: "records" },
        { row_id: "R1", kind: "scope_check", text: "Check qty.", verify_with: "records" },
      ],
    });
    expect(grouped.R1).toHaveLength(2);
    expect(aiNotesByRow(null)).toEqual({});
    expect(appendToNote("", "Photos.")).toBe("Photos.");
    expect(appendToNote("Mine", "Photos.")).toBe("Mine\nPhotos.");
    expect(appendToNote("Mine\nPhotos.", "Photos.")).toBe("Mine\nPhotos.");
    expect(appendToNote("x".repeat(1999), "Long note")).toHaveLength(2000);
  });
});
