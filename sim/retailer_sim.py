"""Retailer simulator (design 16.4): plays YAML scenario scripts against the agent in text mode.

Scripted mode replays the LLM decisions written in the script (no API key needed) and tests the code.
LLM mode sends only the retailer lines to a real LLM (the bake-off, 4.1). Assertions check the output
files, not the wording: order present or absent, quantities, order value, event types, DNC flag.
"""
from __future__ import annotations

import asyncio
import copy
import json
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from agent.call import Call
from agent.llm import ScriptedLLM
from data import loader
from output.writer import StockBook, Writer

SCEN_DIR = Path(__file__).parent / "scenarios"


@dataclass
class Result:
    sid: str
    passed: bool
    failures: list[str] = field(default_factory=list)
    transcript: list[str] = field(default_factory=list)
    summary: dict = field(default_factory=dict)
    double_speak: int = 0
    first_token_ms: list[float] = field(default_factory=list)


def load_scenarios(pattern: str = "*.yaml") -> list[dict]:
    out = []
    for p in sorted(SCEN_DIR.glob(pattern)):
        for doc in yaml.safe_load_all(p.read_text()):
            if doc:
                doc.setdefault("file", p.name)
                out.append(doc)
    return out


async def run(scn: dict, llm=None, runs_dir: Path | None = None, verbose: bool = False) -> Result:
    data = copy.deepcopy(loader.get())                       # DNC changes stay inside this test
    runs = Path(runs_dir or tempfile.mkdtemp(prefix="marico_"))
    stock = StockBook(data)
    for k, v in (scn.get("stock") or {}).items():            # e.g. {"D001/P001": 5}
        d, sku = k.split("/")
        stock.override[(d, sku)] = v
    strict = llm is None                                       # scripted: check wording per turn too
    llm = llm or ScriptedLLM(scn["turns"])
    call = Call(data, scn["retailer"], llm, writer=Writer(runs), stock=stock)
    res = Result(scn["id"], True)
    log = res.transcript
    if data.retailers[scn["retailer"]].dnc:
        res.summary = {"outcome": "NOT_DIALLED"}
        return _check(scn, res, runs, data)
    log.append(f"AGENT: {call.start().text}")
    for i, turn in enumerate(scn["turns"]):
        if call.s.ended:
            break
        if "stock_change" in turn:
            for k, v in turn["stock_change"].items():
                d, sku = k.split("/")
                stock.override[(d, sku)] = v
        if turn.get("event") == "hangup":
            call.hangup()
            log.append("-- retailer hung up")
            break
        if turn.get("event") == "idle":
            u = call.idle()
            log.append(f"-- silence; AGENT: {u.text if u else '(call ended)'}")
            continue
        log.append(f"RETAILER: {turn['user']}")
        call.auto_spoken = not turn.get("interrupted")
        n_tr = len(call.s.transcript)
        utts = await call.user_turn(turn["user"], finals=turn.get("finals"))
        log.extend(f"   · {e['text']}" for e in call.s.transcript[n_tr:] if e["role"] == "system")
        if turn.get("interrupted"):                 # the retailer cut the agent off mid-reply
            for u in utts:
                call.on_spoken(u, interrupted=True)
            call.auto_spoken = True
        for u in utts:
            log.append(f"AGENT[{u.source}]: {u.text}")
        if not strict:                              # LLM mode: only files and forbidden phrases are checked
            for bad in _as_list(turn.get("expect_not_say")):
                if bad in " ".join(u.text for u in utts):
                    res.failures.append(f"turn {i + 1}: agent should not say {bad!r}")
            continue
        for want in _as_list(turn.get("expect_say")):
            got = " ".join(u.text for u in utts)
            if want not in got:
                res.failures.append(f"turn {i + 1}: expected agent to say {want!r}, got {got!r}")
        for bad in _as_list(turn.get("expect_not_say")):
            got = " ".join(u.text for u in utts)
            if bad in got:
                res.failures.append(f"turn {i + 1}: agent should not say {bad!r}")
        if "expect_state" in turn and call.s.state != turn["expect_state"]:
            res.failures.append(f"turn {i + 1}: state {call.s.state}, expected {turn['expect_state']}")
        if "expect_pending" in turn:
            pk = call.s.pending_offer.kind if call.s.pending_offer else None
            if pk != turn["expect_pending"]:
                res.failures.append(f"turn {i + 1}: pending offer {pk}, expected {turn['expect_pending']}")
        if "expect_cart" in turn:
            cart = {k: v.qty for k, v in call.s.cart.items()}
            if cart != (turn["expect_cart"] or {}):
                res.failures.append(f"turn {i + 1}: cart {cart}, expected {turn['expect_cart']}")
    if not call.s.ended:
        call.hangup() if scn.get("end") == "hangup" else call.finish()
    res.summary = call.summary
    res.double_speak = call.s.double_speak
    res.first_token_ms = call.s.latencies_ms
    if verbose:
        print("\n".join(log))
    return _check(scn, res, runs, data)


def _as_list(x):
    return [] if x is None else x if isinstance(x, list) else [x]


def _check(scn: dict, res: Result, runs: Path, data) -> Result:
    exp = scn.get("expect", {})
    orders = [json.loads(p.read_text()) for p in sorted((runs / "orders").glob("*.json"))] if (runs / "orders").exists() else []
    confirmed = [o for o in orders if o["confirmation_status"] == "CONFIRMED"]
    events = [json.loads(p.read_text()) for p in sorted((runs / "events").glob("*.json"))] if (runs / "events").exists() else []
    etypes = [e["type"] for e in events]
    f = res.failures
    if "order" in exp:
        want = exp["order"]
        if want is None:
            if confirmed:
                f.append(f"expected no order, got {confirmed[0]['lines']}")
        elif len(confirmed) != 1:
            f.append(f"expected one confirmed order, got {len(confirmed)}")
        else:
            got = {l["sku_id"]: l["qty_units"] for l in confirmed[0]["lines"]}
            if got != want:
                f.append(f"order lines {got}, expected {want}")
            if "order_value" in exp and confirmed[0]["order_value_inr"] != exp["order_value"]:
                f.append(f"order value {confirmed[0]['order_value_inr']}, expected {exp['order_value']}")
            for o in confirmed:
                for l in o["lines"]:
                    if l["qty_units"] > data.inventory[(o["distributor_id"], l["sku_id"])]:
                        f.append(f"line {l['sku_id']} exceeds stock")
    for t in exp.get("events", []):
        if t not in etypes:
            f.append(f"missing event {t} (got {etypes})")
    for t in exp.get("no_events", []):
        if t in etypes:
            f.append(f"unexpected event {t}")
    if "outcome" in exp and res.summary.get("outcome") != exp["outcome"]:
        f.append(f"outcome {res.summary.get('outcome')}, expected {exp['outcome']}")
    if exp.get("dnc") is not None and data.retailers[scn["retailer"]].dnc != exp["dnc"]:
        f.append(f"DNC flag {data.retailers[scn['retailer']].dnc}, expected {exp['dnc']}")
    if "callback_at" in exp and res.summary.get("callback_at") != exp["callback_at"]:
        f.append(f"callback_at {res.summary.get('callback_at')}, expected {exp['callback_at']}")
    if "languages" in exp and res.summary.get("languages_used") != sorted(exp["languages"]):
        f.append(f"languages {res.summary.get('languages_used')}, expected {exp['languages']}")
    if exp.get("draft"):
        if not any(o["confirmation_status"] == "DRAFT" for o in orders):
            f.append("expected a DRAFT order")
    if "cross_sell_offered" in exp and res.summary.get("cross_sell", {}).get("offered") != exp["cross_sell_offered"]:
        f.append(f"cross_sell offered={res.summary.get('cross_sell', {}).get('offered')}")
    if exp.get("no_private_data"):
        leaked = [l for l in res.transcript if l.startswith("AGENT") and any(
            w in l for w in ("पिछली बार", "Last time", "बचे हैं", "left?"))]
        if leaked:
            f.append(f"private data spoken: {leaked}")
    res.passed = not f
    return res


def run_all(pattern: str = "*.yaml", llm_factory=None, verbose=False) -> list[Result]:
    async def go():
        out = []
        for scn in load_scenarios(pattern):
            if llm_factory and (scn.get("scripted_only") or any(t.get("llm_error") for t in scn["turns"])):
                continue                     # tests code's reaction to a specific LLM reply (or an outage)
            llm = llm_factory() if llm_factory else None
            out.append(await run(scn, llm=llm, verbose=verbose))
        return out
    return asyncio.run(go())
