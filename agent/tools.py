"""The 7 tools (design 9). Code decides; each code-spoken tool returns result lines and at most one question."""
from __future__ import annotations

import inspect
import re
from datetime import datetime, time, timedelta

from agent import say_templates as st
from agent.i18n import NUMBER_WORDS, _has, says_done, yes_check
from agent.state import (CLOSE, CLOSING_EVENTS, ORDER, READ_BACK, VERIFY, ALLOWED_TOOLS, Line, Offer, Question,
                         Session, ToolResult)
from data.loader import Data
from engine import cross_sell, qty_parser, sku_resolver
from engine.recommend import pitch_list, recommend
from output.writer import StockBook, Writer

EVENT_TYPES = {"callback", "complaint", "escalation", "dnc", "not_interested", "competitor_promo", "stocked_up",
               "product_request", "discount_request", "stockout_demand", "follow_up", "language_fallback", "unclear"}
OUTCOMES = {"ORDER_CONFIRMED", "NO_ORDER", "CALLBACK_SCHEDULED", "ESCALATED", "DNC_SET", "WRONG_PERSON",
            "NO_RESPONSE", "DROPPED"}
# Other companies' brands a retailer may name (product_request, never mapped to a Marico SKU). STT writes brand
# names in Latin or Devanagari, so both are listed.
OTHER_BRANDS = {"dabur": "dabur", "डाबर": "dabur", "bajaj": "bajaj", "बजाज": "bajaj", "emami": "emami",
                "इमामी": "emami", "patanjali": "patanjali", "पतंजलि": "patanjali", "himalaya": "himalaya",
                "हिमालया": "himalaya", "fortune": "fortune", "फॉर्च्यून": "fortune", "dhara": "dhara", "धारा": "dhara",
                "vatika": "vatika", "वाटिका": "vatika", "navratna": "navratna", "नवरत्न": "navratna",
                "indulekha": "indulekha", "इंदुलेखा": "indulekha", "kesh king": "kesh king", "केश किंग": "kesh king",
                "clinic plus": "clinic plus", "क्लिनिक प्लस": "clinic plus", "dove": "dove", "डव": "dove"}
MARICO_BRAND_WORDS = {"parachute": ["parachute", "parashut", "parashoot", "पैराशूट", "पेराशूट"], "saffola": ["saffola", "सफोला", "सफ़ोला"],
                      "nihar": ["nihar", "निहार"], "livon": ["livon", "लिवॉन", "लिवोन"],
                      "set": ["set wet", "setwet", "सेट वेट", "सेटवेट"]}
VERIFIED_ROLES = {"owner", "manager", "staff_authorised"}
SOURCES = {"retailer_request", "replenishment", "alternative", "cross_sell"}


SPOKEN_NUM = {**{k: v for k, v in qty_parser.WORD_NUM.items() if k not in ("a", "an")}, **NUMBER_WORDS}
_E = r"(?![\wऀ-ॣ०-ॿ])"      # end of word in Latin or Devanagari (\b is unreliable around Devanagari vowel signs)
PACK_SIZE = re.compile(r"\d+(?:\.\d+)?\s*(ml|g|gm|gms|kg|l|lt|ltr|litre|litres|liter|liters|मिलीलीटर|मिली|एमएल|"
                       r"ग्राम|लीटर|लिटर|किलो|केजी)" + _E, re.I)
HUMAN_ASK = re.compile(r"insaan|insan|human|real person|kisi (aadmi|vyakti)|sales (wale|wala|person|team) se|"
                       r"manager se|इंसान|सेल्स वाले से|मैनेजर से", re.I)
THAT_ONE = re.compile(r"(?<![\wऀ-ॣ०-ॿ])(usme|usmein|usi mein|isme|ismein|उसमें|उसी में|इसमें|that one|same one)"
                      r"(?![\wऀ-ॣ०-ॿ])", re.I)
STOCK_OUT = re.compile(r"khatam|khatm|khtam|finished|khali|nahi bacha|ख़त्म|खत्म|खाली|नहीं बचा", re.I)
STOCK_FULL = re.compile(r"sab (bache|bacha|pada|pade|rakha)|sabhi bache|nahi bik|nahin bik|not sold|sab के सब|"
                        r"(सब|सभी) (बचे|बचा|पड़ा|पड़े|रखा)|नहीं बिक|नहीं बिका|नहीं बिके|stock (full|pada)", re.I)


def spoken_numbers(text: str) -> set[int]:
    """Quantities in someone's words (pack sizes like "500 ml" are not quantities)."""
    t = PACK_SIZE.sub(" ", text.lower())
    num = "|".join(sorted(map(re.escape, SPOKEN_NUM), key=len, reverse=True))
    t = re.sub(rf"(\d+|{num})\s*({qty_parser.BOX_UNITS}|बॉक्स|डिब्बा|डब्बा|पेटी){_E}", " ", t)   # a box count is not pieces
    nums = {int(x) for x in re.findall(r"\d+", t)}
    nums |= {SPOKEN_NUM[w] for w in re.findall(r"[^\s,.!?।]+", t) if w in SPOKEN_NUM}
    if "dozen" in t or "darjan" in t or "दर्जन" in t:
        nums |= {6, 12} | {12 * n for n in nums}
    return nums


def said_total(heard: str, n: int) -> bool:
    """The retailer's own words make N a new total: "40 kar do", "kul 40", "total 40", "make it 40"."""
    return re.search(rf"(?<!\d){n}\s*(kar|karo|kardo|kijiye|rakho|rakh do|कर|करो|कीजिए|रखो|रख दो){_E}|"
                     rf"(?<![\wऀ-ॣ०-ॿ])(kul|total|make it|कुल|टोटल)\s*{n}(?!\d)", heard) is not None


def resolve_time(text: str, now: datetime) -> datetime:
    """'after 5 PM' -> 17:00 today (or tomorrow if past); 'tomorrow morning' -> 10:00 tomorrow."""
    t = (text or "").lower()
    day = now.date() + timedelta(days=1) if re.search(r"tomorrow|kal", t) else now.date()
    if re.search(r"next week|agle hafte", t):
        day = now.date() + timedelta(days=7)
    hour, minute = None, 0
    m = re.search(r"(\d{1,2})(?::(\d{2}))?\s*(am|pm|a\.m\.|p\.m\.)?", t)
    if m:
        hour, minute = int(m.group(1)), int(m.group(2) or 0)
        ampm = (m.group(3) or "").replace(".", "")
        if ampm == "pm" and hour < 12:
            hour += 12
        elif not ampm and 1 <= hour <= 8:          # "5 baje" during business hours means 5 PM
            hour += 12
    elif "morning" in t:
        hour = 10
    elif "afternoon" in t:
        hour = 14
    elif "evening" in t:
        hour = 17
    m2 = re.search(r"in (\d+) (hour|hours|minute|minutes)", t)
    if m2:
        n = int(m2.group(1))
        return now + (timedelta(hours=n) if m2.group(2).startswith("hour") else timedelta(minutes=n))
    if hour is None and day == now.date():
        return now + timedelta(hours=2)
    if hour is None:
        hour = now.hour
    hour = min(max(hour, 9), 20)                     # never outside 09:00-21:00
    when = datetime.combine(day, time(hour, minute), tzinfo=now.tzinfo)
    if when <= now:
        when += timedelta(days=1)
    return when


class Tools:
    def __init__(self, s: Session, data: Data, stock: StockBook, writer: Writer, now):
        self.s, self.data, self.stock, self.writer, self.now = s, data, stock, writer, now
        self.r = data.retailers[s.rid]
        self.hist = set(self.r.history)
        self.unclear_this_turn = False
        self.read_back_this_turn = False

    # ---------- helpers ----------
    @property
    def lang(self) -> str:
        return self.s.reply_lang

    def say(self, key: str, **kw) -> str:
        return st.say(self.lang, key, **kw)

    def p(self, sku):
        return self.data.products[sku]

    def short(self, sku) -> str:
        return sku_resolver.short_label(self.p(sku))

    def unit(self, sku) -> str:
        return st.unit_word(self.lang, self.p(sku).unit)

    def avail(self, sku) -> int:
        return self.stock.available(self.s.rid, sku)

    def event(self, etype: str, details: str, due_at: datetime | None = None) -> dict:
        ev = {"event_id": None, "call_id": self.s.call_id, "retailer_id": self.s.rid,
              "distributor_id": self.r.distributor, "type": etype, "details": details,
              "due_at": due_at.isoformat() if due_at else None, "created_at": self.now().isoformat()}
        ev = self.writer.write_event(ev, self.s.started_at.strftime("%Y%m%d"))
        self.s.events.append(ev)
        return ev

    def has_event(self, *types) -> bool:
        return any(e["type"] in types for e in self.s.events)

    def spoken_time(self, when: datetime) -> str:
        h, m = when.hour, when.minute
        h12 = h % 12 or 12
        days = (when.date() - self.now().date()).days
        if self.lang == "hi":
            part = "सुबह" if h < 12 else "दोपहर" if h < 16 else "शाम"
            t = f"{part} {h12}" + (f":{m:02d}" if m else "")
        else:
            t = f"{h12}" + (f":{m:02d}" if m else "") + (" AM" if h < 12 else " PM")
        if days == 0:
            return self.say("today_at", t=t)
        if days == 1:
            return self.say("tomorrow_at", t=t)
        return self.say("date_at", d=when.strftime("%d %b"), t=t)

    def done_line(self, sku: str, qty: int, existed: bool) -> str:
        if self.s.state == READ_BACK:
            return self.say("rb_ok")
        key = "done_now" if existed else "done"
        return self.say(key, item=self.short(sku), qty=qty, unit=self.unit(sku))

    def set_line(self, sku: str, qty: int, source: str) -> list[str]:
        """Write a cart line after a final stock check; returns the result lines."""
        a = self.avail(sku)
        if a == 0:
            return [self.say("oos", item=self.short(sku))]
        qty = min(qty, a)
        existed = sku in self.s.cart
        src = self.s.cart[sku].source if existed else source
        self.s.cart[sku] = Line(sku, qty, src)
        self.s.cart_version += 1
        return [self.done_line(sku, qty, existed)]

    def cart_total(self) -> int:
        return sum(ln.qty * self.p(ln.sku).price for ln in self.s.cart.values())

    def readback_question(self) -> Question:
        parts = [self.say("rb_line", item=self.p(ln.sku).label, qty=ln.qty, unit=self.unit(ln.sku),
                          value=st.inr(ln.qty * self.p(ln.sku).price)) for ln in self.s.cart.values()]
        text = self.say("readback", lines="। ".join(parts) if self.lang == "hi" else ". ".join(parts),
                        total=st.inr(self.cart_total()))
        return Question(text, Offer("confirm", text), is_summary=True)

    def confirm_short_question(self) -> Question:
        text = self.say("confirm_short")
        return Question(text, Offer("confirm", text))

    def opener_question(self) -> Question:
        if not self.s.pitch:
            return Question(self.say("opener_nohist"))
        rec = self.s.pitch[0]
        self.s.pitched.add(rec.sku)
        last = self.r.history[rec.sku].last_qty
        return Question(self.say("opener", item=self.short(rec.sku), last=last))

    def next_pitch(self) -> Question | None:
        s = self.s
        if s.no_more_pitches:
            return None
        picks = []
        for rec in s.pitch:
            if rec.sku in s.pitched or rec.sku in s.cart:
                continue
            q = min(rec.capped_qty, self.avail(rec.sku))
            s.pitched.add(rec.sku)
            if q > 0:
                picks.append((rec.sku, q))
            if len(picks) == 2:
                break
        if not picks:
            return None
        if len(picks) == 1:
            text = self.say("pitch_one", a=self.short(picks[0][0]), qa=picks[0][1])
        else:
            text = self.say("pitch_two", a=self.short(picks[0][0]), qa=picks[0][1], b=self.short(picks[1][0]),
                            qb=picks[1][1])
        return Question(text, Offer("pitch", text, [("set", sku, q, "replenishment") for sku, q in picks]))

    def ask_which(self, cands: list[str]) -> str:
        cands = cands[:3]
        if cands[0] in self.hist:
            others = f" {self.say('or')} ".join(self.short(c) for c in cands[1:])
            return self.say("ask_which_hist", hist=self.short(cands[0]), others=others)
        opts = ", ".join(self.short(c) for c in cands[:-1]) + f" {self.say('or')} " + self.short(cands[-1])
        return self.say("ask_which", options=opts)

    def find_alternative(self, sku: str) -> str | None:
        p = self.p(sku)
        size = p.pack_amount[0]
        same = [q for q in self.data.products.values() if q.name == p.name and q.sku != sku and self.avail(q.sku) > 0]
        if same:
            return min(same, key=lambda q: (abs(q.pack_amount[0] - size), q.sku)).sku
        fam = [q for q in self.data.products.values() if q.brand == p.brand and q.category == p.category
               and q.sku != sku and self.avail(q.sku) > 0]
        if fam:
            return min(fam, key=lambda q: (abs(q.pack_amount[0] - size), q.sku)).sku
        return None

    # ---------- dispatch ----------
    def execute(self, name: str, args: dict) -> ToolResult:
        allowed = ALLOWED_TOOLS[self.s.state]
        if allowed is not None and name not in allowed:
            return ToolResult(ok=False, run_llm=True, info={"error": f"{name} is not allowed in state {self.s.state}"})
        fn = getattr(self, "t_" + name, None)
        if fn is None:
            return ToolResult(ok=False, run_llm=True, info={"error": f"unknown tool {name}"})
        params = inspect.signature(fn).parameters
        args = {k: v for k, v in (args or {}).items() if k in params}     # LLMs sometimes add stray arguments
        try:
            return fn(**args)
        except TypeError as e:
            return ToolResult(ok=False, run_llm=True, info={"error": f"bad arguments: {e}"})

    # ---------- verify_identity ----------
    def t_verify_identity(self, confirmed_shop: bool = False, role: str = "owner") -> ToolResult:
        s = self.s
        if s.verified:
            return ToolResult(ok=True, run_llm=True, info={"note": "already verified"})
        if role == "wrong_number":
            s.state = CLOSE
            s.outcome = "WRONG_PERSON"
            return ToolResult(ok=True, lines=[self.say("wrong_person")])
        if confirmed_shop and role in VERIFIED_ROLES:
            s.verified = True
            s.state = ORDER
            s.pitch = pitch_list(self.data, s.rid)
            s.cross_sell = cross_sell.resolve(self.data, s.rid)
            return ToolResult(ok=True, lines=[self.say("thanks")], question=self.opener_question())
        if role == "staff_not_authorised":
            return ToolResult(ok=False, run_llm=True, info={
                "verified": False, "instruction": "Not verified. Ask to speak to the owner or manager, or offer a "
                "callback (log_event callback). Share nothing about orders or history."})
        return ToolResult(ok=False, run_llm=True, info={
            "verified": False, "instruction": "Not verified. Politely confirm the shop name once more. "
            "If it is the wrong shop, call verify_identity(false, 'wrong_number')."})

    # ---------- set_item ----------
    def t_set_item(self, product_text: str = "", qty_text: str = "", source: str | None = None) -> ToolResult:
        s = self.s
        cs_offer = s.pending_offer if s.pending_offer is not None and s.pending_offer.kind == "cross_sell" else None
        self.clear_offer()
        res = sku_resolver.resolve(self.data, product_text, self.hist)
        q = qty_parser.parse(qty_text)
        heard = " ".join(s.turn_finals or []).lower()
        if (THAT_ONE.search(heard) and s.last_sku and s.last_sku in s.cart and res.sku != s.last_sku
                and not any(_has(heard, w) for ws in MARICO_BRAND_WORDS.values() for w in ws)):
            res = sku_resolver.Resolution([s.last_sku], True)   # "aur 5 add karo usme" -> the line just ordered
        other = next((name for w, name in OTHER_BRANDS.items() if _has(heard, w)), None)
        if other and res.candidates and not any(_has(heard, w) for w in self.brand_words(res.candidates)):
            res = sku_resolver.Resolution([], False)            # "Dabur honey" must not become Saffola Honey
            product_text = f"{product_text} (retailer said {other.title()})"
        if heard and q.kind in ("set", "bare", "have_unknown") and not spoken_numbers(heard) and STOCK_FULL.search(heard):
            q = qty_parser.parse("have plenty")              # "sab bache hain, nahi bike": unsold, nothing to reorder
        elif heard and q.kind in ("set", "bare") and not spoken_numbers(heard) and STOCK_OUT.search(heard):
            q = qty_parser.parse("have 0")                   # "khatam ho raha hai" is shelf stock, not an order
        elif heard and q.kind in ("set", "bare", "add", "remove") and q.n is not None and q.volume is None:
            last_agent = next((e["text"] for e in reversed(s.transcript) if e["role"] == "agent"), "")
            recent = [e["text"] for e in s.transcript if e["role"] == "retailer"][-2:]   # "which one?" -> "Jasmine"
            if q.n not in spoken_numbers(" ".join([heard, last_agent, *recent])):
                s.transcript.append({"role": "system", "text": f"quantity {q.n} was not said; asking instead"})
                q = qty_parser.parse("")                     # never guess a quantity (design 10.1): code asks
        if not res.candidates:
            self.event("product_request", f"Asked for '{product_text}' (not in catalogue)")
            return ToolResult(ok=False, lines=[self.say("not_found")], info={"error": "not in catalogue"})
        if res.sku is None:
            sku_q = self.ask_which(res.candidates)
            qty_q = None
            if q.kind == "ask_box":
                qty_q = (self.say("ask_box", n=q.box_count, boxword=self.say("boxword"), unit=st.unit_word(self.lang, "piece"))
                         if q.box_count else self.say("ask_box_nocount", unit=st.unit_word(self.lang, "piece")))
            elif q.kind in ("ask_vague", "none") and q.raw:
                qty_q = self.say("ask_qty", item="").strip()
            text = self.say("ask_combined", sku_q=sku_q, qty_q=qty_q) if qty_q else sku_q
            return ToolResult(ok=False, question=Question(text), info={"needs": "which product", "options": res.candidates[:3]})
        sku = res.sku
        p = self.p(sku)
        src = source if source in SOURCES else ("replenishment" if sku in s.pitched else "retailer_request")
        line = s.cart.get(sku)
        cur = line.qty if line else 0

        # Shelf stock answers (7.1).
        if q.kind == "have_plenty":
            s.pitched.add(sku)
            return ToolResult(ok=True, lines=[self.say("not_needed")], info={"due": False})
        if q.kind in ("have", "have_unknown"):
            s.pitched.add(sku)
            if sku not in self.hist:
                return ToolResult(ok=False, question=Question(self.say("ask_qty", item=self.short(sku))))
            if q.kind == "have":
                s.have[sku] = q.n
                rec = recommend(self.data, s.rid, sku, have=q.n)
                if not rec.due:
                    return ToolResult(ok=True, lines=[self.say("not_needed")], info={"due": False})
            else:
                rec = recommend(self.data, s.rid, sku)
            qty = min(rec.capped_qty, self.avail(sku))
            if qty <= 0:
                return self._out_of_stock(sku, None)
            if q.kind == "have_unknown":
                text = self.say("have_unknown_offer", qty=qty)
            elif q.n == 0:
                text = self.say("have_zero_offer", qty=qty)
            else:
                text = self.say("have_offer", have=q.n, qty=qty)
            return ToolResult(ok=True, question=Question(text, Offer("have", text, [("set", sku, qty, "replenishment")])),
                              info={"offered_qty": qty})

        # Work out the requested total.
        n = q.n
        if q.volume is not None:
            amt, base = p.pack_amount
            n = qty_parser.volume_to_units(q.volume, amt)
            if n is None:
                return ToolResult(ok=False, question=Question(self.say("ask_volume", item=p.name, pack=p.pack)))
        if self.avail(sku) == 0 and not (q.kind == "set" and n == 0) and q.kind != "remove":
            return self._out_of_stock(sku, n if q.kind in ("set", "bare", "add") else None)
        if q.kind == "ask_box":
            unit = self.unit(sku)
            text = (self.say("ask_box", n=q.box_count, boxword=self.say("boxword"), unit=unit) if q.box_count
                    else self.say("ask_box_nocount", unit=unit))
            return ToolResult(ok=False, question=Question(text), info={"needs": "quantity in pieces"})
        if q.kind == "ask_vague":
            if sku in self.hist:
                text = self.say("ask_vague_hist", last=self.r.history[sku].last_qty)
            else:
                text = self.say("ask_qty", item=self.short(sku))
            return ToolResult(ok=False, question=Question(text), info={"needs": "exact quantity"})
        if q.kind == "none":
            return ToolResult(ok=False, question=Question(self.say("ask_qty", item=self.short(sku))), info={"needs": "quantity"})
        if q.kind == "same_last":
            if sku not in self.hist:
                return ToolResult(ok=False, question=Question(self.say("ask_qty", item=self.short(sku))))
            n, kind = self.r.history[sku].last_qty, "set"
        else:
            kind = q.kind
        if kind == "add":
            target = cur + n
        elif kind == "remove":
            target = cur - n
        elif kind == "bare" and line and n != cur and said_total(heard, n):
            target = n                               # the LLM sent "40", the retailer said "40 kar do"
        elif kind == "bare" and line and n != cur:
            if sku not in s.bare_asked:
                s.bare_asked.add(sku)
                return ToolResult(ok=False, question=Question(self.say("ask_bare", n=n)), info={"needs": "add or total"})
            target = n
        else:
            target = n

        if target <= 0:
            if line:
                del s.cart[sku]
                s.cart_version += 1
                return ToolResult(ok=True, lines=[self.say("rb_ok") if s.state == READ_BACK else self.say("removed", item=self.short(sku))])
            return ToolResult(ok=True, lines=[])
        if target < p.moq:
            target = p.moq
        a = self.avail(sku)
        if target > a:
            short = target - a
            text = self.say("stock_limit", avail=a, short=short)
            return ToolResult(ok=False, question=Question(text, Offer("stock_limit", text, [
                ("set", sku, a, src), ("follow_up", sku, short)])), info={"available": a})
        cs_act = next((a for a in cs_offer.actions if a[0] == "set" and a[1] == sku), None) if cs_offer else None
        if cs_act:                                   # "haan, 6 bhej do" to the cross-sell = accepting it
            src = cs_act[3]
        s.cart[sku] = Line(sku, target, line.source if line else src)
        s.cart_version += 1
        s.last_sku = sku
        res_ = ToolResult(ok=True, lines=[self.done_line(sku, target, line is not None)],
                          info={"sku": sku, "qty": target, "line_value": target * p.price})
        if cs_act:
            s.cross_sell_accepted = True
            res_.question = self.read_back_once()
        return res_

    def _out_of_stock(self, sku: str, qty: int | None) -> ToolResult:
        s = self.s
        self.event("stockout_demand", f"{self.p(sku).label} requested{f' x {qty}' if qty else ''}; out of stock at {self.r.distributor}")
        if sku in s.alt_offered:
            return ToolResult(ok=False, lines=[self.say("oos", item=self.short(sku))])
        s.alt_offered.add(sku)
        alt = self.find_alternative(sku)
        if alt is None:
            return ToolResult(ok=False, lines=[self.say("oos", item=self.short(sku))])
        price = self.p(alt).price
        if qty:
            q = min(qty, self.avail(alt))
            text = self.say("oos_alt", item=self.short(sku), alt=self.short(alt), qty=q, price=price)
            return ToolResult(ok=False, question=Question(text, Offer("alternative", text, [("set", alt, q, "alternative")])),
                              info={"out_of_stock": sku, "alternative": alt})
        text = self.say("oos_alt_noqty", item=self.short(sku), alt=self.short(alt), price=price)
        return ToolResult(ok=False, question=Question(text), info={"out_of_stock": sku, "alternative": alt})

    # ---------- remove_item ----------
    def t_remove_item(self, product_text: str = "") -> ToolResult:
        s = self.s
        self.clear_offer()
        if not s.cart:
            return ToolResult(ok=False, lines=[self.say("not_in_cart", item=product_text)])
        res = sku_resolver.resolve(self.data, product_text, self.hist, restrict=set(s.cart))
        if not res.candidates:
            offered = sku_resolver.resolve(self.data, product_text, self.hist).candidates
            if offered and set(offered) & s.pitched:          # "Nihar nahi chahiye": declining an offer, not a removal
                done = s.state == ORDER and says_done(" ".join(s.turn_finals or []))
                return ToolResult(ok=True, lines=[self.say("rb_ok")], question=self.read_back_once() if done else None)
            return ToolResult(ok=False, lines=[self.say("not_in_cart", item=product_text)])
        if res.sku is None:
            return ToolResult(ok=False, question=Question(self.ask_which(res.candidates)))
        del s.cart[res.sku]
        s.cart_version += 1
        line = self.say("rb_ok") if s.state == READ_BACK else self.say("removed", item=self.short(res.sku))
        return ToolResult(ok=True, lines=[line])

    # ---------- answer_offer ----------
    def brand_words(self, skus: list[str]) -> set[str]:
        return {w for k in skus for w in MARICO_BRAND_WORDS.get(self.p(k).brand.lower().split()[0], [])}

    def clear_offer(self) -> None:
        """set_item / remove_item clear the pending offer, except the confirm offer: it stays while the read-back
        is current (design 9.2); if the cart changes, the gate's read-back check catches it."""
        if self.s.pending_offer is not None and self.s.pending_offer.kind != "confirm":
            self.s.pending_offer = None

    def t_answer_offer(self, accept: bool = True) -> ToolResult:
        s = self.s
        off = s.pending_offer
        if off is None and s.state == READ_BACK and s.cart and s.readback_version == s.cart_version:
            off = Offer("confirm", self.say("confirm_short"))          # the confirm offer stays (design 9.2)
        if off is None and not accept and s.cart and s.state == ORDER and says_done(" ".join(s.turn_finals or [])):
            return ToolResult(ok=True, lines=[self.say("rb_ok")], question=self.read_back_once())   # "nahi, bas"
        if off is None:
            return ToolResult(ok=False, run_llm=True, info={
                "error": "No offer is pending. Reply to the retailer yourself, or call set_item for exactly what they asked."})
        s.pending_offer = None
        if off.kind == "confirm":
            return self._confirm(accept)
        if not accept:
            if off.kind == "cross_sell":
                return ToolResult(ok=True, lines=[self.say("cs_no")], question=self.readback_question())
            if s.cart and s.state == ORDER and says_done(" ".join(s.turn_finals or [])):
                return ToolResult(ok=True, lines=[self.say("rb_ok")], question=self.read_back_once())   # "nahi, bas"
            return ToolResult(ok=True, lines=[self.say("rb_ok")])
        lines = []
        for act in off.actions:
            if act[0] == "set":
                _, sku, qty, src = act
                lines += self.set_line(sku, qty, src)
            elif act[0] == "follow_up":
                _, sku, short = act
                self.event("follow_up", f"{short} more {self.p(sku).label} wanted; only {self.avail(sku)} available now")
        if off.kind == "cross_sell":
            s.cross_sell_accepted = True
            return ToolResult(ok=True, lines=lines, question=self.readback_question())
        return ToolResult(ok=True, lines=lines)

    def _confirm(self, accept: bool) -> ToolResult:
        s = self.s
        if not accept:
            return ToolResult(ok=True, question=Question(self.say("confirm_no")))
        if s.order:                                                     # 5. idempotent
            return ToolResult(ok=True, lines=[self.say("confirmed")])
        if not s.cart:                                                  # 1. cart not empty
            s.state = ORDER
            return ToolResult(ok=False, question=Question(self.say("cart_empty")))
        if s.readback_version != s.cart_version:                        # 2. read-back is current
            return ToolResult(ok=False, question=self.readback_question(), info={"gate": "read-back not current"})
        heard = " ".join(s.turn_finals)                                 # 3. the retailer's own words
        if yes_check(heard, self.lang) is False:
            text = self.say("gate_retry")
            return ToolResult(ok=False, question=Question(text, Offer("confirm", text)), info={"gate": "no clear yes"})
        changed = []                                                    # 4. live stock re-check
        for sku, ln in list(s.cart.items()):
            a = self.avail(sku)
            if ln.qty > a:
                if a == 0:
                    del s.cart[sku]
                    changed.append(self.say("stock_gone", item=self.short(sku)))
                else:
                    ln.qty = a
                    changed.append(self.say("stock_changed", item=self.short(sku), n=a))
        if changed:
            s.cart_version += 1
            if not s.cart:
                s.state = ORDER
                return ToolResult(ok=False, lines=changed, question=Question(self.say("cart_empty")))
            return ToolResult(ok=False, lines=changed, question=self.readback_question())
        self._write_order("CONFIRMED", heard)
        s.state = CLOSE
        s.outcome = "ORDER_CONFIRMED"
        return ToolResult(ok=True, lines=[self.say("confirmed")], info={"order_id": s.order["order_id"]})

    def order_record(self, status: str, heard: str | None) -> dict:
        s = self.s
        lines = [{"sku_id": ln.sku, "product": self.p(ln.sku).name, "pack_size": self.p(ln.sku).pack,
                  "qty_units": ln.qty, "unit_price_inr": self.p(ln.sku).price,
                  "line_value_inr": ln.qty * self.p(ln.sku).price, "source": ln.source} for ln in s.cart.values()]
        return {"order_id": None, "call_id": s.call_id, "retailer_id": s.rid, "distributor_id": self.r.distributor,
                "language": self.r.language, "lines": lines, "order_value_inr": sum(x["line_value_inr"] for x in lines),
                "pricing_basis": "Distributor_Billing_Price_INR", "confirmation_status": status,
                "confirmed_transcript": heard, "readback_count": s.readback_count,
                "created_at": self.now().isoformat()}

    def _write_order(self, status: str, heard: str | None) -> dict:
        order = self.writer.write_order(self.order_record(status, heard), self.s.started_at.strftime("%Y%m%d"))
        if status == "CONFIRMED":
            self.s.order = order
            self.stock.reserve(self.s.rid, order["lines"])
        return order

    # ---------- read_back ----------
    def cross_sell_question(self) -> Question | None:
        s, cs = self.s, self.s.cross_sell
        if s.cross_sell_offered or cs is None or cs.sku is None or not s.cart:
            return None
        if cs.sku in s.cart or self.has_event("complaint", "callback"):
            return None
        qty = min(cs.qty, self.avail(cs.sku))
        if qty <= 0:
            return None
        s.cross_sell_offered = True
        p = self.p(cs.sku)
        kw = dict(item=self.short(cs.sku), price=p.price, mrp=p.mrp, qty=qty, unit=self.unit(cs.sku))
        if cs.kind == "due":
            text = self.say("cs_due", **kw)
        elif cs.reason == "trade-up":
            text = self.say("cs_tradeup", **kw)
        else:
            fam = next((f for f in cross_sell.FAMILIES.values() if cs.sku in f), [])
            sellers = [self.p(x).brand for x in fam if x in self.hist]
            text = self.say("cs_new_family", seller=sellers[0], **kw) if sellers else self.say("cs_new", **kw)
        return Question(text, Offer("cross_sell", text, [("set", cs.sku, qty, "cross_sell")]))

    def t_read_back(self) -> ToolResult:
        s = self.s
        if not s.cart:
            return ToolResult(ok=False, run_llm=True, info={
                "error": "The cart is empty. Ask what they need, or call end_call('NO_ORDER') if they want nothing."})
        return ToolResult(ok=True, question=self.read_back_once())

    def read_back_once(self) -> Question | None:
        """The read-back step (cross-sell offer, else the summary), at most once per retailer turn."""
        if self.read_back_this_turn:
            return None
        self.read_back_this_turn = True
        return self.cross_sell_question() or self.readback_question()

    # ---------- log_event ----------
    def t_log_event(self, type: str = "", details: str = "", time_text: str | None = None) -> ToolResult:
        s = self.s
        etype = type
        if etype not in EVENT_TYPES:
            return ToolResult(ok=False, run_llm=True, info={"error": f"unknown event type {etype}"})
        if etype == "unclear":
            self.unclear_this_turn = True
            s.unclear_turns += 1
            key = "unclear1" if s.unclear_turns < 2 else "unclear2"
            return ToolResult(ok=True, question=Question(self.say(key)))
        if etype == "callback" and HUMAN_ASK.search(" ".join(s.turn_finals or [])):
            etype = "escalation"                       # "insaan se baat karni hai" is an escalation, not a callback
        if etype == "callback":
            when = resolve_time(time_text or details, self.now())
            self.event("callback", details or "callback requested", when)
            s.callback_at = when.isoformat()
            s.state = CLOSE
            s.outcome = s.outcome or "CALLBACK_SCHEDULED"
            return ToolResult(ok=True, lines=[self.say("callback", when=self.spoken_time(when))], info={"due_at": when.isoformat()})
        if etype == "complaint":
            self.event("complaint", details)
            self.event("escalation", f"Auto-escalated complaint: {details}")
            return ToolResult(ok=True, run_llm=True, code_line=self.say("complaint"), info={
                "logged": "complaint + escalation", "instruction": "Acknowledge briefly and ask whether to continue today's order."})
        if etype == "escalation":
            self.event("escalation", details or "Retailer asked for a human")
            s.state = CLOSE
            s.outcome = "ESCALATED"
            return ToolResult(ok=True, lines=[self.say("escalation")])
        if etype == "dnc":
            self.event("dnc", details or "Retailer asked not to be called again")
            self.r.dnc = True
            self.writer.set_dnc(s.rid, self.now())
            s.state = CLOSE
            s.outcome = "DNC_SET"
            return ToolResult(ok=True, lines=[self.say("dnc")])
        if etype == "not_interested":
            self.event("not_interested", details or "Declined to order")
            s.state = CLOSE
            s.outcome = s.outcome or "NO_ORDER"
            return ToolResult(ok=True, lines=[self.say("not_interested")])
        self.event(etype, details)
        if etype == "stocked_up":
            s.no_more_pitches = True
        info = {"logged": etype}
        code_line = None
        if etype == "discount_request":
            code_line = self.say("discount")
            info["instruction"] = "Say you can't give a discount (billing price only) and offer a sales-team callback."
        return ToolResult(ok=True, run_llm=True, code_line=code_line, info=info)

    # ---------- end_call ----------
    def t_end_call(self, outcome: str = "NO_ORDER") -> ToolResult:
        s = self.s
        if outcome not in OUTCOMES:
            return ToolResult(ok=False, run_llm=True, info={"error": f"unknown outcome {outcome}"})
        if outcome == "ORDER_CONFIRMED" and not s.order:
            return ToolResult(ok=False, run_llm=True, info={"error": "No confirmed order: use answer_offer on the read-back first."})
        if s.order and outcome != "ORDER_CONFIRMED":
            return ToolResult(ok=False, run_llm=True, info={"error": "An order was confirmed; the outcome is ORDER_CONFIRMED."})
        already = s.state == CLOSE
        s.state = CLOSE
        s.outcome = s.outcome or outcome
        if already:
            return ToolResult(ok=True, lines=[])
        return ToolResult(ok=True, lines=[self.say("not_interested" if outcome == "NO_ORDER" else "thanks")])
