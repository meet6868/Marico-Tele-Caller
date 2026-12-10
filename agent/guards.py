"""Rule-based sentence guard for LLM-written sentences (design 10.3). Never re-runs the LLM."""
from __future__ import annotations

import re

from agent.say_templates import say

_W = r"(?<![\wऀ-ॣ०-ॿ])"
_E = r"(?![\wऀ-ॣ०-ॿ])"
DISCOUNT = re.compile(_W + r"(discount|discounts|डिस्काउंट|chhoot|chhut|छूट|scheme|schemes|स्कीम|free mein|फ्री में|cashback)" + _E
                      + r"|\d+\s*%\s*off", re.I)
AMOUNT = re.compile(r"(?:₹|rs\.?|inr)\s*([\d,]+)|([\d,]+)\s*(?:rupaye|rupaiye|rupees|rupee|rupay|रुपये|रुपए|रुपया|rs)" + _E, re.I)
SENTENCE = re.compile(r"[^.!?।]+[.!?।]*")


def split_sentences(text: str) -> list[str]:
    return [s.strip() for s in SENTENCE.findall(text) if s.strip()]


def allowed_amounts(data, session) -> set[int]:
    vals = set()
    for p in data.products.values():
        vals |= {p.price, p.mrp}
    total = 0
    for ln in session.cart.values():
        v = ln.qty * data.products[ln.sku].price
        vals.add(v)
        total += v
    vals.add(total)
    return vals


def check_sentence(sentence: str, allowed: set[int], lang: str) -> tuple[str, str | None]:
    """Returns (sentence to speak, rule that fired or None)."""
    if DISCOUNT.search(sentence):
        return say(lang, "discount"), "discount"
    for m in AMOUNT.finditer(sentence):
        digits = (m.group(1) or m.group(2) or "").replace(",", "")
        if digits.isdigit() and int(digits) not in allowed:
            return say(lang, "price_unsure"), "price"
    return sentence, None


def guard_text(text: str, allowed: set[int], lang: str) -> tuple[str, list[str]]:
    out, fired, seen = [], [], set()
    for s in split_sentences(text):
        new, rule = check_sentence(s, allowed, lang)
        if rule:
            fired.append(rule)
        if new not in seen:              # don't say the same fixed line twice
            out.append(new)
            seen.add(new)
    return " ".join(out), fired
