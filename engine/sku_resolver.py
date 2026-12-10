"""Resolve a plain-English product_text to SKU candidates (design 9.1 step 1).

The LLM has already translated the retailer's words to English ("Parachute small bottle").
Rules: every known product word in the text must belong to the SKU; a pack size filters; "small"/"big" pick packs.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from data.loader import Data, Product

STOP = {"the", "a", "an", "of", "bottle", "bottles", "pack", "packs", "packet", "packets", "wala", "wali", "one",
        "ones", "jar", "tin", "pouch", "piece", "pieces", "also", "and", "some", "brand", "please", "same", "that",
        "type", "variant", "plain", "normal", "regular", "simple"}
FILLER = {"ml", "l", "ltr", "litre", "liter", "g", "gm", "kg", "half", "ki", "ka", "ke", "wala", "wali", "for", "with",
          "me", "give", "send", "want", "need", "new", "also", "too", "more", "only", "just", "it", "this", "those", "these"}
SMALL = {"small", "smaller", "smallest", "chhoti", "chhota", "little", "mini"}
BIG = {"big", "bigger", "large", "larger", "biggest", "bada", "badi", "family"}

ALIASES = {
    "advansed": {"advanced", "advance"},
    "aloe": {"aloevera", "vera"},
    "deodorant": {"deo", "spray", "deodrant"},
    "naturals": {"natural"},
    "set": {"setwet"},
    "butter": {"peanut"},
    "masala": {"sachet", "sachets"},
}
CATEGORY_WORDS = {
    "Coconut oil": {"coconut", "oil", "hair"},
    "Edible oil": {"oil", "edible", "cooking", "refined"},
    "Foods": set(),
    "Personal care": {"hair"},
}
UNIT_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(ml|millilitre|l|lt|ltr|litre|litres|liter|liters|g|gm|gms|gram|grams|kg|kgs|kilo)\b")
SKU_RE = re.compile(r"\bP0\d\d\b", re.I)


def _tokens(text: str) -> list[str]:
    return re.findall(r"[a-z]+", text.lower())


def keywords(p: Product) -> set[str]:
    words = set(_tokens(p.brand + " " + p.name)) | CATEGORY_WORDS.get(p.category, set())
    for w in list(words):
        words |= ALIASES.get(w, set())
    if p.sku == "P011":
        words |= {"sachet", "sachets"}
    return words


def _parse_pack(text: str) -> tuple[float, str] | None:
    """Pack size as (amount, base unit): '1 litre' -> (1000, 'ml'), '1 kg' -> (1000, 'g')."""
    t = text.lower()
    m = UNIT_RE.search(t)
    if m:
        n, u = float(m.group(1)), m.group(2)
        if u in {"l", "lt", "ltr", "litre", "litres", "liter", "liters"}:
            return n * 1000, "ml"
        if u in {"kg", "kgs", "kilo"}:
            return n * 1000, "g"
        return (n, "ml") if u.startswith("m") else (n, "g")
    m = re.search(r"\bhalf (litre|liter|kg|kilo)\b", t)
    if m:
        return 500.0, "ml" if m.group(1).startswith("l") else "g"
    return None


def _bare_number(text: str) -> float | None:
    m = re.search(r"\b(\d+(?:\.\d+)?)\b", text)
    return float(m.group(1)) if m else None


@dataclass
class Resolution:
    candidates: list[str]          # SKU ids, history first
    known_words: bool              # did the text contain any product word at all?

    @property
    def sku(self) -> str | None:
        return self.candidates[0] if len(self.candidates) == 1 else None


def resolve(data: Data, product_text: str, history: set[str] = frozenset(), restrict: set[str] | None = None) -> Resolution:
    m = SKU_RE.search(product_text)
    if m and m.group(0).upper() in data.products:
        return Resolution([m.group(0).upper()], True)
    products = [p for p in data.products.values() if restrict is None or p.sku in restrict]
    vocab = set().union(*(keywords(p) for p in data.products.values()))
    toks = _tokens(UNIT_RE.sub(" ", product_text.lower()))
    content = [t for t in toks if t in vocab and t not in STOP]
    brands = set(_tokens(" ".join(p.brand for p in data.products.values())))
    unknown = [t for t in toks if t not in vocab and t not in STOP and t not in SMALL | BIG | FILLER]
    if unknown and not brands & set(toks) and restrict is None:
        return Resolution([], False)          # another company's product ("Dabur honey")
    small = any(t in SMALL for t in toks)
    big = any(t in BIG for t in toks)
    pack = _parse_pack(product_text)
    bare = None if pack is not None else _bare_number(product_text)
    if not content and pack is None and bare is None and not restrict:
        return Resolution([], False)

    cands = [p for p in products if all(t in keywords(p) for t in content)]
    # Product types that need their own word: hair cream is not "Parachute".
    cands = [p for p in cands if p.sku != "P016" or "cream" in content or len(cands) == 1]
    if not content and restrict is None:
        cands = []
    by_word = list(cands)

    if pack is not None:
        cands = [p for p in cands if abs(p.pack_amount[0] - pack[0]) < 1e-6 and p.pack_amount[1] == pack[1]]
    elif bare is not None:
        cands = [p for p in cands if p.pack_amount[0] in (bare, bare * 1000)]
    if small or big:
        sizes = sorted({p.pack_amount[0] for p in cands})
        if len(sizes) > 1:
            cands = [p for p in cands if (p.pack_amount[0] == sizes[0]) == small]
    if not cands and by_word and (pack is not None or bare is not None):
        cands = by_word                      # a pack that doesn't exist: ask among the product's packs
    order = sorted(cands, key=lambda p: (p.sku not in history, p.sku))
    return Resolution([p.sku for p in order], bool(content) or restrict is not None)


def short_label(p: Product) -> str:
    """Spoken short name: 'Parachute 500 ml', 'Nihar 200 ml', 'Parachute Advansed Jasmine 200 ml'."""
    name = p.name.replace(" Coconut Oil", "").replace(" Naturals", "")
    return f"{name} {p.pack}"
