"""Turn closer (design 9.2): one reply and exactly one closing question per code-spoken turn.

It is the only place a pending offer is created, so the retailer can never accept an offer they didn't hear.
"""
from __future__ import annotations

from dataclasses import dataclass

from agent.state import CLOSE, ORDER, READ_BACK, Question, ToolResult
from agent.tools import Tools


@dataclass
class Utterance:
    text: str
    source: str                   # "code" or "llm"
    is_summary: bool = False      # a full read-back: sets readback_version once fully spoken
    cart_version: int = 0


def close_turn(t: Tools, results: list[ToolResult]) -> Utterance:
    s = t.s
    lines: list[str] = []
    for r in results:
        for ln in r.lines + ([r.code_line] if r.run_llm and r.code_line else []):
            if ln and ln not in lines:          # "ठीक है।" once, even after several changes
                lines.append(ln)
    questions = [r.question for r in results if r.question]

    q: Question | None = None
    if s.state == CLOSE:                                                   # 0. call is closing: no question
        q = None
    elif questions:                                                        # 1. first question from this turn
        q = questions[0]
        s.deferred_asks.extend(x for x in questions[1:] if x.offer is None or x.offer.kind != "confirm")
    elif s.deferred_asks:                                                  # 2. an earlier unanswered ask
        q = s.deferred_asks.pop(0)
    elif s.state == READ_BACK:                                             # 3. restore the confirm offer
        if not s.cart:
            s.state = ORDER
            q = Question(t.say("cart_empty"))
        elif (s.pending_offer is not None and s.pending_offer.kind == "confirm"
              and s.readback_version == s.cart_version):                  # the confirm offer is still valid
            q = Question(t.say("confirm_short"), s.pending_offer)
        elif s.cart_version != s.readback_version:
            q = t.readback_question()
        else:
            q = t.confirm_short_question()
    if q is None and s.state == ORDER:                                     # 4. next un-pitched suggestions
        q = t.next_pitch()
    if q is None and s.state != CLOSE:                                     # 5. anything else?
        q = Question(t.say("anything_else"))

    s.offer_asked_last = q is not None and q.offer is not None
    if q is not None:
        if q.offer is not None:
            q.offer.age = 0
            s.pending_offer = q.offer
        if q.is_summary:
            s.state = READ_BACK
        lines.append(q.text)
    return Utterance(" ".join(lines), "code", is_summary=bool(q and q.is_summary), cart_version=s.cart_version)
