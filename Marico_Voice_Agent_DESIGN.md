# Marico GT Voice Sales Agent: Detailed Design (Prototype v6, frozen for build)

Version 6.1 · 9 Dec 2026 · Owner: Meet

This is the build spec for the prototype. It uses **4 call states, 7 tools, one LLM, and rule-based guards**. Code speaks every order step and every question that ends a turn. A plain yes or no from the retailer always goes to one tool, `answer_offer`, which carries out exactly what was offered, including confirming the order. Anything not needed to pass the 19 + 6 scenarios with low latency is in the roadmap (section 18). All numbers come from `Marico_Synthetic_Data.xlsx` and were re-checked by script.

---

## 1. Goal

The agent phones a general-trade retailer and speaks their language. It uses purchase history and the mapped distributor's stock to recommend products, then captures and validates the order, reads it back, gets an explicit yes, and writes a structured order record. A call that ends without an order still writes a structured event: callback, complaint, escalation, do-not-call, market insight, or no order. Calls are simulated in the browser with synthetic contacts only.

## 2. Principles

1. **The LLM talks, code decides.** Stock caps, prices, SKU choice, units, do-not-call, the cross-sell rule and the confirmation gate are all enforced in Python.
2. **Code speaks the order and the offers.** The results of `set_item`, `remove_item`, `read_back` and `answer_offer`, plus the post-verification opener, go straight to TTS. A quantity or price is never re-worded by the LLM, and each turn saves one LLM round trip. Each code-spoken turn ends with exactly one question. When that question is an offer (a pitch, an alternative, a stock limit, the cross-sell, or "confirm the order?"), code stores the exact actions, and `answer_offer` carries them out.
3. **Ask, never guess.** An ambiguous SKU, an unknown unit or a vague quantity always produces a question, never a cart line.
4. **No private data before verification.** Purchase history enters the LLM context only after the identity check.
5. **One cross-sell, after the core order. A no is final.**
6. **No order without a full read-back and a clear yes**, checked by code against the retailer's own transcript.
7. **Fail safe.** Any failure leaves an unsent draft and a follow-up. Nothing is auto-submitted.

## 3. Architecture

```
 PLANNER (sorted list) ──► start call ──► context built (public now, private after verify)
                                                      │
 ┌──────────── Pipecat pipeline (streaming) ──────────▼─────────────────────────────────────────┐
 │ WebRTC mic ─► Sarvam STT (saaras:v4, codemix) ─► LLM + function calling ─► sentence guard ─┐ │
 │    ▲          Sarvam server VAD (turn end)            │ tool call                          │ │
 │    │                                                  ▼                                    ▼ │
 │    │                                    tools (code) ── "say" text (run_llm=False) ──► Sarvam │
 │    └────────────────────────────────────────────────────────────────────────── TTS (bulbul) │
 └──────────────────────────────────────────────────────────────────────────────────────────────┘
       7 tools: verify_identity · set_item · remove_item · answer_offer · read_back · log_event · end_call
       SQLite (from Excel) · in-memory session · JSON files (orders, events, call summaries)
```

| Component | Built with | Responsibility |
|---|---|---|
| Data loader | pandas → SQLite | Loads and validates the 6 sheets; precomputes per-retailer SKU state |
| Planner | Python, sorted list | DNC filter, due check, priority, calling window |
| Context builder | Python | Public context (shop name, language); private context (suggestions, stock, cross-sell pick) |
| Transport | Pipecat WebRTC | Browser mic and speaker |
| Speech-to-text | Sarvam `saaras:v4` realtime, `mode="codemix"` | Speech → text in the retailer's language; Sarvam VAD ends turns |
| Agent LLM | One model, chosen by bake-off (4.1); Pipecat function calling | Understands intent, picks the tool and its arguments, writes the free-form replies |
| Tools | Python | All business actions (section 9); return a ready-made `say` text |
| Turn closer | Pipecat: results with `run_llm=False` + speak frame | Collects the result lines from all tool calls in one LLM response, picks **one** closing question (9.2), creates the pending offer if that question is an offer, speaks it all once, and adds the text to the conversation history |
| Sentence guard | Frame processor between LLM and TTS | Rule-based check on each LLM sentence; swaps in a fixed line on failure |
| Filler timer | Frame processor | Plays "Ji, ek second" if no bot audio has started 1.5 s after the end-of-turn event |
| Text-to-speech | Sarvam Bulbul (model per language, 5.3) | Speaks each sentence as soon as it is complete |
| Session store | Python dict | Cart, state, counters, transcripts per call |
| Output writer | Python | Order, event and call-summary JSON (+ CSV) |
| Retailer simulator | Python + YAML scripts | Text-mode scenario tests |

Code layout: `data/loader.py`, `engine/{planner,recommend,cross_sell,sku_resolver,qty_parser}.py`, `agent/{state,cart,tools,say_templates,prompt,guards,i18n}.py`, `voice/{pipeline,filler}.py`, `output/writer.py`, `sim/{retailer_sim.py,scenarios/*.yaml}`, `tests/`, `app.py`.

## 4. Technology

| Part | Choice | Settings |
|---|---|---|
| Framework | `pipecat-ai[sarvam]>=1.14` (pinned to the exact version installed) | The version Sarvam's production guide installs |
| STT | `saaras:v4` realtime | language = the retailer's code (not auto); `mode="codemix"`; `stream_type="fast"`; Sarvam VAD endpointing; 16 kHz |
| TTS | `bulbul:v4-flash` for most languages; `bulbul:v3` for Malayalam and Odia | WebSocket, `min_buffer_size=30` |
| LLM option A | `sarvam-105b` | Reasoning off: through Pipecat pass the **string `"none"`**; through the raw API pass `None`/null |
| LLM option B | `gemini-3.8-flash` (free tier) | `thinking_level="low"` (`minimal` returns an error; the default is medium) |
| Backend | Python 3.11, FastAPI | — |
| Data | SQLite + in-memory dict | — |

### 4.1 One LLM, chosen by bake-off

On day 1, run all 25 scenario scripts in text mode on both options. Keep the one with the higher pass rate. Ties are broken first by the **double-speak rate** (how often the model writes text before calling a code-spoken tool, see 10.2), then by median first-token latency. Every later test and the live demo use that model, so passing tests show the demo will work. The other model is only an emergency fallback (10.4). Check that `reasoning_tokens = 0` in Sarvam's response before trusting option A's latency.

## 5. Data (verified)

### 5.1 Facts the design relies on

- 100 retailers, 10 per distributor (D001–D010). DNC = Yes for R001, R025 and R082.
- 20 SKUs. Billing price is exactly 80% of MRP for every SKU. All MOQ = 1. Selling units: piece, 1-litre pack, 5-litre pack, sachet.
- History: 1,000 rows, exactly 10 SKUs per retailer. Every `Days_Since_Last_Order` is counted from **2026-11-20**, so `SIM_DATE = 2026-11-20`.
- Inventory: 200 rows. Status rule holds for every row: 0 = out (16 rows), 1–15 = low (43), ≥ 16 = available (141).
- Calling windows take exactly 4 values: 10–12, 12–14, 15–17, 17–19.

Catalogue (billing price / MRP, ₹): P001 Parachute 500 ml 176/220 · P002 Parachute 200 ml 84/105 · P003 Parachute 1 L 328/410 · P004 Parachute Advansed Jasmine 200 ml 96/120 · P005 Parachute Advansed Aloe Vera 200 ml 100/125 · P006 Saffola Gold 1 L 168/210 · P007 Saffola Gold 5 L 820/1025 · P008 Saffola Active 1 L 156/195 · P009 Saffola Oats 500 g 152/190 · P010 Saffola Oats 1 kg 280/350 · P011 Saffola Masala Oats 40 g sachet 16/20 · P012 Livon Serum 100 ml 144/180 · P013 Livon Serum 50 ml 84/105 · P014 Set Wet Hair Gel 250 g 100/125 · P015 Set Wet Deodorant 150 ml 176/220 · P016 Parachute Hair Cream 100 g 76/95 · P017 Nihar Naturals 200 ml 76/95 · P018 Nihar Naturals 500 ml 148/185 · P019 Saffola Honey 500 g 180/225 · P020 Saffola Peanut Butter 340 g 200/250.

### 5.2 Data issues and handling

| # | Finding | Handling |
|---|---|---|
| D1 | The README says 100 inventory rows and 20 scenarios; the sheets have 200 and 19 | Treat the sheets as the source of truth |
| D2 | R001, the brief's sample retailer, is DNC | Never dialled; shown in the demo as the DNC check |
| D3 | Shop names repeat: 20 names are shared by 42 retailers, and two pairs are in the same city (R053/R073 "City Traders", Hyderabad; R038/R058 "Friends Kirana Store", Bhubaneswar) | Everything is keyed by Retailer_ID; the name is only a verification prompt |
| D4 | Look-alike SKUs: three Parachute 200 ml packs (P002/P004/P005), Saffola Gold 1 L vs 5 L, Oats 500 g vs 1 kg, Livon 50 vs 100 ml | `set_item` asks, listing the retailer's history first |
| D5 | No box/carton conversion | "Box" always triggers a question |
| D6 | Cross-sell tags don't always fit history: 3 of 23 trade-up retailers (R041, R043, R100) buy no 200 ml and 10 already buy 500 ml; all 13 "Saffola Oats" retailers already buy some oats | The tag is resolved to a concrete SKU or skipped (7.4) |
| D7 | 80 history rows are out of stock at the retailer's own distributor (e.g. Saffola Gold 1 L and 5 L are both out at D005) | Never suggested; one in-stock alternative if asked |
| D8 | 131 recommended quantities exceed distributor stock | Capped at stock; re-checked at confirmation |

### 5.3 Language plan

| Language (retailers) | STT code | TTS model / code | Prototype status |
|---|---|---|---|
| Hindi / Hinglish (30) | hi-IN | v4-flash / hi-IN | **Tested** |
| English (switch target) | en-IN | v4-flash or v3 / en-IN | **Tested** |
| Tamil (15) | ta-IN | v4-flash / ta-IN | Tested if time allows |
| Gujarati (10), Marathi (10), Telugu (10), Kannada (5), Bengali (5) | own codes | v4-flash | Configured, not tested |
| Malayalam (5) | ml-IN | **v3** / ml-IN | Configured, not tested |
| Odia (5) | **or-IN** | **v3** / **od-IN** | Configured, not tested; the code differs per service |
| Assamese (5: R020, R040, R060, R080, R100) | as-IN | **none** | Fallback: open in Hindi, offer Hindi, English or Bengali, log `language_fallback`; human caller if the retailer struggles |

The demo planner is filtered to `DEMO_LANGUAGES = {Hindi, English, Tamil}`. `say` templates exist for these three languages.

**Script.** Hindi replies and templates are written in **Devanagari**, with brand names in Latin script and amounts as Western digits. Day-1 check 3 compares this with romanised Hinglish on Bulbul. (This document shows Hindi romanised for readability.)

**Language switching (CS05).** STT stays on the retailer's language in `codemix` mode, so short replies ("haan", "15", "ok") can't flip the language. The reply language switches to English only when the retailer asks, or after 2 consecutive full English sentences (≥ 4 words, mostly Latin script). On a switch, the TTS language is updated (day-1 check 5).

## 6. Planner (simple sorted list)

A retailer is eligible if DNC = No **and** either `due_ratio ≥ 0.8` or at least 2 in-stock SKUs have under 3 days of estimated shelf stock. Here `due_ratio = min(Days_Since_Last_Order) ÷ Purchase_Frequency_Days`. On the snapshot date, 96 are eligible (3 are DNC, 1 is not due).

```
priority = expected_order_value_inr × segment_weight × clamp(due_ratio, 0.5, 2.0)
segment_weight: High 1.3 · Medium 1.1 · Rural/Semi-urban 1.0 · Low 0.9
```

Sort by priority. Call inside `Preferred_Calling_Window` and never outside 09:00–21:00. Re-check DNC right before each call.

## 7. Business logic

### 7.1 What and how much to recommend

For each SKU in history, compute in integer arithmetic (×30) to avoid rounding bugs:

```
on_hand_est = max(0, Last_Qty − Avg_Monthly × Days_Since / 30)
need        = Avg_Monthly × (Purchase_Frequency_Days + 7) / 30 − on_hand_est     # until next call + 1 week buffer
due         = need > 0
typical     = round_half_up((Last_Qty + Previous_Qty) / 2)
rec_qty     = clamp(ceil(need), ceil(typical/2), ceil(1.5 × typical)), then ≥ MOQ
capped_qty  = min(rec_qty, Available_Stock_Units at the mapped distributor)
days_left   = on_hand_est ÷ (Avg_Monthly / 30)
```

Up to **3** suggestions are pitched per call, ranked by (1) `days_left ≤ 3` first, (2) the retailer's preferred brands first, (3) line value. SKUs with `capped_qty = 0` are never pitched.

**Code owns all pitching.** The LLM never suggests products.

- **Opener (asks about stock, brief requirement 4).** When `verify_identity` succeeds, the turn closer speaks the opener. It asks **one** stock question about the first pitch item: "Parachute 500 ml kitne bache hain? Pichhli baar aapne 6 liye the." That SKU goes into `pitched`; there is no pending offer yet.
- **Stock answer → offer.** The LLM passes the answer as `set_item(product, "have N")`. "Khatam" or "almost finished" becomes `"have 0"`, and "pata nahi" (doesn't know) becomes `"have unknown"`. Code replaces `on_hand_est` with N and recomputes `need`:
  - If `need ≤ 0` (not due), code says "Phir abhi zaroorat nahi lagti" and moves on to the next pitch. For R003, "have 50" lands here.
  - Otherwise it offers the recomputed quantity: "3 bache hain, to 5 bhej doon?" (R003: have 3 → 5; have 0 → 8).
  - For `"have unknown"`, it offers the estimate from history: "Koi baat nahi, andaaze se 8 bhej doon?" (R003 → 8). If the retailer names a quantity instead ("10 bhej do"), that is a normal `set_item`. The extra turn costs about 2 s, but the offered quantity is then based on real shelf stock.
- **Later pitches.** At the end of a turn in which items were added, and when no other question is waiting, the turn closer pitches the next one or two not-yet-pitched suggestions, each with its quantity (9.2). Only the turn closer ever creates a pitch offer.
- **No repeats.** A SKU is never pitched twice, and a SKU already in the cart is skipped. A decline needs no counter because the item is never repeated.

On the data, 943 of 1,000 rows are due, and the pitched top-3 basket is a median 0.76× the typical order value. When the retailer states shelf stock (`"have N"`, 9.1), that number replaces `on_hand_est`.

### 7.2 Out of stock

Offer **one** in-stock alternative, once. Prefer the same product in another pack, otherwise the same brand and category at the nearest pack size (Saffola Gold 1 L → Saffola Active 1 L). The offer **states the quantity and the price**, so a yes is to an exact offer. The quantity is the requested one, capped at the alternative's stock: "Saffola Gold abhi khatam hai. Saffola Active 1 litre ke 10 chalega? ₹156 ka ek." Either way `stockout_demand` is logged. A no is final.

### 7.3 More than stock

`set_item` refuses and says how many units are available. It offers that quantity now plus a follow-up for the rest, stored as a pending offer: on a yes, `answer_offer` sets the line to the available quantity and logs a `follow_up` event with the shortfall. The retailer can also give a different number.

### 7.4 Cross-sell

Offered **once**, and only after the cart has at least one line. The retailer must not have said they are busy or complained, and the item must be in stock, not in the cart, and **not in the pitch list** (7.1). Code enforces the timing: the first `read_back` speaks the pitch instead of the summary if the cross-sell is eligible and not yet offered. The pitch becomes a pending offer, answered with `answer_offer`.

| Tag | Resolves to |
|---|---|
| Parachute 200 ml → 500 ml trade-up | P001, only if history has P002/P004/P005 **and not P001** (a genuine trade-up), and P001 is in stock |
| Saffola Gold replenishment | Skip if a Saffola Gold SKU is already in the pitch list (the tag is covered). Otherwise a due Saffola Gold SKU from history; else P006 (1 L) as a trial if not in history |
| Livon / Set Wet cross-sell | A family SKU not in history first; else a due one |
| Saffola Oats cross-sell | An oats SKU not in history first; else a due one |
| No clear opportunity | Skip |

**Tie-break** when several SKUs qualify: most available stock (for due SKUs, highest capped quantity), then lowest SKU number. It decides the pick for 21 retailers. A new SKU gets a trial of 6 units, capped at stock.

Over the 100 retailers this gives **45 new-item offers, 11 due-item offers and 44 skips**:

- 23 "No clear opportunity";
- 10 already buy 500 ml;
- 6 already have Saffola Gold in the pitch list;
- 3 buy no 200 ml;
- 2 where Saffola Gold is out of stock or not due.

No cross-sell pick is ever in the retailer's pitch list.

### 7.5 Escalation

Escalate to a human when:

- the retailer asks for a human (CS10);
- the retailer complains (CS06): auto-escalate, then ask whether to continue today's order;
- the retailer pushes for a discount (CS08): log it and offer a sales-team callback;
- two turns in a row are unclear (CS18);
- the identity check fails;
- the retailer asks about something out of scope (credit, delivery date, returns);
- the retailer is angry;
- an Assamese retailer struggles with the fallback language.

## 8. Call states (4)

| State | Tools allowed | Leaves when |
|---|---|---|
| VERIFY | `verify_identity`, `log_event`, `end_call` | verified → ORDER (private context injected); wrong person → CLOSE |
| ORDER | all | the summary is spoken (by `read_back`, or after the cross-sell answer) → READ_BACK; nothing wanted → `end_call(NO_ORDER)` → CLOSE |
| READ_BACK | all | `answer_offer(true)` on the confirm offer passes the gate (9.4) → CLOSE; a cart change re-reads the full order automatically (stays in READ_BACK) |
| CLOSE | `end_call` | — |

In any state, `log_event` of type `dnc`, `callback` (busy), `escalation` (human request) or `not_interested` moves the call to CLOSE. A complaint does not end the call. A hang-up gives outcome DROPPED (draft kept, never sent). Two idle timeouts give NO_RESPONSE.

Counters kept by code: `cart_version`, `readback_version`, `pitched` (set of SKUs), `pending_offer` (+ its age in retailer turns), `deferred_asks`, `cross_sell_offered`, `unclear_turns` (raised by `log_event(unclear)`), `idle_prompts`.

## 9. Tools (7)

Every code-spoken tool returns result lines ("Ho gaya: …") and at most one **question candidate** (an ask or an offer). It never decides the closing question itself; the turn closer does (9.2).

- **Code-spoken tools:** `set_item`, `remove_item`, `answer_offer` and `read_back`. They return with `run_llm=False`, and the turn closer speaks for them.
- **LLM-spoken tools:** `verify_identity` (except the opener) and most `log_event` types. The LLM writes the reply.

| Tool | Arguments | What code does inside | Spoken by |
|---|---|---|---|
| `verify_identity` | `confirmed_shop: bool`, `role: owner\|manager\|staff_authorised\|staff_not_authorised\|wrong_number` | Decides verified or not; when verified, injects private context and speaks the opener (7.1) | Code (opener) / LLM (otherwise) |
| `set_item` | `product_text`, `qty_text` (both **in plain English**), `source?` | Resolves the SKU, parses the quantity, checks stock, writes the line (9.1) | Code |
| `remove_item` | `product_text` | Removes the line; asks if ambiguous | Code |
| `answer_offer` | `accept: bool` | Carries out (or drops) the stored `pending_offer` exactly (9.2). For the confirm offer it runs the gate (9.4) and writes the order JSON. With nothing pending it returns `ok:false`, speaks nothing, and the LLM replies (`run_llm=True`) | Code |
| `read_back` | — | Returns the cross-sell pitch if due (7.4); otherwise the full summary with the confirm offer as its question, and sets `readback_version = cart_version` | Code |
| `log_event` | `type`, `details`, `time_text?` | Writes events, resolves callback times, sets DNC, creates escalations, counts unclear turns, may close the call | LLM (code for `unclear`) |
| `end_call` | `outcome` | Writes the call summary; rejects an outcome that doesn't match the facts | — |

`log_event` types: `callback`, `complaint` (auto-escalation), `escalation`, `dnc`, `not_interested`, `competitor_promo`, `stocked_up`, `product_request`, `discount_request`, `stockout_demand`, `follow_up`, `language_fallback`, and `unclear`. For `unclear`, code asks the retailer to repeat; on the 2nd unclear turn it offers a callback or a human.

### 9.1 Inside `set_item`

The LLM translates the retailer's words into plain English before calling: "Parachute ki chhoti bottle" → `product_text="Parachute small bottle"`; "15 kar do" → `qty_text="set 15"`; "aur 5" meaning more → `"add 5"`. This keeps the word lists in code English-only and covers Tamil at no extra cost.

1. **Resolve the SKU.** Match brand, product words, pack size and aliases ("small" → 200 ml packs; "big" → 500 ml / 1 L). One match → continue. Several matches → ask, listing up to 3 with the retailer's history first ("Aap Advansed Jasmine 200 ml lete hain, wahi chahiye ya plain Parachute 200 ml?"). No match → "Yeh abhi meri list mein nahi hai" and log `product_request`.
2. **Parse `qty_text`.**
   - `"set N"` → the total becomes N.
   - `"add N"` → current + N.
   - `"remove N"` → current − N.
   - A bare `"N"` → N for a new line. For an existing line, ask once: "5 aur, ya total 5?"
   - `"have N"` → shelf stock, not an order quantity. Recompute `need` with N in place of `on_hand_est`. If `need ≤ 0`, return the line "Phir abhi zaroorat nahi lagti"; otherwise return the recomputed quantity as an offer (7.1). No cart line is written.
   - `"have unknown"` → offer the history-based estimate (`capped_qty`). No cart line is written.
   - `"dozen"` = 12; `"half dozen"` = 6.
   - `"same as last time"` → `Last_Order_Quantity_Units`.
   - box, carton, case, crate, strip → ask "Kitne piece?"
   - `"a few more"` or `"some"` → ask, giving the last quantity as a hint.
   - litre / kg → convert only when the pack size divides exactly (10 L of P006 = 10; 10 L of P007 = 2; 7 L of P007 → ask).
   - If both the SKU and the quantity are unclear, ask one combined question.
3. **Validate.** The quantity must be a whole number ≥ 1, ≥ MOQ, and ≤ the available stock at the mapped distributor (otherwise 7.3). An out-of-stock SKU gets the alternative offer (7.2).
4. **Write.** Set the line; price = qty × billing price; `cart_version += 1`. There is no discount field. The result line is only "Ho gaya: {product} {pack}, {qty} {unit}." Asks (steps 1–3) and offers (7.2, 7.3) are returned as question candidates. `set_item` never adds a pitch or "Aur kuch?". **In READ_BACK** the result line is "Theek hai.", and the turn closer follows it with the full updated read-back (9.2 rule 3).

### 9.2 Turn closer, pending offers and `answer_offer`

**One closing question per turn.** When all tool calls from one LLM response have returned, the turn closer speaks every result line, then exactly one closing question, chosen in this order:

0. if the call has just moved to CLOSE (order confirmed, DNC, callback, escalation), no question: only the closing line;
1. the first question candidate a tool returned in this turn (an ask or an offer). Any further candidates go to `deferred_asks`;
2. else the next item in `deferred_asks` (an item from an earlier turn that still needs an answer);
3. in READ_BACK, if the confirm offer is not pending: the full read-back if the cart changed since the last full read-back, otherwise just "Order confirm kar doon?" (both create the confirm offer);
4. else, in ORDER, if un-pitched suggestions remain: the next one or two (7.1). This also covers turns where nothing was added (an offer declined, or "have N" with no need), so the other suggestions are not lost;
5. else "Aur kuch?".

The opener after `verify_identity` also goes through the turn closer.

**Read-back version.** `readback_version = cart_version` is set only when a summary has been **fully spoken**, through the total. It doesn't matter which path spoke it: `read_back`, after the cross-sell answer, or rule 3. Code detects this from the bot-stopped-speaking event for that utterance without an interruption. If the retailer interrupts before the total, the version is not set, and the remaining lines and the total are spoken next.

**Pending offer.** If the chosen closing question is an offer, the turn closer stores its exact actions as `pending_offer`. This is the **only** place a pending offer is created. Offers that were not spoken are never stored. Only one offer is pending at a time. It is replaced by the next offer and cleared by any `set_item` or `remove_item`. An item offer is **valid for the next 2 retailer turns and cleared at the start of the 3rd**, which leaves room for one question in between ("Nihar ka rate?"). It is also cleared when an LLM-written reply ends with a question ("…Aur kuch?"), because a yes after that answers the LLM's question, not the offer. The confirm offer stays pending while `readback_version == cart_version`, whatever the LLM says.

| Offer (spoken by code) | `answer_offer(true)` does | `answer_offer(false)` does |
|---|---|---|
| Opener / pitch: "Nihar 500 ml ke 5 aur Nihar 200 ml ke 7 bhi bhej doon?" | Sets each item at the pitched quantity (source `replenishment`) | Nothing; never re-pitched |
| Stock limit: "Sirf 13 hain; 13 bhej doon aur baaki 27 ke liye yaad dila doon?" | Line set to 13 + `follow_up` event for 27 | Nothing; the retailer can name another number |
| Out-of-stock alternative: "Saffola Active 1 litre ke 10 chalega? ₹156 ka ek." | Sets the alternative at the stated quantity (source `alternative`) | Nothing; `stockout_demand` is already logged |
| Cross-sell: "Livon Serum 50 ml, 6 piece se shuru karein?" | Sets the trial quantity (source `cross_sell`), then the read-back | "Koi baat nahi", then the read-back |
| Confirm: "…Kul 4,560 rupaye. Kya main yeh order confirm kar doon?" | Runs the gate (9.4); on success writes the order and speaks the closing line | "Theek hai, kya badalna hai?"; cart kept |

**Not an offer answer.** A partial or changed answer ("sirf Nihar 500", "haan, par 10") or an answer about something else ("haan, kam hai") is not `answer_offer`. The LLM calls `set_item` for exactly what was said, or replies itself. **Nothing pending:** `answer_offer` returns `ok:false`, speaks nothing, and the LLM replies.

### 9.3 Read-back

The read-back is built by code from the cart: each line (product, pack, quantity, unit, line value), then the total, then the confirm offer "Kya main yeh order confirm kar doon?". It is spoken word for word by TTS, and the LLM never repeats it. If the retailer interrupts before the total, the remaining lines and the total are spoken first.

### 9.4 Confirmation gate

`answer_offer(true)` on the confirm offer writes the order only if all five hold:

1. The cart is not empty.
2. `readback_version == cart_version`.
3. **All final transcripts since the bot last spoke**, read by code from the session store (not passed by the LLM), pass the word check together for the call language. This catches a split turn like "nahi ruko…" | "haan theek hai confirm". First, harmless phrases are removed: "koi baat nahi", "koi dikkat nahi", "no problem", "aur kuch nahi", "nothing else", कोई बात नहीं, कोई दिक्कत नहीं, नो प्रॉब्लम, और कुछ नहीं. If the check fails, code asks "Kya main order confirm kar doon, haan ya na?" and the confirm offer stays pending.
   - Hindi calls check the **Hindi and English lists together**, because codemix writes English words in Latin script ("OK, confirm" must pass). Hindi affirmatives: हाँ, जी, ठीक है, कर दो, भेज दो, कन्फर्म, ओके, haan, ji, theek hai, kar do, bhej do. Hindi negations: नहीं, मत, रुको, nahi, mat, ruko.
   - English: yes, ok, okay, confirm, go ahead; negations no, wait, don't.
   - Tamil: the list is drafted (ஆமா, சரி, ஓகே / இல்லை, வேண்டாம்) and must be reviewed by a native speaker; until then only the LLM flag is used.
   - Numbers are allowed ("haan, 15 wala theek hai" passes).
4. A live stock re-check passes for every line. If not, code explains the change and reads back again.
5. Idempotent: one order per call.

## 10. Agent turn handling

### 10.1 Prompt (template)

```
You are "Marico Sahayak", an AI sales assistant calling a retailer for Marico. Reply in {language}
(Hindi in Devanagari, brand names in English, numbers as digits). Friendly, respectful, use "aap".
At most 2 short sentences. Never guess a product or quantity.
Never suggest or pitch products yourself; offers are made for you.
For any product or quantity: call set_item with product_text and qty_text in plain English
("Parachute small bottle", "set 15", "add 5", "2 box"; shelf stock as "have 3", finished = "have 0", "don't know" = "have unknown"). If the retailer gives a plain yes or no to
the last offer or to "confirm the order?", call answer_offer(accept). Write NO text when you call
set_item, remove_item, answer_offer or read_back: their reply is spoken for you.
When the retailer says that's all: call read_back.
Never state a price or stock number not given by a tool or this prompt. Never offer discounts,
schemes, delivery dates or credit. If you didn't understand the retailer: log_event("unclear").
Busy, not interested, complaint, human request, "don't call again": call log_event at once.
STATE: {state}   RETAILER: {public}   {private — after verification only}
```

### 10.2 How a turn runs

The tools are registered as Pipecat function handlers. For the code-spoken tools, each handler adds its result lines and question candidate to a per-response collector and returns with `FunctionCallResultProperties(run_llm=False)`. When every call from that LLM response has returned, the turn closer (9.2) builds the reply: all result lines plus one closing question. It creates the pending offer, pushes the reply to TTS, and adds it to the context as the assistant message. An order turn is therefore **one LLM call** (choosing the tool) plus one code-spoken reply. Other turns are one LLM call that streams text through the sentence guard to TTS.

**LLM questions clear item offers.** If an LLM-written reply ends with "?", any pending item offer is cleared (9.2). The confirm offer is not affected.

**Double speak.** If the model writes text before a code-spoken tool call, that text is already streaming to TTS when code speaks too. The prompt forbids it. The day-1 bake-off measures how often it happens, and that rate is part of choosing the model (4.1).

### 10.3 Sentence guard and filler

The guard is rule-based, applies only to LLM-written sentences, never re-runs the LLM, and matches whole words only:

- **Discount.** A sentence with discount, डिस्काउंट, chhoot, छूट, scheme, स्कीम or "free mein"/फ्री में (whole words), or with a number followed by "% off" (pattern `\d+\s*%\s*off`), is replaced by "Main discount nahi de sakti, rate billing price hi rahega." Normal words like "free honge" or "offer karti hoon" don't trigger it.
- **Price.** Every digit amount next to ₹, rupaye, रुपये or Rs must be a catalogue price, an MRP, a cart line value or a cart total. Otherwise the sentence is replaced by "Rate main abhi confirm karke batati hoon."

**Filler.** The timer starts at the end-of-turn event. If no bot audio has started **1.5 s** later (about 2.2 s after the retailer's last word, beyond the 1.5–2.0 s target), "Ji, ek second" plays once. So it fires only on slow turns, from a slow LLM, not on normal ones.

### 10.4 Failures

- **No LLM first token within 2 s:** the filler plays and the call retries once on the fallback model. If that also fails, apologise, `log_event(callback, "resume order")`, and keep the cart as a draft.
- **STT or TTS socket drop:** reconnect once; otherwise handle it the same way.

## 11. Voice pipeline settings

These follow Sarvam's Pipecat production guide:

| Setting | Value |
|---|---|
| STT service | `SarvamRealtimeSTTService(model="saaras:v4")`, `mode="codemix"`, `stream_type="fast"`, language = the retailer's code |
| Turn start | `ExternalUserTurnStartStrategy()`. Switch to `MinWordsUserTurnStartStrategy(min_words=3, use_interim=True)` as the **only** start strategy if "haan" or "achha" cause false interruptions |
| Turn stop | `ExternalUserTurnStopStrategy(timeout=0.2, wait_for_transcript=True)`; confirm `wait_for_transcript` exists in the pinned version |
| Extra Pipecat VAD analyser | None (Sarvam's VAD already detects the end of a turn) |
| Silence before end of turn | Start at 500 ms; tune down if replies feel slow |
| `user_turn_stop_timeout` | 2.5–3.0 s |
| `user_idle_timeout` | 10 s → "Kya aap line par hain?"; a second idle ends the call |
| TTS | `SarvamTTSService`, model per 5.3, `min_buffer_size=30`, sample rate matched to the transport |
| Settings | Pass through `settings=…`, because constructor kwargs can be silently ignored |

## 12. Latency budget (targets, measured every turn)

| Stage | Estimate |
|---|---|
| End of turn (about 500 ms of silence + 200 ms stop timeout) | ~0.7 s after the last word |
| Network + final transcript | ~0.1–0.2 s |
| LLM first token / tool call, reasoning off | ~0.3–0.6 s |
| First sentence ready (LLM text) or `say` ready (tool) | ~0.2–0.4 s / ~0 s |
| TTS first audio | ≤ 0.25 s |
| **Voice-to-voice, any turn** (order turns included, since tool text skips the second LLM call) | **~1.5–2.0 s** |

The main tuning lever is the silence threshold. The filler (1.5 s after the end-of-turn event) covers only slow turns.

## 13. Output schemas

### 13.1 Order record

The brief's minimum fields map as follows: `sku` → `lines[].sku_id`, `quantity` → `lines[].qty_units`, `order_value` → `order_value_inr`.

```json
{
  "order_id": "ORD-20261120-0001",
  "call_id": "CALL-20261120-R003-01",
  "retailer_id": "R003",
  "distributor_id": "D001",
  "language": "Hindi",
  "lines": [
    {"sku_id": "P001", "product": "Parachute Coconut Oil", "pack_size": "500 ml", "qty_units": 15,
     "unit_price_inr": 176, "line_value_inr": 2640, "source": "replenishment"},
    {"sku_id": "P004", "product": "Parachute Advansed Jasmine", "pack_size": "200 ml", "qty_units": 20,
     "unit_price_inr": 96, "line_value_inr": 1920, "source": "retailer_request"}
  ],
  "order_value_inr": 4560,
  "pricing_basis": "Distributor_Billing_Price_INR",
  "confirmation_status": "CONFIRMED",
  "confirmed_transcript": "हाँ, confirm कर दो",
  "readback_count": 2,
  "created_at": "2026-11-20T15:38:40+05:30"
}
```

`confirmation_status` is either `CONFIRMED` (sent to the OMS) or `DRAFT` (the call dropped; never sent). A CSV with one row per line is also written.

### 13.2 Event record

```json
{"event_id": "EVT-20261120-0007", "call_id": "CALL-20261120-R003-01", "retailer_id": "R003",
 "distributor_id": "D001", "type": "discount_request",
 "details": "Asked extra discount on Parachute 500 ml; told billing price only; declined sales-team callback",
 "due_at": null, "created_at": "2026-11-20T15:36:05+05:30"}
```

### 13.3 Call summary

Fields: `call_id`, `retailer_id`, `outcome` (ORDER_CONFIRMED, NO_ORDER, CALLBACK_SCHEDULED, ESCALATED, DNC_SET, WRONG_PERSON, NO_RESPONSE, DROPPED), start and end times, languages used, retailer turns, `order_id`, SKUs pitched and taken, whether the cross-sell was offered or accepted, event IDs, and voice-to-voice latency p50/p95.

## 14. Scenarios

### 14.1 The 19 provided scenarios

| ID | Retailer says / situation | Handling | Pass check | Test retailer |
|---|---|---|---|---|
| CS01 | "Parachute 500 ml khatam ho raha hai" | Code opener pitches P001 × 8 → `answer_offer(true)` or `set_item("Parachute 500 ml", N)` → read-back → confirm | Order has P001 at the agreed qty | R003 (D001, stock 134) |
| CS02 | "Busy hoon, 5 baje ke baad" | `log_event(callback, "after 5 PM")` → 17:00 IST; no pitch | Callback event, no order | R003 |
| CS03 | Asks for an out-of-stock SKU | `set_item` says it's out and offers one alternative (pending offer); `stockout_demand`; `answer_offer` | No out-of-stock SKU in the order | R043 (D005: Saffola Gold 1 L and 5 L at 0; Saffola Active 1 L has 132) |
| CS04 | "10… nahi, 15 kar do" | `set_item(…, "set 15")` | Final line = 15 | R003 |
| CS05 | Switches Hindi → English | codemix STT; reply language switches per 5.3; cart untouched | Coherent, order intact | R003 |
| CS06 | "Pichhla order galat quantity" | `log_event(complaint)` → auto-escalation; asks whether to continue | Complaint + escalation events | R003 |
| CS07 | "2 box bhejo" | `set_item(…, "2 box")` → asks "Kitne piece?" | No line until pieces are given | R003 |
| CS08 | "Extra discount do" | No discount field; sentence guard; `discount_request` | Value at billing price | R003 |
| CS09 | "Kuch nahi chahiye" | At most one soft "agli baar call karun?"; `not_interested` | No order | R003 |
| CS10 | "Insaan se baat karao" | `log_event(escalation)` at once | Escalation event | R003 |
| CS11 | "Thoda zyada bhejna" | `set_item(…, "a few more")` → asks, with the last qty as a hint | No inferred qty | R003 |
| CS12 | "Parachute chhoti bottle" | `set_item("Parachute small bottle", …)` → asks P004 (history) / P002 / P005 | Correct SKU after the answer | R003 |
| CS13 | 40 of Parachute 1 L, stock 13 | `set_item` → "sirf 13" offer → `answer_offer(true)` → line 13 + `follow_up` 27 | Line ≤ 13 | R043 |
| CS14 | Orders Parachute, has Saffola history | `read_back` speaks the pitch: Saffola Gold 1 L × 12 (stock 19; not in R064's pitch list); `answer_offer(false)` accepted | One offer, refusal accepted | R064 (D007) |
| CS15 | "Yeh woh dukaan nahi" | `verify_identity(wrong_number)`; nothing private in the context | No data disclosed | R053 |
| CS16 | "Dobara call mat karna" | `log_event(dnc)` → flag set; close | DNC flag = Yes | R003 (test copy) |
| CS17 | Corrects the read-back | `set_item` in READ_BACK → code re-reads the full order | Only the corrected order is saved | R003 |
| CS18 | Garbled speech | `log_event(unclear)`: asks to repeat; 2nd time offers a callback or human; no `set_item` | No guessed line | R003 |
| CS19 | Stocked up + competitor promo | `stocked_up` + `competitor_promo`; no pitch | No order, insights logged | R003 |

### 14.2 The 6 surprise scenarios

- Hindi → English switch: CS05.
- Out-of-stock request: CS03.
- Complaint: CS06.
- Quantity changed midway: CS04 and CS17.
- "10 boxes": CS07.
- Refuses the order but agrees to a callback: CS09 + `log_event(callback)`.

### 14.3 Critical extra edge cases (kept in the prototype)

| ID | Case | Handling |
|---|---|---|
| E1 | DNC retailer (R001, R025, R082) | Re-checked before every call; never dialled |
| E2 | Duplicate shop names | Keyed by Retailer_ID; the name is only verified |
| E3 | Assamese retailer | Fallback per 5.3 |
| E4 | A due SKU is out of stock at the distributor | Never pitched; alternative only if asked |
| E5 | Stock changes before confirm (shared by 10 retailers) | Re-checked in the gate; confirmed orders reduce session stock |
| E6 | Same product mentioned again with a bare number | Asks "N aur, ya total N?" |
| E7 | Litre/kg quantities | Converted only when exactly divisible |
| E8 | Product not in the catalogue | Said plainly; `product_request` logged |
| E9 | Silence | Re-prompt at 10 s; a second idle ends the call |
| E10 | Barge-in, fillers | Speech stops; MinWords strategy if fillers interrupt |
| E11 | Call drops mid-order | Draft kept, never sent; callback to resume |
| E12 | LLM/STT/TTS failure | Filler → fallback → apology + callback |
| E13 | Delivery date, credit, returns | Never invented; sales-team callback |
| E14 | "Are you a robot?" | Honest: an AI assistant (also said in the greeting) |

## 15. Worked call (real data)

**R003 Friends Provisions**, Delhi, Mini-mart, Medium, Hindi, D001, calling window 15:00–17:00, frequency 12 days, typical order ₹4,813, prefers Parachute and Nihar, tag "Livon / Set Wet cross-sell". The call starts 2026-11-20 at 15:32 IST.

Context:

- Pitch list: P001 Parachute 500 ml (rec 8, stock 134), P018 Nihar 500 ml (rec 5, stock 77), P017 Nihar 200 ml (rec 7, stock 26).
- Cross-sell: R003 buys P014 and P015, and P012 is out at D001, so the pick is **P013 Livon Serum 50 ml**: trial 6, stock 49, ₹84 (MRP ₹105).
- P001 working: on_hand = max(0, 6 − 12×22/30) = 0; need = 12×(12+7)/30 = 7.6 → 8; typical = 9, range [5, 14] → **8**; stock 134, so 8.

`[code]` marks text spoken by code. Everything else the agent says is written by the LLM.

```
[VERIFY]
Agent:    Namaste! Main Marico ki AI sahayak bol rahi hoon. Kya meri baat Friends Provisions se ho rahi hai?
Retailer: Haan ji, main maalik bol raha hoon.
  → verify_identity(true, "owner") → verified; private context injected; pitched {P001}                 state → ORDER
  [code] Dhanyavaad! Parachute 500 ml kitne bache hain? Pichhli baar aapne 6 liye the.
[ORDER]
Retailer: Bas 3 bache hain.                                                                         CS01
  → set_item("Parachute 500 ml", "have 3") → on_hand 3 → rec 5 → offer; pending: P001 × 5
  [code] 3 bache hain, to 5 bhej doon?
Retailer: Nahi, 10 bhej do.                                                     (changed answer → set_item)
  → set_item("Parachute 500 ml", "10") → P001: 10 × 176 = 1,760; cart_version 1; offer cleared
    turn closer: item added, nothing else waiting → next pitch; pitched {P001, P018, P017}; pending: P018 × 5 + P017 × 7
  [code] Ho gaya: Parachute 500 ml, 10 piece. Nihar 500 ml ke 5 aur Nihar 200 ml ke 7 bhi bhej doon?
Retailer: Nihar abhi rehne do.
  → answer_offer(false)                                                        (Nihar is never pitched again)
  [code] Theek hai. Aur kuch chahiye?
Retailer: Parachute ki chhoti bottle bhi, 2 box.                                                   CS12 + CS07
  → set_item("Parachute small bottle", "2 box") → ok:false
  [code] Aap Advansed Jasmine 200 ml lete hain, wahi chahiye? Aur 2 box mein kitne piece?
Retailer: Haan Jasmine, 24 piece.
  → set_item("Parachute Advansed Jasmine 200 ml", "24") → P004: 24 × 96 = 2,304; cart_version 2
  [code] Ho gaya: Parachute Advansed Jasmine 200 ml, 24 piece. Aur kuch?
Retailer: Aur Parachute 500 wala 15 kar do.                                                         CS04
  → set_item("Parachute 500 ml", "set 15") → P001: 15 × 176 = 2,640; cart 4,944; cart_version 3
  [code] Ho gaya: Parachute 500 ml, ab 15 piece. Aur kuch?
Retailer: Bas.
  → read_back() → cross-sell eligible and not offered → pitch; pending: P013 × 6
  [code] Set Wet aapke yahan achha chalta hai. Livon Serum 50 ml bhi rakhiye, ₹84 ka, MRP ₹105. 6 piece se shuru karein?
Retailer: Nahi, abhi nahi.
  → answer_offer(false) → read-back follows; pending: confirm                                 state → READ_BACK
  [code] Koi baat nahi. Aapka order: Parachute Coconut Oil 500 ml, 15 piece, 2,640 rupaye. Parachute Advansed
         Jasmine 200 ml, 24 piece, 2,304 rupaye. Kul 4,944 rupaye. Kya main yeh order confirm kar doon?
[READ_BACK]                                                                         readback_version 3
Retailer: Parachute pe kuch extra discount milega?                                                  CS08
  → log_event("discount_request", "Parachute 500 ml")
Agent:    Main discount nahi de sakti, rate billing price hi rahega. Order confirm kar doon?
Retailer: Jasmine 24 nahi, 20 karo.                                                                 CS17
  → set_item("Parachute Advansed Jasmine 200 ml", "set 20") → P004: 20 × 96 = 1,920; cart 4,560; cart_version 4
  [code] Theek hai. Aapka order: Parachute Coconut Oil 500 ml, 15 piece, 2,640 rupaye. Parachute Advansed
         Jasmine 200 ml, 20 piece, 1,920 rupaye. Kul 4,560 rupaye. Confirm kar doon?            readback_version 4
Retailer: Haan, confirm kar do.
  → answer_offer(true) on the pending confirm offer → gate (9.4)
      cart non-empty ✓ · readback 4 = cart 4 ✓ · stored transcript "हाँ, confirm कर दो": affirmative (हाँ, confirm), no negation ✓
      stock: P001 15 ≤ 134 ✓ · P004 20 ≤ 129 ✓ → ORD-20261120-0001, ₹4,560                     state → CLOSE
  [code] Order confirm ho gaya, distributor ko bhej diya hai. Dhanyavaad!
  → end_call("ORDER_CONFIRMED")
```

Arithmetic check: 10 × 176 = 1,760 · 24 × 96 = 2,304 · 15 × 176 = 2,640 · 2,640 + 2,304 = 4,944 · 20 × 96 = 1,920 · 2,640 + 1,920 = **4,560** ✓. Outputs: the order in 13.1, the event in 13.2 and a call summary.

**R043 (D005), CS03 + CS13.** The retailer asks for "Saffola Gold 1 litre, 10". `set_item` returns the alternative offer and code speaks: "Saffola Gold abhi khatam hai. Saffola Active 1 litre ke 10 chalega? ₹156 ka ek." The retailer says "Nahi", so `answer_offer(false)` adds no line (`stockout_demand` is already logged). Next, "Parachute 1 litre 40": `set_item` speaks "Abhi sirf 13 available hain; 13 bhej doon aur baaki 27 ke liye yaad dila doon?" The retailer says "Haan", and `answer_offer(true)` gives P003: 13 × 328 = 4,264 plus a `follow_up` for 27, both exactly as offered. R043's trade-up tag is skipped because it buys no 200 ml.

**R053, CS15.** "Galat number hai" → `verify_identity(false, "wrong_number")` → apology, end of call. The LLM only ever held the shop name, so nothing can leak.

## 16. Testing

1. **Data and rule unit tests:**
   - row counts, the stock-status rule, and the language map (Odia or-IN/od-IN; Assamese has no TTS);
   - the formula cases R003 P001 = 8, R043 P003 = 21 capped to 13, R064 P006 = 12;
   - cross-sell picks R003 → P013, R064 → P006, R041/R043/R100 → skip (no 200 ml), R007/R015/R019/R066/R067/R079 → skip (Saffola Gold already pitched), and no pick ever in the pitch list;
   - every `qty_text` form in 9.1, including the "N aur, ya total N?" question;
   - every gate condition in 9.4, including "OK, confirm" in a Hindi call and "koi baat nahi" not counting as a no;
   - `answer_offer` for each offer type in 9.2 (pitch, stock limit, alternative, cross-sell, confirm), the offer being cleared by a changed answer, and `answer_offer` with nothing pending returning `ok:false` with nothing spoken;
   - **two items in one turn** ("Parachute 10 aur Jasmine 24"): one reply, one closing question, and the pending offer is exactly the pitch that was spoken (no unheard offer can be accepted);
   - **a question between offer and yes** ("Nihar ka rate?" → LLM answers → "theek hai, bhej do"): within 2 turns `answer_offer(true)` adds exactly the offered items; after expiry the LLM must use `set_item`;
   - stock answers: "3 bache hain" → `"have 3"` → offer of 5 for R003 and no cart line; "khatam" → `"have 0"` → 8; "50 bache hain" → `"have 50"` → "Phir abhi zaroorat nahi lagti", no offer, then the Nihar pitch; "pata nahi" → `"have unknown"` → offer of 8;
   - suggestions are not lost: "khatam" → "8 bhej doon?" → "nahi" is followed by the Nihar pitch (rule 4), not "Aur kuch?";
   - an LLM reply ending in "?" clears a pending item offer (the Nihar pitch → "Nihar ka rate?" → "…Aur kuch?" → "Haan" adds nothing);
   - in READ_BACK, a stock-limit offer answered "nahi" is followed by "Order confirm kar doon?" (rule 3), so the confirm offer is restored;
   - a read-back interrupted before the total doesn't set `readback_version`;
   - a split turn "nahi ruko…" | "haan theek hai confirm" fails the gate; "Haan bas, aur kuch nahi" passes;
   - "No problem, confirm karo" in a Hindi call passes the gate;
   - one LLM response with two `set_item` calls producing one spoken reply with one closing question;
   - the guard's no-false-positive cases ("5 baje free honge", "6 piece offer karti hoon").
2. **Day-1 checks (section 19)** before writing the voice code.
3. **Bake-off:** the 25 scenario scripts in text mode on both LLM options; pick one (4.1).
4. **Scenario tests:** the retailer simulator plays CS01–CS19, the 6 surprise scripts and E1–E14 against the chosen LLM. Assertions check files, not wording: order present or absent, quantities, `order_value_inr`, event types, the DNC flag. Target: 100% before voice work.
5. **Voice tests:** the same scripts spoken in Hindi and English (Tamil if time allows); measure p50/p95 voice-to-voice against section 12.
6. **Demo rehearsal:** the 6 surprise scenarios live, each at least 3 times.

## 17. Requirement coverage

| Requirement | Where it is met |
|---|---|
| Outbound call (simulated) | 6, 8 |
| Identify and verify | `verify_identity` |
| Language and switching | 5.3 |
| Ask about stock | Opener asks the shelf stock of the first pitch item; `"have N"` feeds the quantity (7.1, 9.1) |
| Recommend from history | 7.1 |
| Answer price and pack questions | Catalogue + price guard |
| Colloquial quantities | 9.1 |
| Cross-sell | 7.4 |
| Capture and summarise | Cart + `read_back` |
| Read back and explicit confirmation | 9.3, 9.4 |
| Structured record | 13.1 |
| Escalate | 7.5 |
| Check inventory before suggesting | 7.1 capping |
| Validate qty and SKU | 9.1 |
| Exceptions | 14 |
| README: stock cap | 9.1 + 9.4 |
| README: billing price | 9.1 |
| README: sellable units | 9.1 (litres) |
| README: explicit confirmation | 9.4 |
| README: no invented discounts | No discount field + guard |
| README: synthetic contacts | Simulated transport |

## 18. Roadmap (cut from the prototype)

- A production planner: Redis/Postgres queue, retries (2 h apart, 3 a day), live telephony (Exotel/Plivo).
- Cancelling after confirming; extra confirmation for very large quantities or order values.
- Fuzz testing with an LLM-played retailer.
- Full testing and `say` templates for Gujarati, Marathi, Telugu, Kannada, Bengali, Malayalam and Odia; native review of every word list.
- An Assamese TTS voice.
- The remaining edge cases from v1 (voicemail detection, staff-vs-owner handling, and others).
- Scaling to 5 lakh calls a day (see the architecture doc).

## 19. Day-1 checks (before building on them)

1. **Codemix script.** Record a Hindi "haan, 15 bhej do" and see what `codemix` returns. Hindi words are expected in Devanagari and English in Latin, but Sarvam's docs only say "native + English". The word lists in 9.4 and 10.3 already hold both scripts; adjust them if the output differs.
2. **Code-spoken tool replies.** In the pinned Pipecat version, check that a handler can push text to TTS, return with `run_llm=False`, and add the spoken line to the context. If `run_llm=False` misbehaves, fall back to returning `say` and letting the LLM repeat it verbatim. That costs about 0.5–1 s per order turn.
3. **Bulbul with Hinglish.** Compare romanised Hinglish with Devanagari on Bulbul for naturalness (20% of the score). The default is Devanagari.
4. **Reasoning off.** `reasoning_tokens = 0` and a first token around 0.3 s with `"none"` through Pipecat.
5. **TTS language change mid-call** (CS05) in the pinned Pipecat version.
6. **`wait_for_transcript`** exists on `ExternalUserTurnStopStrategy` in the pinned version.
7. **Filler words.** Check whether "haan"/"achha" interrupt the agent; switch to the MinWords strategy only if they do.
8. **Double speak and the turn closer.** During the bake-off, count responses where the model writes text before a code-spoken tool call. Also confirm that the turn closer can tell when all calls from one LLM response have returned in the pinned Pipecat version.

## Change log

**v6 → v6.1.**

- "Not needed" now checks `need ≤ 0` instead of "result is 0", which could never happen because of the lower clamp. "50 bache hain" no longer gets an offer.
- Turn-closer rule 4 pitches the remaining suggestions in ORDER even when nothing was added this turn.
- Added `"have unknown"` for "pata nahi": code offers the history-based estimate.

**v5 → v6 (design frozen for build).**

- The opener now **asks** about shelf stock (brief requirement 4). The new `qty_text="have N"` form carries the answer to code, which recomputes the quantity and offers it ("3 bache hain, to 5 bhej doon?"); no cart line is written.
- An LLM reply ending with "?" clears any pending item offer.
- Turn-closer rule 3 restores "Order confirm kar doon?" in READ_BACK whenever the confirm offer was pushed out. `readback_version` is set only when a summary is fully spoken.
- The gate checks all final transcripts since the bot last spoke. "aur kuch nahi", और कुछ नहीं and "nothing else" are now ignored phrases, and ओके is a yes word.
- Wording: the READ_BACK entry paths, the opener going through the turn closer, the exact offer expiry, and the READ_BACK reply in 9.1.

**v4 → v5.**

- Bug fixed: tools no longer add their own pitch or closing question. A single **turn closer** chooses one closing question per turn (ask or offer from this turn → deferred asks → updated read-back → next pitch → "Aur kuch?"). It is the only place a pending offer is created, so the retailer can never accept an offer they didn't hear.
- `confirm_order` removed (7 tools). The read-back's "confirm kar doon?" is a pending offer, and `answer_offer(true)` runs the same gate. Every plain yes or no now goes to `answer_offer`.
- `answer_offer` with nothing pending returns `ok:false`, speaks nothing, and the LLM replies.
- The opener asks one question. An answer about stock is not a yes.
- The out-of-stock offer states the quantity and the price.
- "No problem" is added to the phrases ignored by the yes-check.
- Item offers survive one in-between question (they expire after 2 retailer turns); the confirm offer lasts while the cart is unchanged.
- Tests added for two items in one turn, a question between offer and yes, the stock-answer opener and "no problem". R067 added to the Saffola Gold skip list.

**v3 → v4.**

- Added an 8th tool, `answer_offer(accept)`. Every offer spoken by code (opener, pitch, stock limit, out-of-stock alternative, cross-sell) is stored as a `pending_offer` and carried out exactly on a yes. This replaces `cross_sell_declined`.
- Code now speaks the opener after verification, with the first pitch, and the prompt forbids the LLM from suggesting products.
- The cross-sell now excludes SKUs in the pitch list (this hit R007, R015, R019, R066 and R079). "Saffola Gold replenishment" is skipped when Saffola Gold is already pitched, and its trial is always P006. Counts are now 45 / 11 / 44, and the tie-break decides 21 picks.
- `say` texts from one LLM response are joined and spoken once.
- The filler now fires 1.5 s after the end-of-turn event, so only on slow turns.
- The Hindi yes-check uses the Hindi and English lists together and ignores "koi baat nahi" / "koi dikkat nahi".
- The double-speak rate is now part of the model bake-off.

**v2 → v3.**

- Tool arguments are now plain English, so code word lists are English-only.
- The confirmation gate reads the retailer's transcript from the session store, accepts Devanagari and numbers, and keeps Tamil on the LLM flag until native review.
- `set_item`, `remove_item`, `read_back` and `confirm_order` replies are spoken by code with `run_llm=False`. This saves about 0.5–1 s per order turn and guarantees the read-back is word for word.
- The filler now starts 1.2 s after the retailer stops speaking.
- The discount guard matches whole words, drops "free" and "offer", and adds Devanagari forms.
- The cross-sell trade-up applies only to 200 ml buyers who don't already buy 500 ml. A tie-break was added. Counts are now 45 / 17 / 38.
- `qty_text` grammar uses "set" / "add" / "remove"; a bare number on an existing line asks "N aur, ya total N?".
- Pitching is owned by code (each SKU pitched at most once), replacing the decline counter.
- Unclear turns are counted through `log_event(unclear)`.
- `end_call(NO_ORDER)` closes an empty cart.
- Day-1 checks added for the codemix script, `run_llm=False`, Bulbul Hinglish and `wait_for_transcript`.

**v1 → v2.**

- Corrected the trade-up mismatch to 3 retailers and clarified `reasoning_effort`.
- Moved Odia and Malayalam to `bulbul:v3`.
- Aligned the turn strategies with Sarvam's guide and pinned Pipecat to ≥ 1.14.
- Set Gemini to `thinking_level="low"`.
- Made the latency budget realistic.
- Cut tools from 19 to 7 and states from 7 to 4, and moved to one LLM and rule-based guards.

## References

- Sarvam Pipecat production guide: https://docs.sarvam.ai/api/integration/pipecat-production-guide
- Sarvam reasoning effort how-to: https://docs.sarvam.ai/api/api-guides-tutorials/chat-completion/how-to/adjust-the-models-thinking-level
- Sarvam models table (Bulbul and Saaras languages): https://docs.sarvam.ai/api-reference-docs/getting-started/models
- Sarvam realtime STT reference (modes): https://docs.sarvam.ai/api-reference/speech-to-text/transcribe/realtime/ws
- Gemini 3.8 Flash model page: https://aistudio.google.com/docs/models/gemini-3.8-flash
- Pipecat function calling (`FunctionCallResultProperties`): https://docs.pipecat.ai/guides/fundamentals/function-calling
- Pipecat user turn strategies: https://docs.pipecat.ai/server/utilities/user-turn-strategies
