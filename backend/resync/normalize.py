"""Normalization of descriptions, units, item codes and room names.

Everything here is deterministic and table-driven so it can be unit tested and
extended without touching the matching logic.
"""

from __future__ import annotations

import re
from decimal import Decimal
from difflib import SequenceMatcher

# --- Units -----------------------------------------------------------------

# Aliases -> canonical unit.
UNIT_ALIASES: dict[str, str] = {
    "SF": "SF", "SQFT": "SF", "SQ.FT": "SF", "SQ.FT.": "SF", "FT2": "SF",
    "SY": "SY", "SQYD": "SY", "YD2": "SY",
    "SQ": "SQ",  # roofing square = 100 SF
    "LF": "LF", "LNFT": "LF", "FT": "LF",
    "EA": "EA", "EACH": "EA", "UNIT": "EA",
    "HR": "HR", "HRS": "HR", "HOUR": "HR",
    "DA": "DA", "DAY": "DA", "DAYS": "DA",
    "WK": "WK", "WEEK": "WK",
    "CF": "CF", "CY": "CY",
    "GAL": "GAL", "GL": "GAL",
    "LS": "LS", "LUMP": "LS",
    "MO": "MO",
}

# Canonical unit -> (dimension family, factor to family base unit).
# Only physically exact conversions are listed; e.g. DA -> HR is NOT exact.
UNIT_FAMILY: dict[str, tuple[str, Decimal]] = {
    "SF": ("area", Decimal(1)),
    "SY": ("area", Decimal(9)),
    "SQ": ("area", Decimal(100)),
    "CF": ("volume", Decimal(1)),
    "CY": ("volume", Decimal(27)),
}


def normalize_unit(unit: str | None) -> str | None:
    if unit is None:
        return None
    key = unit.strip().upper().replace(" ", "")
    return UNIT_ALIASES.get(key, key or None)


def is_known_unit(unit: str) -> bool:
    return unit.strip().upper().replace(" ", "") in UNIT_ALIASES


def units_compatible(u1: str | None, u2: str | None) -> bool:
    """True if quantities in these units can be compared (same unit or exact conversion)."""
    a, b = normalize_unit(u1), normalize_unit(u2)
    if a is None or b is None:
        return False
    if a == b:
        return True
    fa, fb = UNIT_FAMILY.get(a), UNIT_FAMILY.get(b)
    return bool(fa and fb and fa[0] == fb[0])


def conversion_factor(from_unit: str, to_unit: str) -> Decimal:
    """Multiply a quantity in from_unit by this to express it in to_unit."""
    a, b = normalize_unit(from_unit), normalize_unit(to_unit)
    if a == b:
        return Decimal(1)
    fa, fb = UNIT_FAMILY.get(a or ""), UNIT_FAMILY.get(b or "")
    if not (fa and fb and fa[0] == fb[0]):
        raise ValueError(f"incompatible units {from_unit} -> {to_unit}")
    return fa[1] / fb[1]


# --- Item codes ------------------------------------------------------------

def normalize_code(code: str | None) -> str | None:
    if not code:
        return None
    return re.sub(r"[^A-Z0-9]", "", code.upper()) or None


# --- Descriptions ----------------------------------------------------------

# Phrase-level rewrites applied before tokenizing (order matters).
_PHRASES: list[tuple[str, str]] = [
    (r"r\s*&\s*r", " remove replace "),
    (r"d\s*&\s*r", " detach reset "),
    (r"remove\s*(?:&|and|/)\s*replace", " remove replace "),
    (r"detach\s*(?:&|and|/)\s*reset", " detach reset "),
    (r"\bw/o\b", " without "),
    (r"\bw/", " with "),
    (r"\b1/2\"?", " half_inch "),
    (r"\b5/8\"?", " five_eighth_inch "),
    (r"\b3/8\"?", " three_eighth_inch "),
    (r"\b1/4\"?", " quarter_inch "),
]

# Single-token synonyms / abbreviations -> canonical token.
_TOKEN_MAP: dict[str, str] = {
    "drywall": "drywall", "sheetrock": "drywall", "gypsum": "drywall", "dryw": "drywall",
    "rmv": "remove", "repl": "replace", "rpl": "replace", "rplc": "replace",
    "inst": "install", "instl": "install",
    "cab": "cabinet", "cabs": "cabinet", "cabinets": "cabinet", "cabinetry": "cabinet",
    "bsbd": "baseboard", "baseboards": "baseboard",
    "pnt": "paint", "painting": "paint", "painted": "paint",
    "coats": "coat", "walls": "wall", "ceilings": "ceiling",
    "movers": "mover", "dehumidifiers": "dehumidifier", "dehu": "dehumidifier",
    "hrs": "hour", "hr": "hour", "hours": "hour",
    "flr": "floor", "flooring": "floor", "floors": "floor",
    "carpeting": "carpet", "pad": "pad", "padding": "pad",
    "antimicrobial": "antimicrobial", "anti-microbial": "antimicrobial",
    "debris": "debris", "contents": "content",
    "lf": "", "sf": "", "ea": "",
    "two": "2", "one": "1", "three": "3",
}

_STOPWORDS = {
    "a", "an", "the", "and", "or", "of", "to", "for", "in", "on", "per", "with",
    "at", "by", "from", "as", "up", "-",
}

_TOKEN_RE = re.compile(r"[a-z0-9_]+")


def normalize_description(text: str) -> str:
    t = text.lower()
    for pattern, repl in _PHRASES:
        t = re.sub(pattern, repl, t)
    tokens = []
    for raw in _TOKEN_RE.findall(t):
        tok = _TOKEN_MAP.get(raw, raw)
        if not tok or tok in _STOPWORDS:
            continue
        # Light plural stemming for longer words ("items" -> "item").
        if len(tok) > 4 and tok.endswith("s") and not tok.endswith("ss"):
            tok = tok[:-1]
        tokens.append(tok)
    return " ".join(tokens)


def description_tokens(text: str) -> set[str]:
    return set(normalize_description(text).split())


def description_similarity(a: str, b: str) -> float:
    """Similarity in [0, 1] combining token overlap and character sequence ratio.

    Token Dice coefficient rewards shared words regardless of order
    ("Baseboard - R&R" vs "Remove & replace baseboard"); the sequence ratio
    rewards near-identical wording. The higher of the two signals dominates.
    """
    na, nb = normalize_description(a), normalize_description(b)
    if not na or not nb:
        return 0.0
    if na == nb:
        return 1.0
    ta, tb = set(na.split()), set(nb.split())
    dice = 2 * len(ta & tb) / (len(ta) + len(tb))
    seq = SequenceMatcher(None, na, nb).ratio()
    return round(0.7 * max(dice, seq) + 0.3 * min(dice, seq), 4)


def normalize_room(room: str | None) -> str | None:
    if not room:
        return None
    t = room.lower()
    t = re.sub(r"\brm\b", "room", t)
    t = re.sub(r"[^a-z0-9]+", " ", t).strip()
    return t or None


def rooms_relation(r1: str | None, r2: str | None) -> str:
    """'same', 'different' or 'unknown' (either side has no room)."""
    a, b = normalize_room(r1), normalize_room(r2)
    if a is None or b is None:
        return "unknown"
    if a == b or SequenceMatcher(None, a, b).ratio() >= 0.85:
        return "same"
    return "different"
