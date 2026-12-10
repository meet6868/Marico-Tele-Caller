"""One call: the turn loop shared by text mode, the scenario simulator and the voice pipeline (design 10.2).

Per retailer turn: one LLM call picks tools. If any tool is code-spoken, the turn closer speaks one reply
(the LLM is not called again). Otherwise the tool results go back to the LLM, which writes the reply,
passed sentence by sentence through the rule-based guard.
"""
from __future__ import annotations

import asyncio
import json
import re
import statistics
import time
from datetime import datetime, timedelta, timezone

import config
from agent import i18n, prompt
from agent.closer import Utterance, close_turn
from agent.guards import allowed_amounts, guard_text
from agent.say_templates import say
from agent.state import CLOSE, VERIFY, Session, ToolResult
from agent.tools import Tools
from data.loader import Data
from output.writer import StockBook, Writer

# LLM text must never claim what only code does (design 2: "LLM talks, code decides").
CONFIRM_CLAIM = re.compile(r"(कन्फर्म|confirm)\s*(हो गया|हो गई|कर दिया|ho gaya|ho gayi|kar diya)|order (is |has been )?"
                           r"(confirmed|placed)|ऑर्डर (भेज दिया|प्लेस)", re.I)
ACTION_CLAIM = re.compile(r"(कर|जोड़|हटा|डाल|बदल)\s?(दिया|दी|दिए)|(जोड़|हटा|डाल|बदल)\s?(देती|देता|दूँगी|दूंगी)|"
                          r"\b(kar|jod|hata|daal|badal) (diya|di|diye)\b|\b(jod|hata|daal|badal) (deti|deta|dungi)\b|"
                          r"\b(added|removed|updated|changed)\b", re.I)
DISCOUNT_ASK = re.compile(r"discount|डिस्काउंट|chhoot|chhut|छूट|%\s*off|rate kam|kam (kar|karo|kijiye)|कम (कर|करो)", re.I)

IST = timezone(timedelta(hours=5, minutes=30))


class Call:
    def __init__(self, data: Data, rid: str, llm, writer: Writer | None = None, stock: StockBook | None = None,
                 fallback_llm=None, start: datetime | None = None, auto_spoken: bool = True, on_language=None):
        r = data.retailers[rid]
        self.data, self.llm, self.fallback = data, llm, fallback_llm
        self.writer = writer or Writer()
        self.stock = stock or StockBook(data)
        self.auto_spoken = auto_spoken
        self.on_language = on_language
        if start is None:
            h, m = map(int, r.window.split("-")[0].split(":"))
            start = datetime.combine(config.SIM_DATE, datetime.min.time(), tzinfo=IST).replace(hour=h, minute=m)
        self._t0_wall, self._t0_sim = time.time(), start
        day = start.strftime("%Y%m%d")
        lang_cfg = config.LANGUAGES.get(r.language, config.LANGUAGES["English"])
        self.s = Session(call_id=self.writer.next_call_id(rid, day), rid=rid, language=r.language,
                         reply_lang=lang_cfg["say"], reply_language="Hindi" if r.language == "Assamese" else r.language,
                         started_at=start)
        self.s.languages_used.add(self.s.reply_language)
        self.tools = Tools(self.s, data, self.stock, self.writer, self.now)
        self.messages: list[dict] = []

    def now(self) -> datetime:
        return self._t0_sim + timedelta(seconds=time.time() - self._t0_wall)

    # ---------- call lifecycle ----------
    def start(self) -> Utterance:
        if self.data.retailers[self.s.rid].dnc:                    # E1: re-checked right before the call
            raise PermissionError(f"{self.s.rid} is on the do-not-call list")
        text = say(self.s.reply_lang, "greeting", shop=self.data.retailers[self.s.rid].name)
        self.messages.append({"role": "assistant", "content": text})
        u = Utterance(text, "code")
        self._log_agent(u)
        return u

    def _log_agent(self, u: Utterance) -> None:
        self.s.transcript.append({"role": "agent", "source": u.source, "text": u.text, "state": self.s.state,
                                  "at": self.now().isoformat()})

    def on_spoken(self, u: Utterance, interrupted: bool = False) -> None:
        """Called when the bot finished (or was cut off while) speaking an utterance (9.2 read-back version)."""
        self.s.turn_finals = []
        if u.is_summary and not interrupted:
            self.s.readback_version = u.cart_version
            self.s.readback_count += 1

    def _switch_language(self, text: str) -> None:
        s = self.s
        if s.reply_language == "English":
            return
        if i18n.asks_for_english(text):
            switch = True
        elif i18n.is_full_english_sentence(text):
            s.english_streak += 1
            switch = s.english_streak >= 2
        else:
            s.english_streak = 0
            switch = False
        if switch:
            s.reply_language, s.reply_lang = "English", "en"
            s.languages_used.add("English")
            if self.on_language:
                self.on_language("English")

    async def _llm(self, on_text=None):
        system = prompt.build(self.data, self.s, lambda sku: self.stock.available(self.s.rid, sku))
        try:
            return await asyncio.wait_for(self.llm.respond(system, self.messages, prompt.TOOLS, on_text),
                                          timeout=config.LLM_FIRST_TOKEN_TIMEOUT_S * 5)
        except Exception:
            if self.fallback is None:
                raise
            return await asyncio.wait_for(self.fallback.respond(system, self.messages, prompt.TOOLS, on_text), timeout=10)

    async def user_turn(self, text: str, finals: list[str] | None = None, on_text=None) -> list[Utterance]:
        s = self.s
        if s.ended or s.state == CLOSE:
            return []
        t_start = time.perf_counter()
        s.retailer_turns += 1
        s.idle_prompts = 0
        s.turn_finals = (s.turn_finals or []) + (finals or [text])
        self._turn_entry = {"role": "retailer", "text": text, "at": self.now().isoformat()}
        s.transcript.append(self._turn_entry)
        if s.pending_offer is not None and s.pending_offer.is_item:          # item offers live for 2 retailer turns
            s.pending_offer.age += 1
            if s.pending_offer.age > config.ITEM_OFFER_TURNS:
                s.pending_offer = None
        self._switch_language(text)
        self.messages.append({"role": "user", "content": i18n.digits_for_llm(text)})
        self.tools.unclear_this_turn = False
        self.tools.read_back_this_turn = False
        out: list[Utterance] = []
        plain = i18n.plain_answer(text) if s.reply_lang in ("hi", "en") else None
        shortcut = None                                     # a plain yes/no is answered by code: no LLM round trip
        if s.state == VERIFY and plain is True:
            shortcut = ("verify_identity", {"confirmed_shop": True, "role": "owner"})
        elif s.state != VERIFY and plain is not None and s.pending_offer is not None and s.offer_asked_last:
            shortcut = ("answer_offer", {"accept": plain})
        if shortcut:
            r = self.tools.execute(*shortcut)
            s.transcript.append({"role": "system", "text": f"code: {shortcut[0]}({json.dumps(shortcut[1])}) (plain answer)"})
            u = close_turn(self.tools, [r])
            self.messages.append({"role": "assistant", "content": u.text})
            return self._finish_turn([u], t_start)
        try:
            # One speaker per turn: if code speaks, LLM text from this turn is dropped (the LLM often narrates
            # its tool calls, e.g. "ok, adding 10", which would double-speak and can contradict code).
            # Otherwise only the LLM's last non-empty text is spoken.
            llm_text, code_u, any_tools = "", None, False
            for _ in range(3):
                resp = await self._llm(on_text)
                if resp.first_token_ms is not None:
                    s.latencies_ms.append(resp.first_token_ms)
                if resp.text.strip():
                    llm_text = resp.text
                if not resp.tool_calls:
                    break
                any_tools = True
                self.messages.append(resp.assistant_message)
                results: list[tuple] = [(tc, self.tools.execute(tc.name, tc.args)) for tc in resp.tool_calls]
                s.transcript.append({"role": "system", "text": "tools: " + "; ".join(
                    f"{tc.name}({json.dumps(tc.args, ensure_ascii=False)})" for tc in resp.tool_calls)})
                for tc, r in results:
                    payload = {"ok": r.ok, **r.info}
                    if not r.run_llm:
                        payload["spoken_by_code"] = True
                    self.messages.append({"role": "tool", "tool_call_id": tc.id, "content": json.dumps(payload, ensure_ascii=False)})
                if any(not r.run_llm for _, r in results):
                    code_u = close_turn(self.tools, [r for _, r in results])
                    break
            if code_u is not None:
                if llm_text.strip():
                    s.double_speak += 1
                    s.transcript.append({"role": "system", "text": f"LLM text dropped (code spoke): {llm_text}"})
                u = code_u
            elif llm_text.strip() and not s.order and CONFIRM_CLAIM.search(llm_text):
                s.transcript.append({"role": "system", "text": f"LLM claimed a confirmation; code spoke instead: {llm_text}"})
                u = close_turn(self.tools, [])           # re-asks the confirm question (or what is due)
            elif llm_text.strip() and not any_tools and ACTION_CLAIM.search(llm_text):
                s.transcript.append({"role": "system", "text": f"LLM claimed a change no tool made: {llm_text}"})
                u = Utterance(say(s.reply_lang, "unclear1"), "code")   # the retailer repeats; nothing is lost
            elif llm_text.strip():
                u = self._llm_utterance(llm_text)
            else:
                u = Utterance(say(s.reply_lang, "unclear1"), "code")
            self.messages.append({"role": "assistant", "content": u.text})
            out.append(u)
        except Exception as e:                                              # 10.4: apologise, callback, keep draft
            s.transcript.append({"role": "system", "text": f"LLM failure: {e!r}"})
            self.tools.event("callback", "resume order (technical failure)", self.now() + timedelta(minutes=30))
            s.state, s.outcome = CLOSE, s.outcome or "CALLBACK_SCHEDULED"
            out.append(Utterance(say(s.reply_lang, "llm_down"), "code"))
        if not self.tools.unclear_this_turn:
            s.unclear_turns = 0
        return self._finish_turn(out, t_start)

    def _finish_turn(self, out: list[Utterance], t_start: float) -> list[Utterance]:
        s = self.s
        for u in out:
            self._log_agent(u)
            if self.auto_spoken:
                self.on_spoken(u)
        self._turn_entry["turn_ms"] = round((time.perf_counter() - t_start) * 1000)
        if s.state == CLOSE:
            self.finish()
        return out

    def _llm_utterance(self, text: str) -> Utterance:
        s = self.s
        s.offer_asked_last = False                       # the LLM spoke last, not the offer
        spoken, fired = guard_text(text, allowed_amounts(self.data, s), s.reply_lang)
        if fired:
            s.transcript.append({"role": "system", "text": f"guard fired: {fired}; LLM said: {text}"})
            asked = s.transcript and DISCOUNT_ASK.search(" ".join(s.turn_finals or []))
            if "discount" in fired and asked and not self.tools.has_event("discount_request"):
                self.tools.event("discount_request", f"Retailer asked: {' '.join(s.turn_finals)}")   # LLM forgot to log it
        if spoken.rstrip().endswith("?") and s.pending_offer is not None and s.pending_offer.is_item:
            s.pending_offer = None                       # a yes now answers the LLM's question, not the offer
        return Utterance(spoken, "llm")

    def idle(self) -> Utterance | None:
        """User idle timeout (11): first prompt, then end the call."""
        s = self.s
        s.idle_prompts += 1
        if s.idle_prompts == 1:
            u = Utterance(say(s.reply_lang, "idle"), "code")
            self._log_agent(u)
            return u
        s.state, s.outcome = CLOSE, s.outcome or "NO_RESPONSE"
        self.finish()
        return None

    def hangup(self) -> None:
        s = self.s
        if s.ended:
            return
        if not s.order and s.cart:
            self.tools.event("callback", "resume order (call dropped)", self.now() + timedelta(minutes=30))
        s.state, s.outcome = CLOSE, s.outcome or "DROPPED"
        self.finish()

    def finish(self) -> dict:
        s = self.s
        if s.ended:
            return self.summary
        s.ended = True
        s.state = CLOSE
        outcome = s.outcome or ("ORDER_CONFIRMED" if s.order else "NO_ORDER")
        if s.order:
            outcome = "ORDER_CONFIRMED"
        s.outcome = outcome
        draft_id = None
        if not s.order and s.cart:                      # 7. fail safe: an unsent draft, never submitted
            draft_id = self.tools._write_order("DRAFT", None)["order_id"]
        lat = sorted(s.latencies_ms)
        self.summary = {
            "call_id": s.call_id, "retailer_id": s.rid, "outcome": outcome,
            "started_at": s.started_at.isoformat(), "ended_at": self.now().isoformat(),
            "languages_used": sorted(s.languages_used), "retailer_turns": s.retailer_turns,
            "order_id": s.order["order_id"] if s.order else None, "draft_order_id": draft_id,
            "skus_pitched": sorted(s.pitched), "skus_taken": sorted(s.order and [l["sku_id"] for l in s.order["lines"]] or []),
            "cross_sell": {"sku": s.cross_sell.sku if s.cross_sell else None, "offered": s.cross_sell_offered,
                           "accepted": s.cross_sell_accepted},
            "event_ids": [e["event_id"] for e in s.events], "callback_at": s.callback_at,
            "llm_first_token_ms": {"p50": round(statistics.median(lat)) if lat else None,
                                   "p95": round(lat[min(len(lat) - 1, int(0.95 * len(lat)))]) if lat else None},
            "double_speak": s.double_speak,
        }
        self.writer.write_call(self.summary, s.transcript)
        return self.summary
