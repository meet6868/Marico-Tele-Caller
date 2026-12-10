"""What and how much to recommend (design 7.1). Exact arithmetic with Fractions, so there are no rounding bugs."""
from __future__ import annotations

import math
from dataclasses import dataclass
from fractions import Fraction as F

import config
from data.loader import Data


@dataclass
class Rec:
    sku: str
    on_hand: F
    need: F
    due: bool
    typical: int
    rec_qty: int
    capped_qty: int
    days_left: F
    stock: int


def _round_half_up(x: F) -> int:
    return math.floor(x + F(1, 2))


def recommend(data: Data, rid: str, sku: str, have: int | None = None) -> Rec:
    """Recommendation for one SKU in the retailer's history. `have` replaces on_hand_est (a stated shelf stock)."""
    r = data.retailers[rid]
    h = r.history[sku]
    daily = F(h.avg_monthly, 30)
    on_hand = F(have) if have is not None else max(F(0), h.last_qty - daily * h.days_since)
    need = daily * (r.frequency_days + config.BUFFER_DAYS) - on_hand
    typical = _round_half_up(F(h.last_qty + h.prev_qty, 2))
    lo, hi = math.ceil(F(typical, 2)), math.ceil(F(3, 2) * typical)
    rec_qty = max(min(max(math.ceil(need), lo), hi), data.products[sku].moq)
    stock = data.stock(rid, sku)
    days_left = on_hand / daily if daily > 0 else F(999)
    return Rec(sku, on_hand, need, need > 0, typical, rec_qty, min(rec_qty, stock), days_left, stock)


def all_recs(data: Data, rid: str) -> dict[str, Rec]:
    return {s: recommend(data, rid, s) for s in data.retailers[rid].history}


def pitch_list(data: Data, rid: str, limit: int = config.PITCH_LIMIT) -> list[Rec]:
    """Top suggestions: due and pitchable (capped_qty > 0), ranked by days_left <= 3, preferred brand, line value."""
    r = data.retailers[rid]
    cands = []
    for rec in all_recs(data, rid).values():
        if not rec.due or rec.capped_qty <= 0:
            continue
        p = data.products[rec.sku]
        key = (0 if rec.days_left <= 3 else 1, 0 if p.brand in r.brands else 1, -rec.capped_qty * p.price, rec.sku)
        cands.append((key, rec))
    return [rec for _, rec in sorted(cands, key=lambda t: t[0])[:limit]]
