"""Parse the plain-English qty_text from the LLM (design 9.1 step 2).

Forms: "set N", "add N", "remove N", bare "N", "have N", "have unknown", dozens, "same as last time",
box-like units (ask), vague amounts (ask), litre/kg (convert only when the pack divides exactly).
"""
from __future__ import annotations

import re
from dataclasses import dataclass

WORD_NUM = {"zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
            "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "fifteen": 15, "twenty": 20, "twenty five": 25,
            "thirty": 30, "forty": 40, "fifty": 50, "hundred": 100, "a": 1, "an": 1}
BOX_UNITS = r"box|boxes|carton|cartons|case|cases|crate|crates|strip|strips|dabba|peti|bundle|bundles"
VAGUE = re.compile(r"\b(a few|few|some|little|bit|thoda|zyada|extra|more than|less than|a lot|lots|enough|usual)\b")
VOLUME = re.compile(r"(\d+(?:\.\d+)?)\s*(l|lt|ltr|litre|litres|liter|liters|kg|kgs|kilo|kilos|ml|g|gm|gms|gram|grams)\b")


@dataclass
class Qty:
    kind: str                 # set | add | remove | bare | have | have_unknown | have_plenty | same_last | ask_box | ask_vague | ask_volume | none
    n: int | None = None
    volume: float | None = None   # base units (ml or g) for a litre/kg quantity
    box_count: int | None = None
    raw: str = ""


def _num(s: str) -> int | None:
    s = s.strip()
    m = re.fullmatch(r"(\d+)", s)
    if m:
        return int(m.group(1))
    if s in ("half dozen", "a half dozen", "half a dozen"):
        return 6
    m = re.fullmatch(r"(?:(\d+|\w+)\s+)?(half\s+)?dozens?", s)
    if m:
        k = m.group(1)
        mult = 1 if k is None else (int(k) if k.isdigit() else WORD_NUM.get(k))
        if mult is None:
            return None
        return mult * (6 if m.group(2) else 12)
    if s in ("half dozen", "a half dozen"):
        return 6
    return WORD_NUM.get(s)


def _amount(text: str) -> tuple[int | None, float | None]:
    """(units, volume in base units). Strips unit words like pieces/packs."""
    t = re.sub(r"\b(pieces?|pcs?|units?|packs?|packets?|bottles?|sachets?|nos?|numbers?|jars?|tins?|pouches?)\b", " ", text)
    t = re.sub(r"\s+", " ", t).strip()
    m = VOLUME.search(t)
    if m:
        n, u = float(m.group(1)), m.group(2)
        base = n * 1000 if u[0] in "lk" else n
        return None, base
    if re.fullmatch(r"half (litre|liter|kg|kilo)", t):
        return None, 500.0
    return _num(t), None


def parse(qty_text: str | None) -> Qty:
    raw = (qty_text or "").strip().lower()
    t = re.sub(r"[^\w\s.]", " ", raw)
    t = re.sub(r"\s+", " ", t).strip()
    if not t:
        return Qty("none", raw=raw)
    if re.fullmatch(r"have (unknown|\?|not sure|don t know|dont know)", t) or t in ("unknown", "don t know", "dont know"):
        return Qty("have_unknown", raw=raw)
    if re.fullmatch(r"have (plenty|enough|all|lots|many|full)|not sold|none sold", t):
        return Qty("have_plenty", raw=raw)          # "sab bache hain", "kuch nahi bika": nothing to reorder
    m = re.fullmatch(r"have (.+)", t)
    if m:
        if m.group(1) in ("none", "nothing", "finished", "zero"):
            return Qty("have", 0, raw=raw)
        n, _ = _amount(m.group(1))
        return Qty("have", n, raw=raw) if n is not None else Qty("have_unknown", raw=raw)
    if re.search(rf"\b({BOX_UNITS})\b", t):
        m = re.search(rf"(\d+|\w+)\s+(?:{BOX_UNITS})\b", t)
        return Qty("ask_box", box_count=_num(m.group(1)) if m else None, raw=raw)
    # Vague first: "a few more than last time" must ask, never become "same as last time" (CS11).
    if VAGUE.search(t) and not re.search(r"\d", t):
        return Qty("ask_vague", raw=raw)
    if re.search(r"\bsame\b", t) and not re.search(r"\d", t):
        return Qty("same_last", raw=raw)

    kind, rest = "bare", t
    m = re.fullmatch(r"(set|make it|make|total|change to|change it to|only|exactly|set to)\s+(.+)", t)
    if m:
        kind, rest = "set", m.group(2)
    m = re.fullmatch(r"(add|plus|another|more)\s+(.+)", t) or re.fullmatch(r"(.+?)\s+more", t)
    if m:
        kind, rest = "add", m.group(m.lastindex)
    m = re.fullmatch(r"(remove|minus|less|reduce by|reduce)\s+(.+)", t) or re.fullmatch(r"(.+?)\s+less", t)
    if m:
        kind, rest = "remove", m.group(m.lastindex)
    if rest in ("none", "nothing", "zero", "0", "cancel"):
        return Qty("set", 0, raw=raw)
    n, vol = _amount(rest)
    if vol is not None:
        return Qty(kind, None, volume=vol, raw=raw)
    if n is None:
        return Qty("ask_vague", raw=raw)
    return Qty(kind, n, raw=raw)


def volume_to_units(volume: float, pack_amount: float) -> int | None:
    """10 L of a 1 L pack = 10; 10 L of a 5 L pack = 2; 7 L of a 5 L pack -> None (ask)."""
    if pack_amount <= 0:
        return None
    units = volume / pack_amount
    return int(units) if abs(units - round(units)) < 1e-9 and units >= 1 else None
