"""Marico voice sales agent prototype: command line.

  python app.py plan [--demo] [--at 15:30]     the call list (design 6)
  python app.py test                           all scenario scripts, scripted LLM (no API key)
  python app.py bakeoff gemini|sarvam          the same scripts with a real LLM (design 4.1)
  python app.py ping gemini|sarvam             day-1 check 4: latency, reasoning tokens, tool call
  python app.py chat R003 --llm sarvam         talk to the agent by typing (text mode)
  python app.py voice --llm sarvam             browser voice demo (Pipecat + Sarvam), see voice/
"""
from __future__ import annotations

import argparse
import asyncio
import os
import statistics
import sys
from datetime import time

from dotenv import load_dotenv

import config

load_dotenv(config.ROOT / ".env")


def cmd_plan(a):
    from data import loader
    from engine import planner
    d = loader.get()
    rows = planner.plan(d, config.DEMO_LANGUAGES if a.demo else None, time.fromisoformat(a.at) if a.at else None)
    print(f"{len(rows)} retailers to call" + (" (demo languages)" if a.demo else ""))
    print(f"{'#':>3} {'ID':5} {'Shop':28} {'Lang':9} {'Window':12} {'due':>5} {'basket ₹':>9} {'priority':>9}")
    for i, r in enumerate(rows[: a.n], 1):
        print(f"{i:>3} {r.rid:5} {r.name[:28]:28} {r.language:9} {r.window:12} {r.due_ratio:5.2f} {r.expected_order_value:9,} {r.priority:9,.0f}")


def cmd_test(a, llm_option=None):
    from sim import retailer_sim
    from agent.llm import make
    factory = (lambda: make(llm_option)) if llm_option else None
    res = retailer_sim.run_all(a.pattern, llm_factory=factory, verbose=a.verbose)
    for r in res:
        print(("PASS " if r.passed else "FAIL ") + r.sid + ("" if r.passed else f"  {r.failures}"))
    passed = sum(r.passed for r in res)
    print(f"\n{passed}/{len(res)} passed")
    if llm_option:
        ft = [x for r in res for x in r.first_token_ms]
        ds = sum(r.double_speak for r in res)
        print(f"double speak: {ds} turns · LLM first token p50 {statistics.median(ft):.0f} ms" if ft else "")
    return 0 if passed == len(res) else 1


async def ping(a):
    """Day-1 check 4: one real LLM call -> first-token latency, reasoning tokens, a tool call."""
    from agent import prompt
    from agent.call import Call
    from agent.llm import make
    from data import loader
    d = loader.get()
    llm = make(a.llm)
    call = Call(d, "R003", llm)
    call.start()
    system = prompt.build(d, call.s, lambda s: d.stock("R003", s))
    for text in ["Haan ji, main maalik bol raha hoon.", "Haan ji, main maalik bol raha hoon."]:
        resp = await llm.respond(system, call.messages + [{"role": "user", "content": text}], prompt.TOOLS)
        details = (resp.usage or {}).get("completion_tokens_details") or {}
        print(f"{llm.name}/{llm.model}: first token {resp.first_token_ms:.0f} ms, total {resp.total_ms:.0f} ms, "
              f"reasoning_tokens={details.get('reasoning_tokens')}, tools={[(t.name, t.args) for t in resp.tool_calls]}, "
              f"text={resp.text!r}")


async def chat(a):
    from agent.call import Call
    from agent.llm import make
    from data import loader
    d = loader.get()
    llm = make(a.llm)
    fallback = None
    other = "sarvam" if a.llm == "gemini" else "gemini"
    try:
        fallback = make(other)
    except RuntimeError:
        pass
    call = Call(d, a.retailer, llm, fallback_llm=fallback)
    print(f"[{call.s.call_id}] {d.retailers[a.retailer].name} · {call.s.language} · type /bye to hang up\n")
    print(f"AGENT: {call.start().text}")
    while not call.s.ended:
        try:
            text = input("YOU:   ").strip()
        except EOFError:
            text = "/bye"
        if text == "/bye":
            call.hangup()
            break
        if not text:
            u = call.idle()
            if u:
                print(f"AGENT: {u.text}")
            continue
        for u in await call.user_turn(text):
            print(f"AGENT{'' if u.source == 'code' else '*'}: {u.text}")
        print(f"       [{call.s.state} · cart {dict((k, v.qty) for k, v in call.s.cart.items())} · "
              f"{next(e for e in reversed(call.s.transcript) if e["role"] == "retailer").get('turn_ms', '?')} ms]")
    print(f"\nCall ended: {call.summary['outcome']} · files in {call.writer.base}")


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    sp = sub.add_parser("plan")
    sp.add_argument("--demo", action="store_true")
    sp.add_argument("--at")
    sp.add_argument("-n", type=int, default=30)
    st = sub.add_parser("test")
    st.add_argument("--pattern", default="*.yaml")
    st.add_argument("-v", "--verbose", action="store_true")
    sb = sub.add_parser("bakeoff")
    sb.add_argument("llm", choices=list(config.LLM_OPTIONS))
    sb.add_argument("--pattern", default="*.yaml")
    sb.add_argument("-v", "--verbose", action="store_true")
    sc = sub.add_parser("chat")
    sc.add_argument("retailer")
    sc.add_argument("--llm", choices=list(config.LLM_OPTIONS), default="sarvam")
    spg = sub.add_parser("ping")
    spg.add_argument("llm", choices=list(config.LLM_OPTIONS))
    sv = sub.add_parser("voice")
    sv.add_argument("--llm", choices=list(config.LLM_OPTIONS), default="sarvam")
    sv.add_argument("--port", type=int, default=int(os.getenv("PORT", "7860")))
    sv.add_argument("--host", default="127.0.0.1", help="0.0.0.0 on a cloud host such as Render")
    a = p.parse_args(argv)
    if a.cmd == "plan":
        cmd_plan(a)
    elif a.cmd == "test":
        sys.exit(cmd_test(a))
    elif a.cmd == "bakeoff":
        sys.exit(cmd_test(a, a.llm))
    elif a.cmd == "ping":
        asyncio.run(ping(a))
    elif a.cmd == "chat":
        asyncio.run(chat(a))
    elif a.cmd == "voice":
        from voice.server import serve
        serve(a.llm, a.port, a.host)


if __name__ == "__main__":
    main()
