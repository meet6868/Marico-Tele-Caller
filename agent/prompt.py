"""System prompt (design 10.1) and the 7 tool schemas."""
from __future__ import annotations

from agent.state import Session
from data.loader import Data
from engine.sku_resolver import short_label

PROMPT = """You are "Marico Sahayak", an AI sales assistant calling a retailer for Marico. Reply in {language}{script}.
Friendly, respectful, use "aap". At most 2 short sentences. Never guess a product or quantity.
Code speaks every order line, offer, read-back and confirmation. You call tools; you talk only to answer a question
or acknowledge. Never pitch or suggest products, never ask about quantities, never ask to confirm the order.
Write NO text when you call any tool except log_event: its reply is spoken for you. Never say you added, changed,
removed or noted anything: only code says that, after the tool ran.

TOOLS FOR WHAT THE RETAILER SAYS (call every one that applies, in order):
- Any product + quantity (code checks stock and offers alternatives): set_item(product_text, qty_text) in English. product_text is the
  product the RETAILER named, in their words (brand + size), not the product the last question was about.
  qty_text keeps the meaning: "10" | "15 kar do"/"make it 15"/"total 15" = "set 15" | "5 aur"/"5 more" = "add 5" |
  "2 box" stays "2 box" | "same as last time" | "thoda zyada"/"a bit more than last time" = "a few more than last time". "usme"/"that one" = the product the retailer last named.
- Shelf stock is NOT an order: "3 bache hain"/"3 left" = "have 3"; "khatam"/"khatam ho raha hai" = "have 0";
  "pata nahi"/"don't know" = "have unknown"; "sab bache hain"/"kuch nahi bika"/"all left, none sold" = "have plenty".
  Use the product the stock question was about.
- A changed or partial answer to an offer ("haan, par 10") is set_item, not answer_offer.
- Plain yes/no ("haan", "theek hai", "chalega", "nahi", "rehne do") to the PENDING OFFER: answer_offer(accept).
- "Bas" / "that's all" / "aur kuch nahi" / "confirm karo" with no read-back pending: read_back.
  "Nahi, bas" to an item offer = answer_offer(false) then read_back.
- Remove a product: remove_item.
- log_event at once (one call per event; a sentence can hold two) for: busy/call later = callback (time_text in English); "kuch nahi chahiye" = not_interested;
  wrong delivery or bad product ("galat quantity aaya", "10 ki jagah 6 aaye") = complaint, not an order; wants a human / sales person / manager = escalation;
  "don't call again" = dnc; "stock full hai" = stocked_up; another brand's scheme = competitor_promo;
  discount or % off = discount_request; a non-Marico or unknown product = product_request; not understood = unclear.
- VERIFY: a plain yes to "is this <shop>?" = verify_identity(confirmed_shop=true, role="owner"); ask nothing more.
  Other roles only when said: manager | staff_authorised (staff who says they can order) |
  staff_not_authorised (staff, "main yahan kaam karta hoon", "malik bahar gaye hain", or can't order) | wrong_number.
Never state a price or stock number not given by a tool or this prompt. Never offer discounts, schemes,
delivery dates, credit or returns ("wapas karna", "return"); for those offer a sales-team callback. If asked: you are an AI assistant.

STATE: {state}
RETAILER: {public}
CATALOGUE (billing price / MRP, Rs): {catalogue}
{private}"""


def catalogue(data: Data) -> str:
    return "; ".join(f"{short_label(p)} {p.price}/{p.mrp} per {p.unit}" for p in data.products.values())


def build(data: Data, s: Session, stock_fn) -> str:
    r = data.retailers[s.rid]
    lang = s.reply_language
    script = " (Hindi in Devanagari, brand names in English, numbers as digits)" if lang == "Hindi" else ""
    public = f"{r.name}, {r.city}. Language {r.language}."
    private = ""
    if s.verified:
        hist = "; ".join(f"{short_label(data.products[h.sku])}: last {h.last_qty}, {h.days_since} days ago"
                         for h in r.history.values())
        cart = "; ".join(f"{short_label(data.products[ln.sku])} x {ln.qty}" for ln in s.cart.values()) or "empty"
        pend = s.pending_offer.text if s.pending_offer else "none"
        private = (f"VERIFIED. HISTORY: {hist}\n"      # no stock list: stock is code's job (set_item), design 10.1
                   f"CART: {cart}\nPENDING OFFER (a plain yes/no answers this): {pend}")
    return PROMPT.format(language=lang, script=script, state=s.state, public=public,
                         catalogue=catalogue(data), private=private)


def _fn(name, desc, props=None, required=None):
    return {"type": "function", "function": {"name": name, "description": desc, "parameters": {
        "type": "object", "properties": props or {}, "required": required or []}}}


TOOLS = [
    _fn("verify_identity", "Record whether the person confirmed this is the named shop, and their role.",
        {"confirmed_shop": {"type": "boolean"},
         "role": {"type": "string", "enum": ["owner", "manager", "staff_authorised", "staff_not_authorised", "wrong_number"]}},
        ["confirmed_shop", "role"]),
    _fn("set_item", "Add or change one order line. Arguments in plain English. Code replies for you.",
        {"product_text": {"type": "string", "description": "e.g. 'Parachute 500 ml', 'Parachute small bottle'"},
         "qty_text": {"type": "string", "description": "'set 15' | 'add 5' | 'remove 2' | '10' | '2 box' | 'a few more' | "
                                                       "'same as last time' | 'have 3' (shelf stock) | 'have unknown'"}},
        ["product_text", "qty_text"]),
    _fn("remove_item", "Remove a product from the order. Code replies for you.",
        {"product_text": {"type": "string"}}, ["product_text"]),
    _fn("answer_offer", "The retailer gave a plain yes (true) or no (false) to the last offer or to 'confirm the order?'.",
        {"accept": {"type": "boolean"}}, ["accept"]),
    _fn("read_back", "The retailer has finished ordering. Code reads the order back (or makes the one cross-sell offer)."),
    _fn("log_event", "Record an event. Use type 'unclear' when you could not understand the retailer.",
        {"type": {"type": "string", "enum": ["callback", "complaint", "escalation", "dnc", "not_interested",
                                              "competitor_promo", "stocked_up", "product_request", "discount_request",
                                              "stockout_demand", "follow_up", "language_fallback", "unclear"]},
         "details": {"type": "string"},
         "time_text": {"type": "string", "description": "For callback, in English: 'after 5 PM', 'tomorrow morning'"}},
        ["type", "details"]),
    _fn("end_call", "End the call with an outcome that matches the facts.",
        {"outcome": {"type": "string", "enum": ["ORDER_CONFIRMED", "NO_ORDER", "CALLBACK_SCHEDULED", "ESCALATED",
                                                 "DNC_SET", "WRONG_PERSON", "NO_RESPONSE", "DROPPED"]}},
        ["outcome"]),
]
