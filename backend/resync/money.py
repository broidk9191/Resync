"""Decimal helpers. All money and quantity math uses Decimal, never float."""

from __future__ import annotations

import re
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

CENT = Decimal("0.01")
ZERO = Decimal("0")

# Tokens that explicitly mean "value not provided" in an estimate column.
MISSING_TOKENS = {"-", "--", "---", "n/a", "na", "tbd"}

_NUMBER_RE = re.compile(r"^\(?-?\$?-?[\d,]*\.?\d+\)?$")


def parse_number(token: str | None) -> Decimal | None:
    """Parse '1,234.50', '$1,234.50', '-12', '(120.00)'. Returns None for missing tokens.

    Raises ValueError for anything else so callers can decide what to do.
    """
    if token is None:
        return None
    t = token.strip()
    if t.lower() in MISSING_TOKENS:
        return None
    if not _NUMBER_RE.match(t):
        raise ValueError(f"not a number: {token!r}")
    negative = t.startswith("(") and t.endswith(")")
    t = t.strip("()").replace("$", "").replace(",", "")
    if t.count("-") > 1:
        raise ValueError(f"not a number: {token!r}")
    try:
        value = Decimal(t)
    except InvalidOperation as exc:  # pragma: no cover - guarded by regex
        raise ValueError(f"not a number: {token!r}") from exc
    return -value if negative else value


def is_number_token(token: str) -> bool:
    try:
        return parse_number(token) is not None
    except ValueError:
        return False


def q2(value: Decimal) -> Decimal:
    """Round to cents, half-up (the convention used on estimates)."""
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def fmt(value: Decimal | None) -> str | None:
    """Serialize for JSON: plain string with 2 decimals, or None."""
    if value is None:
        return None
    return f"{q2(value):.2f}"


def fmt_qty(value: Decimal | None) -> str | None:
    if value is None:
        return None
    # Keep up to 2 decimals, drop trailing zeros beyond that for readability.
    return f"{value.quantize(CENT, rounding=ROUND_HALF_UP):.2f}"


def usd(value: Decimal | None, *, signed: bool = False) -> str:
    """Human display: $1,234.56 / -$12.00 / 'not listed'."""
    if value is None:
        return "not listed"
    v = q2(value)
    sign = "-" if v < 0 else ("+" if signed and v > 0 else "")
    return f"{sign}${abs(v):,.2f}"


def parse_user_amount(raw: str | int | float | None) -> Decimal:
    """Validate a contractor-entered requested amount (must be > 0, max 2 decimals)."""
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        raise ValueError("Requested amount is required.")
    if isinstance(raw, float):
        raw = repr(raw)
    try:
        value = Decimal(str(raw).replace(",", "").replace("$", "").strip())
    except InvalidOperation as exc:
        raise ValueError(f"Requested amount {raw!r} is not a number.") from exc
    if not value.is_finite():
        raise ValueError("Requested amount must be a finite number.")
    if value <= 0:
        raise ValueError("Requested amount must be greater than zero.")
    if value != value.quantize(CENT):
        raise ValueError("Requested amount can have at most 2 decimal places.")
    if value > Decimal("100000000"):
        raise ValueError("Requested amount is unrealistically large.")
    return value
