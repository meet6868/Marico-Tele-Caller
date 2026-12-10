"""Planner (design 6): DNC filter, due check, priority, calling window. A plain sorted list."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import time
from fractions import Fraction as F

import config
from data.loader import Data
from engine.recommend import all_recs, pitch_list


@dataclass
class PlanRow:
    rid: str
    name: str
    language: str
    window: str
    due_ratio: float
    expected_order_value: int
    priority: float


def due_ratio(data: Data, rid: str) -> F:
    r = data.retailers[rid]
    return F(min(h.days_since for h in r.history.values()), r.frequency_days)


def is_eligible(data: Data, rid: str) -> bool:
    r = data.retailers[rid]
    if r.dnc:
        return False
    if due_ratio(data, rid) >= F(4, 5):
        return True
    low = [x for x in all_recs(data, rid).values() if x.stock > 0 and x.days_left < 3]
    return len(low) >= 2


def expected_order_value(data: Data, rid: str) -> int:
    """Value of the pitched basket at billing price (the design leaves the exact definition open)."""
    return sum(x.capped_qty * data.products[x.sku].price for x in pitch_list(data, rid))


def in_window(window: str, now: time) -> bool:
    start, end = (time.fromisoformat(t) for t in window.split("-"))
    return start <= now < end and time(9) <= now < time(21)


def plan(data: Data, languages: set[str] | None = None, now: time | None = None) -> list[PlanRow]:
    rows = []
    for rid, r in data.retailers.items():
        if not is_eligible(data, rid):
            continue
        if languages and r.language not in languages:
            continue
        if now and not in_window(r.window, now):
            continue
        dr = due_ratio(data, rid)
        eov = expected_order_value(data, rid)
        prio = eov * config.SEGMENT_WEIGHT.get(r.segment, 1.0) * float(min(max(dr, F(1, 2)), F(2)))
        rows.append(PlanRow(rid, r.name, r.language, r.window, float(dr), eov, round(prio, 1)))
    return sorted(rows, key=lambda x: -x.priority)


def can_dial(data: Data, rid: str) -> bool:
    """Re-checked right before each call (E1)."""
    return not data.retailers[rid].dnc
