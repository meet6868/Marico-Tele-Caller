# Marico GT Voice Sales Agent — prototype

Build of `Marico_Voice_Agent_DESIGN.md` (v6). The LLM talks; code decides stock, prices, SKUs, units, offers and the
confirmation gate, and code speaks every order line, offer and read-back.

Design: `Marico_Voice_Agent_DESIGN.md`. Architecture, business logic, impact and roadmap (deliverables B–E): `Marico_Voice_Agent_Architecture_Impact_Roadmap.md`.
Slides: `slides/Marico_Voice_Agent_Solution_Presentation` (5 slides: architecture, tech stack, integrations) and `slides/Marico_Voice_Agent_Scalability_Approach` (3 slides: pilot to 5 lakh retailers), each as PPTX and PDF.

## Setup

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
cp .env.example .env        # add SARVAM_API_KEY and GEMINI_API_KEY
```

## Commands

| Command | What it does | Needs keys |
|---|---|---|
| `.venv/bin/python -m pytest -q` | Unit tests + all scenario scripts | No |
| `.venv/bin/python app.py test` | All scenario scripts with the scripted LLM | No |
| `.venv/bin/python app.py plan --demo` | Today's call list (DNC filtered, due, priority) | No |
| `.venv/bin/python app.py bakeoff sarvam` | Same scripts with a real LLM: pass rate, double speak, first-token p50 (design 4.1) | LLM key |
| `.venv/bin/python app.py ping sarvam` | Day-1 check 4: first-token latency, reasoning tokens, one tool call | LLM key |
| `.venv/bin/python app.py chat R003` | Talk to the agent by typing | LLM key |
| `.venv/bin/python app.py voice` | Browser voice demo (Sarvam STT/TTS, Sarvam LLM by default) | Sarvam key |

Output records go to `runs/`: `orders/ORD-*.json` + `orders.csv`, `events/EVT-*.json` + `events.jsonl`,
`calls/CALL-*.json` (summary) and `.transcript.json`, `dnc_updates.json`.

## Layout

| Path | Design section |
|---|---|
| `data/loader.py` | 5 — loads and validates the Excel pack (fails loudly if a fact the design relies on breaks) |
| `engine/recommend.py`, `planner.py`, `cross_sell.py` | 6, 7.1, 7.4 — exact Fraction arithmetic |
| `engine/sku_resolver.py`, `qty_parser.py` | 9.1 — plain-English product and quantity text |
| `agent/tools.py` | 9 — the 7 tools, out-of-stock alternative, stock limit, confirmation gate |
| `agent/closer.py` | 9.2 — one closing question per turn; the only place a pending offer is created |
| `agent/call.py` | 10.2 — the turn loop shared by text mode, the simulator and voice |
| `agent/guards.py`, `i18n.py` | 10.3, 9.4 — sentence guard, yes/no word lists, language switch |
| `agent/say_templates.py` | Every code-spoken line (Hindi in Devanagari, English) |
| `agent/llm.py` | Gemini and Sarvam through their OpenAI-compatible endpoints; `ScriptedLLM` for tests |
| `sim/` | Retailer simulator + YAML scripts (19 provided, 6 surprise, edge cases, design-16 tests) |
| `voice/` | Pipecat pipeline: Sarvam STT → agent → Sarvam TTS, filler timer |

## Scenario scripts

Each script lists the retailer's lines and, for scripted mode, the tool calls the LLM is expected to make.
Scripted mode tests the code paths without a key; `bakeoff` sends only the retailer lines to a real LLM and checks the
output files (order present or absent, quantities, value, event types, DNC flag).

## Voice demo

`app.py voice` serves http://localhost:7860. Pick a retailer (DNC retailers are listed but can't be dialled), press
Start call and speak. The page shows the live transcript (code-spoken vs LLM lines), state, pending offer, cart and
the order record. Built on Pipecat 1.18.0 (installs on Python 3.14).

- `TTS_VOICE` in `.env` sets the bulbul:v4-flash voice (the agent speaks as a woman: "bol rahi hoon"). Default for
  Hindi/English: `simran_enhi_customer`, a Hindi-English voice, so a mid-call switch to English keeps the voice. Of the
  female voices tried it said brand names most clearly (STT heard "Parachute 500 ml" back). An unknown name is
  rejected with the list of valid ones.
- `TTS_VOICE_V3` does the same for bulbul:v3 (Malayalam, Odia), e.g. `priya`.

### Live on Render

`render.yaml` deploys the voice demo as one web service (Singapore region, Starter plan). In the Render dashboard pick
**New → Blueprint**, connect this repo, then fill in the secrets it asks for:

| Variable | What |
|---|---|
| `SARVAM_API_KEY` | Sarvam key for speech and the LLM |
| `TURN_URLS`, `TURN_USERNAME`, `TURN_CREDENTIAL` | Optional. Calls usually connect directly (STUN). Add a TURN relay, e.g. a free Metered.ca account, only if a call connects but stays silent on some networks. Comma-separated URLs, including a TCP/TLS one on port 443 |

The page is served over HTTPS, which browsers need for the microphone. Locally nothing changes: without the TURN
variables the browser connects directly. Anyone with the link can start a call, which uses Sarvam credits, so share
it only with the reviewers and suspend the service afterwards.

## Where the build differs from the design (v6)

1. **Pipecat runs audio and turn-taking only.** Instead of Pipecat's LLM service + function calling, an
   `AgentProcessor` sits where the LLM would be and runs the same `Call.user_turn` loop the tests run. Code-spoken
   replies are plain `TTSSpeakFrame`s, so `run_llm=False` and "all calls returned" (day-1 checks 2 and 8) are not needed.
2. **Pipecat 1.18 needs a local VAD analyser** with Sarvam realtime STT even under server endpointing (it times
   latency), so Silero is added. Sarvam still decides turn ends. `wait_for_transcript` exists (day-1 check 6 done).
3. **Closing lines are spoken by code** for callback, DNC, escalation, not-interested and wrong number (no second LLM call).
4. **The prompt carries the cart and the pending offer text**, so the LLM knows what a plain yes answers.
5. **`expected_order_value`** in the planner = value of the pitched top-3 basket at billing price.
6. **Tamil**: the LLM replies in Tamil; code-spoken lines use English until native-written Tamil templates exist.
7. **The LLM's tool text is never spoken.** When code speaks in a turn, any text the LLM wrote with its tool call is
   dropped (logged as `LLM text dropped`), and voice speaks a turn only once it is decided. Sarvam narrated almost every
   tool call ("ठीक है, 10 जोड़ दूँ") despite the prompt; streaming that text would double-speak and sometimes contradict code.
   Cost: the LLM stream's tail, ~30-100 ms.
8. **Plain yes / no is answered by code.** "Haan ji" to "is this <shop>?" verifies (owner); a plain yes/no right after
   code asked an offer answers that offer. No LLM call, so ~0 ms instead of 300-700 ms, and no misreads (Sarvam once
   took "Haan ji" as a wrong number). Strict word lists (`i18n.plain_answer`); anything else goes to the LLM.
   The confirmation gate still checks the retailer's words.
9. **Code checks what the LLM can't be trusted with**, reading the retailer's own words (Latin or Devanagari):
   - a quantity must be a number the retailer said (or code just spoke) - never one the LLM made up; a box count is
     never pieces; "khatam ho raha hai" with no number is shelf stock 0; "sab bache hain, nahi bike" is unsold
     stock, so nothing is reordered; "15 kar do" / "kul 15" is a new total;
   - another company's brand ("Dabur honey") is a product request, never mapped to a Marico SKU;
   - "nahi, bas" after an offer also goes to the read-back; "usme" means the line the retailer just ordered;
     a request for a person is an escalation; a discount question the LLM forgot to log is logged;
   - LLM text that claims the order is confirmed, or claims a change no tool made ("हटा दिया", "हटा देती हूँ"),
     is replaced by code.
10. **The confirm offer survives a `set_item` that changes nothing** (design 9.2: it stays while the read-back is current).
11. **No out-of-stock list in the prompt** (design 10.1 has none): with it, the LLM answered stockouts itself and
    offered wrong alternatives; now it must call `set_item`, and code offers the alternative (7.2).

## Day-1 checks run (2026-12-08, Sarvam key)

| Check | Result |
|---|---|
| 4. LLM latency, reasoning, tool call | sarvam-105b: first token p50 ~160 ms (150-300), 0 reasoning tokens, `verify_identity` called correctly |
| Bake-off, Sarvam (`app.py bakeoff sarvam`) | 49/51 on two runs (scripted-only tests skipped). Left: "phir kuch nahi" logged as no order instead of `not_interested`; "is baar order nahi" sometimes ends the call instead of offering a callback |
| TTS first audio (Pipecat, bulbul:v4-flash, streaming) | 100-140 ms per sentence |
| STT final (Pipecat realtime, saaras:v4 codemix, 500 ms silence) | 640 ms after speech ends. Output is mixed script: "हाँ जी, Parashut 500 mL Das भेज दो..." |
| Bake-off re-run (2026-12-10, after the live-call fixes) | 48/52; the misses vary between runs (LLM judgement: a second event not logged, the two above) |
| First live voice call (R003, 2026-12-09) | Turn-end to first audio 350-460 ms. Found and fixed: "सभी बचे हैं, नहीं बिके" was not read as shelf stock, so the LLM ran the rest of the call; "हटा देती हूँ" was spoken with no tool; a return request was misread. Replaying the same lines now goes code pitch → decline → complaint logged |
| Gemini | not run: no `GEMINI_API_KEY` |
| 1, 3, 5, 7 (codemix by ear, Hinglish voice quality, language switch, "haan" barge-in) | need a person on a real call |

