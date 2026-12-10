"""Data and rule unit tests (design 16.1): the numbers the design relies on."""
from collections import Counter

import pytest

from data import loader
from engine import cross_sell, planner, qty_parser, sku_resolver
from engine.recommend import pitch_list, recommend


@pytest.fixture(scope="module")
def d():
    return loader.get()


def test_data_facts(d):
    assert len(d.retailers) == 100 and len(d.products) == 20 and len(d.inventory) == 200
    assert sorted(r for r, x in d.retailers.items() if x.dnc) == ["R001", "R025", "R082"]
    assert Counter("out" if v == 0 else "low" if v <= 15 else "ok" for v in d.inventory.values()) == {"ok": 141, "low": 43, "out": 16}


def test_formula_cases(d):
    assert recommend(d, "R003", "P001").capped_qty == 8
    r = recommend(d, "R043", "P003")
    assert (r.rec_qty, r.capped_qty) == (21, 13)
    assert recommend(d, "R064", "P006").capped_qty == 12
    assert sum(recommend(d, r, s).due for r in d.retailers for s in d.retailers[r].history) == 943


def test_have_n(d):
    assert recommend(d, "R003", "P001", have=3).capped_qty == 5
    assert recommend(d, "R003", "P001", have=0).capped_qty == 8
    assert not recommend(d, "R003", "P001", have=50).due


def test_pitch_lists(d):
    assert [x.sku for x in pitch_list(d, "R003")] == ["P001", "P018", "P017"]
    assert [x.sku for x in pitch_list(d, "R064")] == ["P003", "P001", "P018"]
    assert all(len(pitch_list(d, r)) == 3 for r in d.retailers)


def test_planner(d):
    assert sum(planner.is_eligible(d, r) for r in d.retailers) == 96
    assert all(not d.retailers[p.rid].dnc for p in planner.plan(d))


def test_cross_sell_counts(d):
    res = {r: cross_sell.resolve(d, r) for r in d.retailers}
    assert Counter(x.kind or "skip" for x in res.values()) == {"new": 45, "due": 11, "skip": 44}
    assert Counter(x.reason for x in res.values() if not x.sku) == {
        "no clear opportunity": 23, "already buys 500 ml": 10, "Saffola Gold already pitched": 6,
        "buys no 200 ml": 3, "Saffola Gold out of stock or not due": 2}
    assert sum(x.tie_break for x in res.values()) == 21
    assert (res["R003"].sku, res["R003"].qty) == ("P013", 6)
    assert (res["R064"].sku, res["R064"].qty) == ("P006", 12)
    assert all(res[r].sku is None for r in ("R041", "R043", "R100"))
    assert sorted(r for r, x in res.items() if x.reason == "Saffola Gold already pitched") == [
        "R007", "R015", "R019", "R066", "R067", "R079"]
    for r, x in res.items():
        assert x.sku not in {p.sku for p in pitch_list(d, r)}


@pytest.mark.parametrize("text,want", [
    ("Parachute small bottle", ["P004", "P002", "P005"]),
    ("Parachute 500 ml", ["P001"]), ("Parachute 500", ["P001"]),
    ("Saffola Gold", ["P006", "P007"]), ("Saffola 1 litre", ["P006", "P008"]),
    ("Saffola oats 1 kg", ["P010"]), ("Set Wet deo", ["P015"]), ("Parachute hair cream", ["P016"]),
    ("Dabur honey", []), ("Patanjali coconut oil", []), ("Nihar 500 ml", ["P018"]),
])
def test_sku_resolver(d, text, want):
    assert sku_resolver.resolve(d, text, set(d.retailers["R003"].history)).candidates == want


@pytest.mark.parametrize("text,kind,n", [
    ("set 15", "set", 15), ("add 5", "add", 5), ("5 more", "add", 5), ("remove 2", "remove", 2), ("10", "bare", 10),
    ("have 3", "have", 3), ("have 0", "have", 0), ("have unknown", "have_unknown", None),
    ("dozen", "bare", 12), ("half dozen", "bare", 6), ("2 dozen", "bare", 24),
    ("2 box", "ask_box", None), ("10 boxes", "ask_box", None), ("a few more", "ask_vague", None),
    ("a few more than last time", "ask_vague", None), ("same as last time", "same_last", None),
    ("15 pieces", "bare", 15), ("make it 20", "set", 20), ("", "none", None),
])
def test_qty_parser(text, kind, n):
    q = qty_parser.parse(text)
    assert (q.kind, q.n) == (kind, n)


def test_volume():
    assert qty_parser.volume_to_units(10000, 1000) == 10
    assert qty_parser.volume_to_units(10000, 5000) == 2
    assert qty_parser.volume_to_units(7000, 5000) is None
