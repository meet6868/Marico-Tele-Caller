"""Cross-sell tag resolution (design 7.4). One concrete SKU, or a skip with a reason."""
from __future__ import annotations

from dataclasses import dataclass

import config
from data.loader import Data
from engine.recommend import pitch_list, recommend

FAMILIES = {
    "Livon": ["P012", "P013", "P014", "P015"],
    "Saffola Oats": ["P009", "P010", "P011"],
}
GOLD = ["P006", "P007"]
SMALL_PARACHUTE = {"P002", "P004", "P005"}


@dataclass
class CrossSell:
    sku: str | None
    qty: int = 0
    kind: str = ""          # "new" or "due"
    reason: str = ""        # why it was skipped, or which rule picked it
    tie_break: bool = False


def resolve(data: Data, rid: str) -> CrossSell:
    r = data.retailers[rid]
    tag = r.cross_sell_tag
    hist = r.history
    pitched = {x.sku for x in pitch_list(data, rid)}

    def stock(s):
        return data.stock(rid, s)

    def new_pick(fam):
        c = [s for s in fam if s not in hist and s not in pitched and stock(s) > 0]
        c.sort(key=lambda s: (-stock(s), s))
        return c

    def due_pick(fam):
        c = []
        for s in fam:
            if s in hist and s not in pitched:
                rec = recommend(data, rid, s)
                if rec.due and rec.capped_qty > 0:
                    c.append((s, rec.capped_qty))
        c.sort(key=lambda t: (-t[1], t[0]))
        return c

    def new(s, tie=False, why="new"):
        return CrossSell(s, min(config.CROSS_SELL_TRIAL, stock(s)), "new", why, tie)

    if tag.startswith("No clear"):
        return CrossSell(None, reason="no clear opportunity")

    if tag.startswith("Parachute 200"):
        if not SMALL_PARACHUTE & set(hist):
            return CrossSell(None, reason="buys no 200 ml")
        if "P001" in hist:
            return CrossSell(None, reason="already buys 500 ml")
        if "P001" in pitched or stock("P001") == 0:
            return CrossSell(None, reason="P001 pitched or out of stock")
        return new("P001", why="trade-up")

    if tag.startswith("Saffola Gold"):
        if pitched & set(GOLD):
            return CrossSell(None, reason="Saffola Gold already pitched")
        d = due_pick(GOLD)
        if d:
            return CrossSell(d[0][0], d[0][1], "due", "due gold", len(d) > 1)
        if "P006" not in hist and stock("P006") > 0:
            return new("P006", why="gold trial")
        return CrossSell(None, reason="Saffola Gold out of stock or not due")

    fam = FAMILIES["Livon"] if tag.startswith("Livon") else FAMILIES["Saffola Oats"]
    n = new_pick(fam)
    if n:
        return new(n[0], len(n) > 1)
    d = due_pick(fam)
    if d:
        return CrossSell(d[0][0], d[0][1], "due", "due in family", len(d) > 1)
    return CrossSell(None, reason="nothing new or due in family")
