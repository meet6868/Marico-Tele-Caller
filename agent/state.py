"""Call session state (design 8): 4 states, cart, counters, pending offer."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

VERIFY, ORDER, READ_BACK, CLOSE = "VERIFY", "ORDER", "READ_BACK", "CLOSE"

ALLOWED_TOOLS = {
    VERIFY: {"verify_identity", "log_event", "end_call"},
    ORDER: None,            # all
    READ_BACK: None,
    CLOSE: {"end_call"},
}
CLOSING_EVENTS = {"dnc", "callback", "escalation", "not_interested"}
ITEM_OFFER_KINDS = {"pitch", "have", "stock_limit", "alternative", "cross_sell"}


@dataclass
class Offer:
    kind: str                       # pitch | have | stock_limit | alternative | cross_sell | confirm
    text: str
    actions: list[tuple] = field(default_factory=list)   # ("set", sku, qty, source) | ("follow_up", sku, shortfall)
    age: int = 0

    @property
    def is_item(self) -> bool:
        return self.kind in ITEM_OFFER_KINDS


@dataclass
class Question:
    """A question candidate returned by a tool (9): an ask, or an offer to be stored if spoken."""
    text: str
    offer: Offer | None = None
    is_summary: bool = False


@dataclass
class ToolResult:
    ok: bool = True
    lines: list[str] = field(default_factory=list)       # result lines spoken by code
    question: Question | None = None
    run_llm: bool = False                                # True: the LLM writes the reply
    info: dict[str, Any] = field(default_factory=dict)   # returned to the LLM
    code_line: str | None = None                         # what to say for an LLM-spoken tool in a code-spoken turn


@dataclass
class Line:
    sku: str
    qty: int
    source: str


@dataclass
class Session:
    call_id: str
    rid: str
    language: str                   # retailer's preferred language name
    reply_lang: str                 # template key: hi | en
    reply_language: str             # language the LLM replies in: Hindi, English, Tamil...
    started_at: datetime
    state: str = VERIFY
    verified: bool = False
    cart: dict[str, Line] = field(default_factory=dict)
    cart_version: int = 0
    readback_version: int = -1
    readback_count: int = 0
    pitch: list = field(default_factory=list)            # Rec objects, ranked (7.1)
    pitched: set[str] = field(default_factory=set)
    have: dict[str, int] = field(default_factory=dict)   # stated shelf stock per SKU
    pending_offer: Offer | None = None
    deferred_asks: list[Question] = field(default_factory=list)
    last_sku: str | None = None        # the last line the retailer set ("usme" refers to it)
    offer_asked_last: bool = False     # the last question spoken was the pending offer (plain yes/no answers it)
    cross_sell: Any = None
    cross_sell_offered: bool = False
    cross_sell_accepted: bool = False
    alt_offered: set[str] = field(default_factory=set)
    bare_asked: set[str] = field(default_factory=set)
    unclear_turns: int = 0
    idle_prompts: int = 0
    no_more_pitches: bool = False
    events: list[dict] = field(default_factory=list)
    order: dict | None = None
    outcome: str | None = None
    ended: bool = False
    turn_finals: list[str] = field(default_factory=list)  # final transcripts since the bot last spoke
    transcript: list[dict] = field(default_factory=list)
    languages_used: set[str] = field(default_factory=set)
    english_streak: int = 0
    retailer_turns: int = 0
    double_speak: int = 0
    latencies_ms: list[float] = field(default_factory=list)
    callback_at: str | None = None
