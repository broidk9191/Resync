// Money helpers. Values are handled as integer cents to avoid float errors.
// The server recomputes every exported total; these are for live display only.

export function toCents(value: string | null | undefined): number | null {
  if (value == null) return null;
  const s = value.replace(/[$,\s]/g, "");
  if (!/^-?\d+(\.\d{1,2})?$/.test(s)) return null;
  const neg = s.startsWith("-");
  const [whole, frac = ""] = s.replace("-", "").split(".");
  const cents = Number(whole) * 100 + Number((frac + "00").slice(0, 2));
  return neg ? -cents : cents;
}

export function formatCents(cents: number, signed = false): string {
  const sign = cents < 0 ? "-" : signed && cents > 0 ? "+" : "";
  const abs = Math.abs(cents);
  const dollars = Math.floor(abs / 100).toLocaleString("en-US");
  return `${sign}$${dollars}.${String(abs % 100).padStart(2, "0")}`;
}

export function usd(value: string | null | undefined, signed = false): string {
  const c = toCents(value ?? null);
  return c == null ? "—" : formatCents(c, signed);
}

/** Validate a contractor-entered requested amount: > 0, max 2 decimals. */
export function validAmount(value: string): string | null {
  if (!value.trim()) return "Enter an amount";
  const c = toCents(value);
  if (c == null) return "Use a number like 125.50";
  if (c <= 0) return "Must be greater than 0";
  return null;
}

export function sumCents(values: (string | null)[]): number {
  return values.reduce((acc, v) => acc + (toCents(v) ?? 0), 0);
}
