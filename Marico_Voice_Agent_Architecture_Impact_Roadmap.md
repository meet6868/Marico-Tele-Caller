# Marico GT Voice Sales Agent: Architecture, Business Logic, Impact and Roadmap

Deliverables B, C, D and E of the Marico candidate challenge · 10 Dec 2026 · Owner: Meet

Deliverable A, the working prototype, is in this repository. Its build spec is `Marico_Voice_Agent_DESIGN.md`, and `README.md` says how to run it. This document explains how the prototype works, how it decides, what it is worth to Marico and how it gets to production. Numbers marked **(measured)** come from the prototype or the data file. Numbers marked **(assumption)** are estimates for a pilot to confirm.

---

## Summary

- **What it is.** The agent phones a general-trade retailer in their language and asks about shelf stock. It recommends the right quantities from purchase history and distributor stock, offers one relevant new product, and reads the order back. It writes a structured order only after a clear yes. Calls that end without an order still produce a structured callback, complaint, escalation, do-not-call or market-insight record.
- **How it stays reliable.** The LLM talks, code decides. Stock caps, prices, SKU choice, units, do-not-call, cross-sell timing and the confirmation gate are all Python, checked against the retailer's own words. Code speaks every order line and every offer, so the LLM can never change a quantity or a price.
- **Proof so far (measured):**
  - 132 automated tests and all 64 conversation scripts pass offline: the brief's 19 scenarios, its 6 surprise scenarios and 39 edge cases.
  - Against the real Sarvam LLM, 48 of 52 scripts pass. The 4 misses are LLM judgement calls on logging, not order errors.
  - Voice-to-voice response is about **1.0–1.1 s**. The 1.5–2.0 s target leaves room on a phone network.
- **At scale.** Calling 5 lakh outlets a day means about 4 lakh conversations and about 3,300 calls at the same time at the busiest hour. The design is stateless voice workers behind a telephony provider, with shared session state, a nightly call planner and an order outbox to the distributor systems.
- **Value (estimates).** Cost per order is about **₹7–10** for the agent, against about **₹45** for a human telecaller (assumption-based). Calling every due outlet on its cycle and in its preferred window should lift order frequency. The cross-sell is offered to 56% of retailers and is worth a median ₹1,008 when accepted. A 12-week pilot with a control group (section D.4) measures all of this before scale-up.

---

## B. Product and technology architecture

### B.1 The prototype, as built

```
 Planner (sorted call list, DNC filter, calling window)
      │
      ▼
 Browser mic ──WebRTC──► Pipecat pipeline ─────────────────────────────────────────────────────┐
                          Sarvam STT (saaras:v4, codemix, realtime) → final transcript          │
                                │                                                               │
                                ▼                                                               │
                          Call loop (Python): plain yes/no handled by code;                     │
                          otherwise LLM (sarvam-105b) picks tools ─► 7 tools (code)             │
                                │            │                        │                         │
                                │            └─ free-form answer ─► sentence guard (price,      │
                                │                                   discount, false claims)     │
                                ▼                                                               │
                          Turn closer: tool results + ONE closing question, offers stored       │
                                │                                                               │
                                ▼                                                               │
                          Sarvam TTS (bulbul:v4-flash) ◄────────────────────────────────────────┘
      │
      ▼
 JSON + CSV: orders, events (callback, complaint, escalation, DNC, insights), call summaries
```

| Layer | Prototype choice | Why |
|---|---|---|
| Voice interface | Pipecat 1.18 over WebRTC (browser) | Pipecat has telephony serializers for Indian providers, so the same pipeline moves to phone lines |
| Speech-to-text | Sarvam `saaras:v4` realtime, `codemix` | Indian languages with English mixed in ("Parachute 500 ml das bhej do"), streaming, server-side end-of-turn detection |
| Text-to-speech | Sarvam `bulbul:v4-flash`, voice `simran_enhi_customer` | Hindi–English voice, first audio in 100–140 ms (measured); said brand names most clearly in our listening test |
| LLM | `sarvam-105b`, reasoning off, OpenAI-compatible API | First token p50 160–235 ms (measured), Indian-language strength. A Gemini option is wired in and can be compared when a key is available |
| Conversation logic | 4 states (VERIFY, ORDER, READ_BACK, CLOSE), 7 tools, a turn closer | Small enough to test fully; every order step is code |
| Recommendation engine | Python formulas on history, stock and cross-sell tags (section C) | Deterministic and explainable; the same numbers every time |
| Data | Excel → SQLite + in-memory per call | The 6 sheets, validated on load |
| Output | JSON per order, event and call; CSV roll-ups | Matches the brief's minimum fields; ready for an OMS payload |

**Why "LLM talks, code decides".** In live tests the LLM wrote narration alongside nearly every tool call, and sometimes its text disagreed with what code did. In the first runs against the real LLM it also invented quantities, mapped "Dabur honey" to a Marico SKU, and once claimed an order was confirmed when none existed. Each of these is now caught by code, which reads the retailer's actual words. That took the real-LLM script pass rate from 25 of 46 to 48–49 of 51–52. Business rules in a prompt are suggestions. Business rules in code are guarantees.

**Latency (measured on the prototype):**

| Stage | Time |
|---|---|
| Retailer stops speaking → final transcript (500 ms silence wait included) | ~640 ms |
| Final transcript → first agent audio (LLM + tools + TTS), live call | 350–460 ms |
| Of which LLM first token | 160–235 ms p50 |
| Of which TTS first audio | 100–140 ms |
| **Voice-to-voice** | **~1.0–1.1 s** |

Plain "haan" / "nahi" answers skip the LLM entirely, which saves 300–700 ms on those turns. If a turn is slow, a filler ("Ji, ek second") plays after 1.5 s.

### B.2 Production architecture for 5 lakh outlets a day

```
 DMS / ERP / SFA ──nightly + 15-min sync──► Data platform (Postgres + warehouse)
                                                │
                                                ▼
                                     Planner (batch, per window) ──► Call queue (Kafka/SQS)
                                                                          │
                                                                          ▼
 Retailer's phone ◄── PSTN ── Telephony provider (SIP / media WebSocket) ◄─ Dialer (rate limits, retries, DNC re-check)
                                    │
                                    ▼
                     Voice workers (Kubernetes, stateless, autoscaled)
                     Pipecat pipeline + call loop + tools
                       │            │             │
             STT / TTS (dedicated)  LLM gateway   Session store (Redis: cart, state, offers)
                                    (primary + fallback model, prefix caching)
                                    │
                                    ▼
          Outbox ──► OMS / DMS order API (idempotent)      Events ──► CRM tasks (callbacks, complaints,
                                                                     escalations), escalation desk, analytics
```

| Component | Production design |
|---|---|
| **Data integration** | Retailer master, history and preferences synced nightly from the DMS/SFA. Distributor inventory synced every 15 minutes and re-checked at confirmation (already done in the prototype's gate). Catalogue and prices versioned, so every order records the price list it used |
| **Planner** | Nightly batch: eligibility, priority and calling window per outlet (section C.1). Output is one queue per calling window and region, capped per distributor so order flow stays even through the day |
| **Dialer** | Re-checks DNC just before dialling. Applies calling hours, max 3 attempts a day 2 h apart, and per-provider channel limits. Detects voicemail and IVR (roadmap) |
| **Telephony** | An Indian CPaaS (Exotel, Plivo or Ozonetel) with SIP trunks or media WebSockets into Pipecat. Registered numbers, consent records and DNC scrubbing per TRAI commercial-communication rules |
| **Voice workers** | The prototype's pipeline and call loop, unchanged, in containers. Each worker holds tens of calls (STT, TTS and LLM are remote). Autoscaled on queue depth |
| **Session store** | Redis per call: cart, state, pending offer, counters. A crashed worker loses no order: the draft is kept and a callback task is created (as the prototype does on a drop) |
| **Speech and LLM** | Dedicated or committed capacity from the speech and LLM providers, or a self-hosted open-weight model for cost and control. An LLM gateway routes to a primary and a fallback model, caches the static prompt prefix (catalogue and rules), and enforces timeouts |
| **Order out** | Transactional outbox: an order is written once, sent to the OMS/DMS with `order_id` as the idempotency key, retried until acknowledged. DRAFT orders are never sent |
| **Events out** | Callbacks, complaints and escalations become CRM tasks for the sales team, with due times. Stock-out demand and competitor promos go to the analytics warehouse |
| **Escalation desk** | A small human team takes warm transfers and callbacks, working from the call's transcript and cart |
| **Observability** | Per-turn latency, guard firings, LLM text dropped, gate failures and outcome mix per language and region. Transcripts kept for QA under a retention policy |
| **Security and privacy** | Private data enters the LLM context only after identity is verified (already enforced). Encryption in transit and at rest, role-based access, retention limits, and consent records under the DPDP Act 2023. Indian data residency where providers support it |

### B.3 Sizing for 5 lakh outlets a day

| Quantity | Estimate | Basis |
|---|---|---|
| Outlets called per day | 5,00,000 | Brief |
| Dial attempts | ~7.5 lakh | Up to 3 attempts; 65% answer on the first try (assumption) |
| Conversations | ~4 lakh | ~80% reached within 3 attempts (assumption) |
| Average conversation | ~2.5 min | Order calls ~3 min, no-order calls ~1 min (assumption, to be measured) |
| Conversation minutes per day | ~10 lakh | 4 lakh × 2.5 min |
| Calling hours | 10:00–19:00 | The four windows in the data |
| Peak concurrent calls | ~3,300 (plan for 5,000) | 20% of the day's minutes in the busiest hour |
| LLM requests | ~32 lakh/day; ~250/s at peak | ~12 agent turns per call, ~70% need the LLM (plain answers skip it) |
| LLM tokens | ~10 billion input, ~0.2 billion output per day | ~3,000 input tokens per request, about half of it a cacheable static prefix |
| STT / TTS streams | ~3,300 concurrent at peak | One each per call |
| Voice worker pods | ~150–250 | ~20–30 calls per pod (to be load-tested) |

The bottlenecks are provider capacity (concurrent STT/TTS streams, LLM throughput) and telephony channels, not our own compute. Both are contracted ahead, with a second provider for each as fallback.

### B.4 Scaling path

| Stage | Outlets / day | What changes |
|---|---|---|
| Pilot | 2,000–5,000 | Real telephony, one region, Hindi + English, escalation desk of 2–3 people, daily QA review of calls |
| Region | 50,000 | DMS/OMS integration live, Redis sessions, autoscaling, 3–4 languages with native-reviewed templates |
| National | 5,00,000 | All 10 languages, committed provider capacity, multi-provider fallback, regional dialer queues, self-hosted LLM if the cost case holds |

---

## C. Business logic

All of this runs in code on the data. Details and formulas are in `Marico_Voice_Agent_DESIGN.md` sections 6–7.

### C.1 When to call

- **Never** call a do-not-call retailer: R001, R025 and R082 in the data. DNC is re-checked right before each dial, and a retailer's "don't call again" sets the flag immediately.
- **Due check.** `due_ratio = min(Days_Since_Last_Order) ÷ Purchase_Frequency_Days`. A retailer is eligible if `due_ratio ≥ 0.8`, or if at least 2 in-stock SKUs have under 3 days of estimated shelf stock left. On the data snapshot, 96 of 100 retailers are eligible: 3 are DNC and 1 is not due.
- **Priority.** `expected order value × segment weight × clamp(due_ratio, 0.5, 2.0)`. Segment weights: High 1.3, Medium 1.1, Rural/Semi-urban 1.0, Low 0.9.
- **When.** Inside the retailer's `Preferred_Calling_Window` (10–12, 12–14, 15–17 or 17–19), and never outside 09:00–21:00. A "busy, call after 5" becomes a callback at that time.

### C.2 What to recommend

- Up to **3 products per call**, from the retailer's own history.
- Ranked by urgency first (3 days or less of shelf stock), then the retailer's preferred brands, then line value.
- A product that is out of stock at the retailer's **own distributor** is never pitched. In the data, 80 history rows fall in this case.
- The call opens by asking about the shelf stock of the first product: "Parachute 500 ml kitne bache hain? Pichhli baar aapne 6 liye the." The answer sets the quantity:

| Retailer says | Agent does |
|---|---|
| "3 bache hain" (3 left) | Offers what is needed: "3 bache hain, to 5 bhej doon?" |
| "khatam" (sold out) | Offers the full need: 8 |
| "pata nahi" (don't know) | Offers the history estimate: 8 |
| "sab bache hain, nahi bike" (all left, none sold) | "Phir abhi zaroorat nahi lagti" (no need for now), and moves on to the next product |

- If the retailer asks for something out of stock, the agent offers **one** in-stock alternative with its quantity and price, and logs the unmet demand.

### C.3 How much to recommend

```
on_hand_est = max(0, last qty − avg monthly × days since / 30)        (or the shelf stock the retailer states)
need        = avg monthly × (purchase cycle + 7 days) / 30 − on_hand_est
typical     = (last qty + previous qty) / 2
recommend   = need, kept between typical/2 and 1.5 × typical, at least MOQ
offer       = min(recommend, distributor stock)
```

- On the data, 943 of 1,000 history rows are due, and 131 recommended quantities are capped by distributor stock.
- When a retailer asks for more than the stock, the agent offers what is available plus a follow-up for the rest ("Sirf 13 hain; 13 bhej doon aur baaki 27 ke liye yaad dila doon?").
- Value is always quantity × distributor billing price. There is no discount field, and a guard blocks any spoken discount or invented price.

### C.4 When to cross-sell

- **Once per call, after the core order**, at the point where the agent would read the order back. Never to a retailer who said they are busy or complained.
- The data's tag is turned into one concrete SKU that the retailer is not already being pitched. A new-to-them SKU gets a trial of 6 units, capped at stock.

| Tag | Becomes |
|---|---|
| Parachute 200 ml → 500 ml trade-up | Parachute 500 ml, only for retailers who buy 200 ml and not 500 ml |
| Saffola Gold replenishment | A due Saffola Gold pack, or a 1 L trial |
| Livon / Set Wet | A family SKU the retailer doesn't stock yet |
| Saffola Oats | An oats SKU the retailer doesn't stock yet |

- On the data: **56 offers** (45 new products, 11 due products) and 44 skips. Of the skips, 23 have no clear opportunity. The other 21 don't fit: 13 tags don't match what the retailer buys (e.g. a trade-up tag, but the retailer already buys 500 ml), 6 are already covered by the pitch list and 2 are out of stock or not due.
- The median offer is worth **₹1,008**.
- A "no" is final.

### C.5 When to escalate to a human

Escalate when:
- the retailer asks for a person;
- the retailer complains (logged and escalated automatically; the agent then asks whether to continue today's order);
- the retailer pushes for a discount, credit, a delivery date or a return (a sales-team callback);
- two turns in a row can't be understood;
- the identity check fails, or the person can't place orders;
- the retailer is angry.

A request for a person ends the call politely with an escalation record. It is never ignored.

### C.6 Rules that are guarantees, not prompts

| Rule | Where it is enforced |
|---|---|
| Never more than distributor stock | `set_item`, and again at confirmation |
| Billing price only, no invented discounts | No discount field; sentence guard on every LLM sentence |
| Quantities in sellable units; boxes always clarified | Quantity parser; a box count is never taken as pieces |
| A quantity must be one the retailer said | Checked against the retailer's own words |
| Full read-back and a clear yes before any order | Confirmation gate: cart read back in full, the retailer's own words checked for a yes and for any "no", stock re-checked, one order per call |
| No private data before identity is verified | History enters the LLM's context only after verification |
| Do-not-call | Planner, dialer and in-call |

---

## D. Business impact assessment

The prototype runs on synthetic data, so impact figures are **estimates with stated assumptions**. Every one can be replaced with a pilot measurement (D.4).

### D.1 KPI view

| KPI | Today (human telecalling, assumption) | With the agent (estimate) | What drives it |
|---|---|---|---|
| **Calling productivity** | ~60–80 conversations per telecaller per day | Unlimited parallel calls; ~3,300 at once at 5 lakh/day | Each call is a worker, not a person. 5 lakh outlets a day would need roughly 6,000–7,000 telecallers |
| **Retailer engagement** | Calls cluster on large outlets; low and rural segments get fewer calls; one or two languages per team | Every due outlet called on its cycle, in its preferred window and language | Planner (C.1). 96 of 100 retailers eligible on the snapshot day |
| **Order conversion** (orders ÷ conversations) | Baseline to be measured | Target: at or above the human baseline | Calling when stock is due and in the preferred window; stock-based offers; callbacks instead of lost calls |
| **Average order value** | Typical order: median ₹5,946 (data) | **+3–5%** | Cross-sell to 56% of retailers at a median ₹1,008: at 25% acceptance that adds ~₹170 per order (~2.7%). Also, no due product is forgotten: the agent pitches up to 3 |
| **Assortment penetration** | Median 10 SKUs and 4 brands per outlet (data) | ~9 new SKU listings per 100 outlets per cycle | 45 new-to-outlet offers per 100 retailers, at 20% acceptance (assumption) |
| **Cost per order** | ~₹45 (D.2) | **~₹7–10** (D.2) | Per-minute AI cost far below a telecaller's loaded cost |
| **Order accuracy** | Errors in manual entry and quantity mishearing | Every order read back and confirmed; quantities only as said; stock capped | Code-enforced gate (C.6). The complaints scenario in the data (wrong quantity) is exactly what this removes |
| **Market intelligence** | Mostly lost | Structured: stock-out demand, competitor promos, product requests, complaints | Event records on every call, by outlet, distributor and region |

### D.2 Cost per order

**Agent, per conversation (2.5 min, ~12 agent turns, ~8 LLM calls):**

| Item | Rate used (assumption, list prices late 2026) | Cost |
|---|---|---|
| Telephony | ~₹0.40/min | ₹1.00 |
| Speech-to-text (whole call streamed) | ~₹30/hour | ₹1.25 |
| Text-to-speech (~900 characters) | ~₹30 per 10,000 characters | ₹0.27 |
| LLM (~24,000 input + ~500 output tokens) | ₹4–29 per million input, ₹16–73 per million output | ₹0.10–0.74 |
| Compute, storage, monitoring | — | ~₹0.15 |
| **Total per conversation** | | **~₹2.8–3.4** |

- **Per order.** At ~50% of conversations ending in an order, that is about ₹6–7 per order. With the escalation desk and QA team spread over orders, the all-in cost is **about ₹7–10 per order**. Volume pricing, a cached prompt prefix and a self-hosted LLM bring it lower.
- **Human telecaller, for comparison:** ~₹30,000 a month loaded cost (salary, seat, phone) ÷ 26 days ≈ ₹1,150 a day. At ~25 orders a day, that is **about ₹45 per order**.
- **Daily run cost at national scale:** 4 lakh conversations × ~₹3.4 ≈ ₹13.6 lakh a day. On ~2 lakh orders a day with a typical value of ~₹6,000, that is about **0.1% of order value**.

Prices for speech, LLM and telephony change often, and published figures differ between sources. Every rate here must be re-quoted from the vendors before a budget is set.

### D.3 Where the value comes from, in order of size

1. **Reach.** Due outlets that today get no call in time get one. The largest lever is orders that would otherwise be missed or delayed.
2. **Cost.** About 5× cheaper per order than a human call, at any volume.
3. **Basket.** Up to 3 due products pitched plus one cross-sell, so fewer items are forgotten and new SKUs get listed.
4. **Data.** Every call produces structured demand signals: what was out of stock at which distributor, what competitors are running, what retailers ask for that Marico doesn't sell.

### D.4 How to prove it: a 12-week pilot

- **Design.** One region, Hindi + English, 2,000–5,000 outlets, split by distributor into agent-called and human-called (control) groups.
- **Measure, weekly:**
  - reach rate (connected ÷ due);
  - conversion (orders ÷ conversations);
  - order value and lines per order;
  - cross-sell acceptance;
  - new SKU listings;
  - order accuracy (OMS corrections and complaints);
  - cost per order;
  - escalation rate;
  - retailer DNC opt-out rate;
  - voice-to-voice latency p50/p95.
- **Gates to scale up:** conversion at least equal to control, order error rate below control, DNC opt-out under an agreed ceiling, and a retailer satisfaction score from a 1-question post-call survey.

---

## E. Roadmap: prototype to production at Marico

### E.1 Where the prototype is today

| Done (measured) | Still open |
|---|---|
| All 19 brief scenarios, 6 surprise scenarios and 39 edge cases pass offline | 4 of 52 scripts still fail against the real LLM on judgement calls (e.g. "is baar order nahi" sometimes not offered a callback). Fix by adding phrase rules in code, or by tuning the model on pilot transcripts |
| Real Sarvam STT, LLM and TTS; ~1.0–1.1 s voice-to-voice | Voice tests at volume: p50/p95 over many calls, noisy shops, phone-line audio (8 kHz) instead of a browser mic |
| Hindi and English fully templated | Tamil code-spoken lines need a native writer. The 7 other languages are configured but untested. Assamese has no TTS voice (falls back to Hindi) |
| Structured order, event and call-summary JSON + CSV | No live OMS/DMS integration (files only) |
| Browser voice demo | No telephony, dialer or retries |

### E.2 Phases

| Phase | Weeks | Scope | Exit criteria |
|---|---|---|---|
| **0. Harden** | 0–4 | Telephony integration (Pipecat + Indian CPaaS) on 8 kHz audio; Redis sessions; OMS/DMS order API sandbox; voicemail/IVR detection; native review of Hindi templates and word lists; load test of 200 concurrent calls | 200 internal test calls with no order errors; p95 voice-to-voice ≤ 2.0 s on phone lines |
| **1. Pilot** | 4–16 | One region, Hindi + English, 2,000–5,000 outlets, control group (D.4); escalation desk; daily QA of sampled calls; tune phrase rules and prompts from real transcripts | D.4 gates met |
| **2. Regional rollout** | 16–32 | 3–4 more languages (Tamil, Marathi, Gujarati, Telugu), native-written templates; live inventory sync; CRM tasks for callbacks and complaints; 50,000 outlets/day | Same gates per language; provider capacity contracted |
| **3. National scale** | 32–52 | All 10 languages; 5 lakh outlets/day; multi-provider fallback for STT, TTS, LLM and telephony; cost work (self-hosted LLM, committed pricing) | Cost per order and reliability targets held for 4 weeks at full volume |

### E.3 Workstreams beyond the code

- **Integration.** DMS and OMS APIs for orders, near-real-time distributor stock, price lists, and retailer master data cleanup. The data already shows duplicate shop names and look-alike SKUs.
- **Compliance.**
  - TRAI commercial-calling rules: registered numbers, consent and DNC scrubbing.
  - DPDP Act 2023: consent, purpose limitation, retention and access logs.
  - Disclosure that the caller is an AI (already in the greeting).
- **People and process.**
  - An escalation desk.
  - Sales reps (ASM/SO) see the agent's callbacks and complaints in their app.
  - Distributors see incoming agent orders the same way as rep orders.
  - Clear rules for who owns a retailer when both a rep and the agent call.
- **Language quality.** Native speakers write and review every template and word list. Each language gets its own test set taken from real calls.
- **Model operations.**
  - A regression suite of recorded calls replayed on every prompt or model change; the prototype's 64 scripts are the seed.
  - Weekly review of guard firings and failed gates.
  - Fine-tuning or model changes only when the suite passes.
- **Product features, later:**
  - order cancellation after confirmation;
  - extra confirmation for unusually large orders;
  - a credit and outstanding-balance check;
  - delivery-date answers from the DMS;
  - scheme communication approved by Marico (today the agent never mentions schemes);
  - WhatsApp order summary after the call.

### E.4 Main risks

| Risk | Mitigation |
|---|---|
| LLM misreads a retailer and a wrong order goes out | Code checks every quantity and product against the retailer's words; full read-back plus a clear yes; drafts are never sent; pilot QA |
| Retailers dislike AI calls | Honest AI greeting; short calls; preferred window; easy human transfer; DNC honoured at once; opt-out rate is a pilot gate |
| Phone audio is worse than browser audio | Test on 8 kHz lines in phase 0; tune the silence threshold; ask instead of guessing |
| Provider outage or price change | Second provider for each of STT, TTS, LLM and telephony; drafts and callbacks on failure (already in the prototype) |
| Language quality below human callers | Pilot per language with native review before each rollout |
| Inventory data is stale and an order can't be filled | 15-minute stock sync; re-check at confirmation; stock reserved when the order is written |

---

## Sources for external prices (to re-quote before budgeting)

- Sarvam speech and LLM pricing, as summarised by third parties: [convo360.ai](https://convo360.ai/blog/sarvam-ai-pricing-india/), [usagepricing.com](https://www.usagepricing.com/blueprint/sarvam-ai), [pricetimeline.com](https://pricetimeline.com/data/price/sarvam-ai). These sources disagree on LLM token prices, hence the range used.
- Telephony: [Plivo India voice pricing](https://www.plivo.com/voice/pricing/in/), [Exotel pricing model](https://developer.exotel.com/docs/billing/pricing-model), [caller.digital comparison](https://caller.digital/blog/telephony-partner-voice-ai-india-plivo-exotel-ozonetel-knowlarity-twilio-2026).
