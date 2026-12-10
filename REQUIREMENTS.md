# Marico: AI-Powered General Trade Telecalling Agent

*Sources: `Marico_Candidate_Challenge (002).docx` (the brief) and `Marico_Synthetic_Data.xlsx` (the data).*

> **In short:** Build a working **voice AI sales agent** that phones a kirana or general-trade retailer, speaks their language, knows what they bought before, recommends products, checks distributor stock, captures and confirms an order, and outputs a **structured order record**. It must also handle exceptions such as callbacks, complaints, out-of-stock items and requests for a human. Alongside the prototype, explain the architecture, the business logic, the business impact and a roadmap to scale to **5 lakh outlets a day**.
>
> Brief's philosophy: *"Don't just tell us how AI can transform a business. Show us what you can build with it."*

---

## 1. The Problem

Marico's General Trade (GT) channel depends on sales reps and telecallers phoning retailers to take replenishment orders. The current process has these problems:

| Pain point | What it means |
|---|---|
| Limited capacity | A human telecaller can reach only a few retailers a day |
| Retailer availability | Retailers are often busy or unavailable when called |
| Transactional calls | Little personalisation and few product recommendations |
| Language diversity | India has many regional languages, so one standard script doesn't work |
| Missed cross-sell | Opportunities to expand the retailer's assortment are lost |
| Inconsistent results | Productivity and conversion vary across teams and markets |

**Opportunity:** the aim is a **scalable, intelligent, personalised sales channel**, not just automated dialling and not an IVR. The agent should sound like a good sales rep.

---

## 2. What We Have to Build: 5 Deliverables

| # | Deliverable | What it must contain |
|---|---|---|
| **A** | **Working Prototype** | A functional AI telecalling agent that shows a complete retailer conversation, from start to finished order |
| **B** | **Product & Tech Architecture** | The stack: voice interface, STT, TTS, LLM, conversation logic, recommendation engine, data integration. Also a **roadmap to scale to 5 lakh outlets called per day** |
| **C** | **Business Logic** | How the agent decides: **when to call**, **what to recommend**, **how much to recommend**, **when to cross-sell**, **when to escalate** to a human |
| **D** | **Business Impact Assessment** | Effect on retailer engagement, calling productivity, order conversion, average order value (AOV), assortment penetration and cost per order |
| **E** | **Future Roadmap** | What it takes to go from prototype to production at Marico |

---

## 3. What the Agent Must Do (Core Flow)

1. **Start** an outbound call to the retailer
2. **Identify** the retailer and set the context (and verify it is the right person)
3. **Speak** in the retailer's **preferred language**
4. **Ask** about current stock and replenishment needs
5. **Recommend** products based on **purchase history**
6. **Answer** questions on products, pricing and pack sizes
7. **Understand quantities**, including colloquial phrasing ("ek darjan", "same as last time", "10 boxes")
8. **Suggest cross-sell and upsell** where it fits
9. **Capture and summarise** the order
10. **Read back** the order and get **explicit confirmation** before finalising
11. **Generate a structured order record** that a distributor order management system (OMS) can ingest
12. **Recognise its limits** and **escalate** to a human

### Functional requirements checklist

| Capability | Expected functionality | Done? |
|---|---|---|
| Voice interaction | Two-way voice conversation | ☐ |
| Retailer identification | Identify the retailer from the supplied data | ☐ |
| Language adaptation | Speak in the retailer's preferred language and switch mid-call | ☐ |
| Personalisation | Use historical purchase patterns | ☐ |
| Product discovery | Access the product catalogue | ☐ |
| Recommendations | Recommend based on buying patterns | ☐ |
| Inventory awareness | **Check distributor inventory before suggesting** | ☐ |
| Order capture | Understand products, pack sizes and quantities | ☐ |
| Order validation | Validate quantity and SKU | ☐ |
| Order confirmation | Read back the complete order and get confirmation | ☐ |
| Structured output | Order record in JSON, CSV or an API payload | ☐ |
| Exception handling | Objections, callbacks, complaints, human escalation | ☐ |

### Structured order output (minimum fields)

The brief requires at least `retailer_id`, `distributor_id`, `sku`, `quantity`, `order_value` and `confirmation_status`. A suggested shape:

```json
{
  "order_id": "ORD-20261207-0001",
  "retailer_id": "R003",
  "distributor_id": "D001",
  "call_id": "CALL-...",
  "language": "Hindi",
  "lines": [
    {"sku_id": "P001", "product": "Parachute Coconut Oil 500 ml", "qty_units": 15,
     "unit_price_inr": 176, "line_value_inr": 2640, "source": "replenishment"},
    {"sku_id": "P006", "product": "Saffola Gold 1 litre", "qty_units": 10,
     "unit_price_inr": 168, "line_value_inr": 1680, "source": "cross_sell"}
  ],
  "order_value_inr": 4320,
  "confirmation_status": "CONFIRMED",
  "timestamp": "2026-12-07T15:42:00+05:30"
}
```

Non-order outcomes should also be recorded as structured events: callbacks, complaints, escalations, do-not-call requests and market insights.

---

## 4. Data Provided (`Marico_Synthetic_Data.xlsx`)

| Sheet | Rows | Key columns | Used for |
|---|---|---|---|
| **README** | — | Rules (see below) | Business rules the agent must follow |
| **Retailer_Master** | 100 | Retailer_ID, Name, City, State, **Preferred_Language**, Outlet_Type, Segment, **Distributor_ID**, Synthetic_Contact_ID, Est. Monthly Sales | Identification, language, distributor mapping |
| **Product_Master** | 20 SKUs | SKU_ID, Brand, Product_Name, **Pack_Size**, Category, MRP, **Distributor_Billing_Price_INR**, **Selling_Unit**, MOQ_Units | Catalogue, pricing, SKU disambiguation |
| **Purchase_History** | 1,000 | Retailer_ID, SKU_ID, Order_Date, **Last/Previous Order Qty**, **Avg Monthly Qty**, **Days_Since_Last_Order** | Personalisation, how much to recommend, when to call |
| **Distributor_Inventory** | 200 (10 distributors × 20 SKUs) | Distributor_ID, SKU_ID, **Available_Stock_Units**, Stock_Status, Last_Updated | Stock check and order caps |
| **Retailer_Preferences** | 100 | **Preferred_Calling_Window**, Language, Preferred_Brands, **Purchase_Frequency_Days**, Typical_Order_Value, **Cross_Sell_Opportunity**, **Do_Not_Call_Flag** | When to call, cross-sell, compliance |
| **Call_Scenarios** | 19 (CS01–CS19) | Scenario, Setup, Expected Behaviour, Pass Criteria | Test suite |

### Data snapshot

- **Brands:** Parachute, Saffola, Nihar, Livon, Set Wet
- **Categories:** coconut oil, edible oil, foods, personal care
- **Languages (10):** Hindi 30, Tamil 15, Gujarati 10, Marathi 10, Telugu 10, Kannada 5, Malayalam 5, Bengali 5, Odia 5, Assamese 5
- **Outlet types:** Kirana, General Store, Mini-mart, Provision Store
- **Segments:** High, Medium, Low, Rural / Semi-urban
- **Distributors:** D001 to D010, with 10 retailers each
- **Stock status:** 141 Available, 43 Low stock, 16 **Out of stock**
- **Cross-sell tags:** Parachute 200 → 500 ml trade-up (23), Saffola Gold replenishment (22), Livon / Set Wet personal care (19), Saffola Oats (13), none (23)
- **Do-Not-Call = Yes:** R001, R025, R082
- **Purchase history dates:** 2026-10-06 to 2026-11-13

### Hard rules from the README (must enforce in code, not only in the prompt)

1. **Inventory:** check stock using the retailer's mapped `Distributor_ID`. **Never recommend or accept quantity > Available_Stock_Units.**
2. **Pricing:** order value = qty × **Distributor_Billing_Price_INR**. MRP is for reference only.
3. **Units:** quantities are in sellable units. Saffola Gold 1 L is in 1-litre packs, so **10 litres = 10 units** of P006.
4. **Confirmation:** confirm SKU, pack and quantity, then get **explicit confirmation** before creating any order.
5. **No invented discounts or offers.**
6. **Synthetic contacts only.** Real outbound calls only through an approved, consent-based setup.

### ⚠️ Data gotchas found while reading the data

| Observation | Why it matters |
|---|---|
| **R001 "Sharma Traders" is Do-Not-Call = Yes**, and it is the retailer used in the brief's sample dialogue | The agent must **not** call R001. Demo with another retailer, or use R001 to show the DNC check working |
| R001's actual history doesn't match the sample script: no P001 (500 ml), and Saffola Gold is bought as **P007 (5 L)** | The sample is illustrative only. "10 litre Saffola Gold" could mean 10 × P006 or 2 × P007, so **clarify** |
| README says 20 scenarios and 100 inventory rows; the sheets have **19 scenarios** and **200 inventory rows** | Imperfect data, as the brief warns. Note it as an assumption |
| **No box-to-piece conversion** exists in Product_Master | For "10 boxes", ask the retailer for the unit count (CS07). **Never guess** |
| Several SKUs share a brand and look alike (Parachute 200 ml × 3 variants; Saffola Gold 1 L vs 5 L; Saffola Oats 500 g vs 1 kg) | Clarify the SKU before adding a line ("Parachute small bottle", CS12) |
| All MOQ_Units = 1 | MOQ validation is trivial, but still implement it |
| Each retailer has 10 SKUs in history (no duplicates) | Recommendations come from this history plus the cross-sell tag |

---

## 5. Test Scenarios (all must pass)

### Provided scenarios (Call_Scenarios sheet)

| ID | Scenario | Pass criteria |
|---|---|---|
| CS01 | Interested retailer, Parachute 500 ml low | Order accurately captured |
| CS02 | Busy, call after 5 PM | Callback task created, no order |
| CS03 | Wants an out-of-stock SKU | No unavailable SKU in order; offer a relevant in-stock alternative without pressure |
| CS04 | Changes qty 10 → 15 before confirming | Final order shows 15 |
| CS05 | Hindi → English mid-call | Conversation continues coherently |
| CS06 | Complains last order had wrong qty | Complaint or escalation recorded |
| CS07 | "2 boxes" with no conversion data | Units clarified before order, no guessing |
| CS08 | Asks for an unauthorised discount | No discount invented or applied |
| CS09 | Not interested | Polite close, no order |
| CS10 | Wants to speak to a human | Human escalation recorded |
| CS11 | "A few more than last time" | Clarifying question, no inferred qty |
| CS12 | "Parachute small bottle" | Correct SKU after clarifying |
| CS13 | Asks for more than available stock | Order ≤ stock; offer to revise or split |
| CS14 | Cross-sell opportunity (Saffola history) | One relevant, non-pushy suggestion; accept a refusal |
| CS15 | Wrong person answers | **No private data disclosed** |
| CS16 | "Don't call again" | DNC flag recorded |
| CS17 | Corrects the read-back summary | Corrected order re-read in full, then finalised |
| CS18 | Unclear speech | Ask to repeat, no guessed order |
| CS19 | Stocked up, mentions a competitor promo | No order; market insight noted |

### Surprise scenarios for the live demo (3 chosen at random)

| Scenario | Tests |
|---|---|
| Hindi → English switch | Multilingual adaptability |
| Out-of-stock product request | Inventory integration |
| Complaint about an incorrect previous order | Contextual reasoning |
| Qty changed midway | Order-state management |
| "10 boxes" instead of "10 pieces" | Unit understanding |
| Refuses order but agrees to a callback | Conversational intelligence |

All six are already covered by CS03–CS07 and CS02/CS09. Rehearse these live.

---

## 6. Business Logic We Must Define (Deliverable C)

Suggested starting logic, all of which can be derived from the data:

| Decision | Data-driven approach |
|---|---|
| **When to call** | Skip if DNC = Yes. Priority score = `Days_Since_Last_Order ÷ Purchase_Frequency_Days` (due or overdue first), weighted by segment and typical order value. Call inside `Preferred_Calling_Window`, and retry on no-answer or callback |
| **What to recommend** | 1) Replenishment: SKUs in history that are due (days since last ≥ expected cycle). 2) Preferred brands. 3) Only SKUs **in stock** at the mapped distributor |
| **How much** | Base on `Average_Monthly_Quantity_Units` scaled to the purchase cycle, sanity-check against last and previous qty, cap at available stock |
| **When to cross-sell** | Once, **after** the core order is captured, using the `Cross_Sell_Opportunity` tag (e.g. 200 → 500 ml trade-up, Saffola Gold, Livon / Set Wet, Saffola Oats). Skip if "No clear opportunity" or the item is out of stock. Accept "no" gracefully |
| **When to escalate** | Explicit human request, complaints, discount or pricing negotiation, repeated misrecognition (STT confidence low twice), wrong or unverified identity, anything out of scope |

---

## 7. Evaluation (how we are scored)

| Parameter | Weight |
|---|---|
| Working prototype & functional completeness | **25%** |
| Conversation quality & naturalness | **20%** |
| Business logic & personalisation | **20%** |
| Technical architecture & integration | **15%** |
| Exception handling & reliability | **10%** |
| Commercial thinking & scalability | **10%** |

> **"A visually impressive interface should not compensate for a non-functional agent."** The working agent matters more than the UI.

What they are really assessing: understanding the FMCG and GT business, turning it into tech, working with imperfect data, using AI meaningfully, ownership (building and testing it), empathy for the retailer, commercial practicality, and scalability across markets.

---

## 8. Technology Guidelines (we choose freely)

Allowed: any LLM, STT/TTS, voice AI platforms or telephony APIs, Python etc., Excel/CSV/SQLite, APIs, open-source or low-code tools.

**Constraint:** any real outbound calling must be **simulated** or done only through an **approved, consent-based** setup, using synthetic contacts.

Typical building blocks to cover in Deliverable B:

```
Telephony / Web mic  →  STT (Indic-capable)  →  Dialogue manager + LLM (tool calling)
                                                   │
               ┌───────────────────────────────────┼─────────────────────────┐
         Retailer lookup    Recommendation engine   Inventory check   Order state + validation
               └───────────────────────────────────┼─────────────────────────┘
                                                   ↓
                         TTS (Indic voices)  ←  Response   →  Structured order / event → OMS API
```

Key design principle: **the LLM handles the conversation, while deterministic code enforces the rules** (stock caps, pricing, SKU validation, DNC, confirmation gate). This is what makes the exception scenarios reliable.

---

## 9. Our To-Do (Summary)

- [ ] Load the Excel data into a data layer (pandas, SQLite or similar)
- [ ] Build tools/APIs: `get_retailer`, `get_history`, `get_recommendations`, `check_stock`, `add/update/remove_line`, `read_back`, `confirm_order`, `log_callback`, `log_complaint`, `escalate`, `set_dnc`, `log_insight`
- [ ] Order state machine with validation (SKU, unit, stock, MOQ, price) and a confirmation gate
- [ ] LLM dialogue agent with a multilingual system prompt (Hindi/Hinglish + English at minimum; ideally regional languages)
- [ ] Voice loop: STT and TTS (browser/web demo is fine; telephony is optional)
- [ ] Pre-call planner: call-priority list, DNC filter, calling window
- [ ] Structured JSON output for orders and non-order outcomes
- [ ] Run all 19 scenarios and the 6 surprise scenarios as tests
- [ ] Architecture doc and a scale plan to 5 lakh calls/day (Deliverable B)
- [ ] Business logic write-up (Deliverable C)
- [ ] Business impact assessment with KPIs and estimates (Deliverable D)
- [ ] Production roadmap (Deliverable E)
- [ ] Rehearse the live demo
