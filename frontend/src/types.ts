// Mirrors the JSON returned by the FastAPI backend. Money values are strings
// with 2 decimals (e.g. "1436.20") so no floating point is involved in transport.

export type Category =
  | "contractor_higher"
  | "adjuster_higher"
  | "needs_review"
  | "possible_duplicate"
  | "no_difference";

export interface LineItem {
  id: string;
  source: "contractor" | "adjuster";
  page: number;
  line_number: string | null;
  code: string | null;
  description: string;
  quantity: string | null;
  unit: string | null;
  unit_price: string | null;
  total: string | null;
  effective_total: string | null;
  total_is_derived: boolean;
  room: string | null;
  raw_text: string;
  notes: string[];
}

export interface Candidate {
  item: LineItem;
  score: number;
  units_compatible: boolean;
}

export interface Row {
  id: string;
  category: Category;
  discrepancy_types: string[];
  contractor: LineItem | null;
  adjuster: LineItem | null;
  gap: string | null;
  match_status: "confirmed" | "uncertain" | "unmatched";
  match_method: string | null;
  match_score: number | null;
  reasoning: string[];
  candidates: Candidate[];
  rank: number | null;
  room: string | null;
  indicative_difference: string | null;
}

export interface DocumentInfo {
  source: "contractor" | "adjuster";
  label: string;
  page_count: number;
  item_count: number;
  items_total: string;
  stated_total: string | null;
  stated_total_matches: boolean | null;
  unparsed_lines: { page: number; text: string }[];
  warnings: string[];
  method: "standard" | "ai";
}

export interface Summary {
  contractor_total: string;
  adjuster_total: string;
  net_difference: string;
  contractor_higher_total: string;
  adjuster_higher_total: string;
  confirmed_net_gap: string;
  needs_review_contractor_amount: string;
  needs_review_adjuster_amount: string;
  duplicate_contractor_amount: string;
  duplicate_adjuster_amount: string;
  counts: Record<Category, number>;
}

export interface Comparison {
  comparison_id: string;
  created_at: string;
  documents: { contractor: DocumentInfo; adjuster: DocumentInfo };
  summary: Summary;
  rows: Row[];
  ai_review: AIReview | null;
}

export type ReadingMode = "auto" | "standard" | "ai";

export interface Health {
  status: string;
  version: string;
  ai_available: boolean;
  ai_model: string | null;
}

export interface AINote {
  row_id: string;
  kind: "code_consideration" | "documentation" | "scope_check";
  text: string;
  verify_with: string;
}

export interface AIReview {
  location: string;
  model: string;
  summary: string;
  notes: AINote[];
  section_references_removed: number;
  notes_dropped: number;
  disclaimer: string;
}

export interface SelectionState {
  selected: boolean;
  amount: string;
  note: string;
  reviewed: boolean;
}

export interface DraftItem {
  row_id: string;
  title: string;
  room: string | null;
  computed_gap: string | null;
  requested_amount: string;
  adjusted_by_contractor: boolean;
  note: string;
}

export interface Draft {
  items: DraftItem[];
  total: string;
  item_count: number;
  text: string;
  warnings: string[];
}

export type ClaimInfo = Record<
  | "carrier"
  | "claim_number"
  | "insured_name"
  | "property_address"
  | "date_of_loss"
  | "contractor_company"
  | "contractor_contact",
  string
>;
