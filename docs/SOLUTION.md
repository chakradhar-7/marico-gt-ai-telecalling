# AI-powered General Trade telecalling: solution

**Submission for the Marico AI Sales Transformation challenge.** This document covers deliverables B to E. The working prototype (A) is the code in this repository: [README.md](../README.md) explains how to run it, with a five-minute demo.

---

## Summary

The agent, "Asha", calls a kirana retailer in the retailer's language, confirms it is speaking to the right store, and opens with what is actually running low. It knows this from the shop's own purchase history and the distributor's live stock. Asha takes the order in everyday speech ("500 ml ke 15", "do darjan", "10 litre"), makes one relevant cross-sell suggestion, reads the order back, and places it only after an explicit "haan". A structured order then goes to the distributor's order system. Complaints, callbacks, discount requests, do-not-call requests and anything Asha cannot answer become tasks for a person.

Three design choices shape the solution:

1. **The model talks; the code decides.** The language model (Sarvam-105B) runs the conversation: understanding mixed Hindi and English, colloquial quantities, interruptions, tone. Everything with commercial or operational consequences is enforced in code, whatever the model says: stock limits, unit conversions, prices, read-back before placing, identity before any data is shared, and holds on unusually large orders.
2. **Recommendations are deterministic and explainable.** Who to call, what to lead with, how much to suggest and what to cross-sell come from simple rules over the data. Each one carries a reason a sales manager can check, such as "sells ~17 a month, last bought 25 days ago, about 2 left".
3. **Call only when it is useful.** On the business date in the data (20 Nov 2026), the planner calls 41 of the 97 callable retailers: those near the end of their buying cycle or about to run out of something. Calls go in each retailer's preferred window, and the three do-not-call retailers are never dialled.

| | |
|---|---|
| Prototype | Runs entirely on Sarvam AI with one key: Sarvam-105B as the agent's language model (13 tools), Saaras speech-to-text and Bulbul voice. Plus the recommendation engine, call planner, mock distributor order system and back office |
| Languages | Opens in the retailer's preferred language (10 in the data) and follows the retailer when they switch |
| Tests | 62 automated tests and a browser end-to-end test pass. Live, with Sarvam-105B as the agent and simulated retailers: all 21 scenarios pass in one run of the final code, at ₹0.14 of model cost per call on average (§1.3). |
| Scale (5 lakh calls/day) | About 5,000 concurrent conversations at the evening peak; about ₹6–7 per connected call (₹15–18 per order) on Sarvam, against ₹21 (₹60 per order) for a human telecaller (§2.6, §4) |

---

## 1. The prototype (deliverable A)

### 1.1 Capability coverage

| Required capability | How the prototype does it | Where |
|---|---|---|
| Voice interaction | Two-way voice in the browser: speech recognition for the retailer, speech synthesis for Asha, optional hands-free turn-taking. Typing works as a fallback, and a WhatsApp-style text chat runs the same agent with no voice. | `web/app.js` |
| Retailer identification | The call opens with the retailer on record. Asha confirms she is speaking to that store before discussing its purchases; a wrong number gets no purchase data and no order can be taken. | `confirm_identity` tool, identity gate in `app/agent/session.py` |
| Language adaptation | Opens in the retailer's preferred language and mirrors whatever language they actually speak. The script of each reply sets the voice and recognition locale. | `app/agent/language.py`, prompt |
| Personalisation | After identity is confirmed, Asha gets a briefing: what this shop bought last time, what has probably run out, its preferred brands and any open complaint. | `Recommender.briefing` |
| Product discovery | Catalogue search that understands brand and variant names, pack sizes, Hindi script and colloquial terms ("chhoti bottle"), and asks when a request is ambiguous. | `app/catalog.py` |
| Recommendations | Replenishment by projected stock-out per SKU; one cross-sell per call, scored on four signals. | `app/recommender.py` |
| Inventory awareness | Every suggestion and every order line is checked against the distributor's live stock. Confirmed orders reserve stock, so later calls see what is left. Out-of-stock items get in-stock alternatives. | `app/inventory.py`, `ops_store.py` |
| Order capture | Products, packs and quantities from speech: dozens are converted, litres are mapped to packs, boxes are refused without a known box size, and quantity changes replace rather than add. | `set_order_item`, `app/order_engine.py` |
| Order validation | SKU exists, whole positive quantity, within stock, unusually large quantities re-confirmed, prices from the price list only. | `OrderDraft.set_item` |
| Order confirmation | A read-back of the whole current order is required before placing. Any change after the read-back forces a new one. | `OrderDraft.place` |
| Structured output | A JSON order record (retailer, distributor, lines, quantities, values, confirmation, audit trail) submitted to a mock distributor order system that validates it and returns a reference. | `app/oms.py`, §2.6 |
| Exception handling | Callbacks, complaints, human escalation, do-not-call, discount requests, wrong person, poor line, refusal by the model: each is a tool and a back-office task. | §3.5 |

### 1.2 Surprise scenarios

| Scenario | What the agent does | What enforces it |
|---|---|---|
| Hindi → English | Switches at once and keeps the cart and context. The voice switches to an English locale. | Prompt rule; the script of each reply sets the locale |
| Out-of-stock product | Says it is unavailable at their distributor today and offers the nearest in-stock pack or variant. | `OUT_OF_STOCK` error with alternatives from `set_order_item` / `check_stock` |
| Complaint about the previous order | Apologises, collects the details, raises a ticket, then asks if they still want to order. The complaint lowers the call's priority score next time and is raised again on the next call. | `log_complaint` (also escalates) |
| Quantity changed midway | Replaces the quantity and confirms the change. The order cannot be placed until it has been read back again. | Cart versioning, `READ_BACK_REQUIRED` |
| "10 boxes" instead of "10 pieces" | Asks how many pieces that is. The data has no box size, so nothing is guessed. | `UNIT_CONVERSION_UNKNOWN` |
| Refuses but agrees to a callback | Does not push. Schedules the callback at the time given and closes warmly. The planner puts callbacks first on their day. | `schedule_callback`, planner |

### 1.3 How it was tested

- **62 unit tests (all passing)**. They cover data loading; the replenishment, cross-sell and planning rules; product search; language detection; every order guardrail; the mock order system; and the agent loop.
  - **Agent-loop tests** drive real sessions with a scripted stand-in for the model. They check tool dispatch, the identity gate, refusals and API failures, the opening-language guard, and that each request to the model extends the previous one exactly, which is what makes prompt caching work.
  - **Sarvam adapter tests** run against a scripted HTTP transport. They cover the tool-call format in both directions, fallback between models, rate limits, a bad key or exhausted credits, and unreadable tool arguments.
  - **Speech endpoint tests** use a stand-in for Sarvam.
- **Browser end-to-end test (passing)**. Headless Chrome runs a full call in the console, from dial to order. It checks that the do-not-call retailer cannot be dialled, that the order card, progress steps and inline actions appear, that call transcripts open from the back office, that a text chat opens without a spoken greeting or voice and is logged as a chat, and that no JavaScript errors occur. It takes screenshots of every tab.
- **Live voice test (passing, all on Sarvam)**. A real server in Chrome, with a simulated microphone playing a recorded Hindi retailer line:
  - Recording stops by itself 1.2 s after the speaker pauses.
  - Sarvam transcribed the line in 1.4 s, almost word for word ("Anand Store" for "Anand Stores").
  - Asha's reply, on Sarvam-105B, followed 2.9 s later and Sarvam spoke it. After the opening and this turn the call had used 3 model requests, 86% of the input came from the cache, and the model cost was ₹0.07.
- **Live scenario evaluation (21/21 pass in one run)**. A second model plays the retailer from each scenario's script while the real agent handles the call, and each run is checked automatically. Examples: no order without a read-back, boxes never converted, a complaint ticket raised, and Asha saying she is an AI in her first line. Both Asha and the simulated retailer ran on Sarvam-105B.
  - **Final run ([report](../outputs/scenario_report.md)): 21/21** on the final code, in one run, after the last prompt changes (no time limit on calls, a rule for ambiguous pack names, the text-chat channel). The code before those changes also scored 21/21.
  - **Cost:** ₹3.02 of agent model cost for the 21 calls, ₹0.14 a call on average (₹0.03 to ₹0.22). The impact model's estimate is ₹0.15 (§4.2). About 10 model requests per call; 96% of input tokens were served from Sarvam's prompt cache.
  - **Latency:** the median scenario's typical turn took 1.7 s, and all 215 model requests succeeded at the first attempt (the slowest took 3.6 s). Turns that run several tools take longer: the slowest scenario's typical turn took 8.2 s. The agent and the simulator share one key and Sarvam's limit of 60 requests a minute; production needs dedicated capacity and streaming (§2.6).
  - **Two earlier runs scored 19/21.** The failures found three real gaps, now fixed in code:
    - A retailer who said "nothing else" while ordering never heard the cross-sell (CS14). The read-back now reminds the model once to make the suggestion first. The reminder does not count as the read-back, so the order guardrail is unchanged.
    - A demand signal mentioned before the identity check was not recorded (CS19). `end_call` now takes the call's market information and records it if nothing was recorded during the call.
    - A request for a call from the sales representative was stored as an ordinary callback (CS10). It now also raises an escalation to the representative, and the planner leaves that retailer off the AI's call list.
  - Earlier, on Gemini 3.5 Flash-Lite, the suite also reached 21/21, but only across three runs.

---

## 2. Product and technology architecture (deliverable B)

### 2.1 Prototype architecture

```
   Retailer (browser: mic + speaker)
        │  speech ⇄ text: Sarvam Saaras / Bulbul via the server
        │  (browser Web Speech API as fallback)
        ▼
 ┌──────────────────────────── FastAPI server ──────────────────────────────┐
 │                                                                          │
 │  Call session (one per call)                                             │
 │   ├─ Sarvam-105B (tool use) ─────────── system prompt: persona, rules,   │
 │   │    catalogue (cached) + per-call context                             │
 │   └─ 13 tools ───────────────┬──────────────┬───────────────┬───────────┤
 │                              ▼              ▼               ▼           │
 │                         Recommender     Catalogue      Order engine     │
 │                         (briefing)      search         (guardrails)     │
 │                              │              │               │           │
 │  Call planner ───────────────┴──── Data store (synthetic workbook) ─────┤
 │                                     Inventory = snapshot − reservations │
 │  Ops store (SQLite): calls, orders, reservations, tasks                 │
 └────────────────────────────────────────┬─────────────────────────────────┘
                                          │ structured order (JSON, REST)
                                          ▼
                        Mock distributor order system (validates, de-duplicates,
                        returns DMS reference)   →  back office / outputs/orders
```

### 2.2 Component choices

| Layer | Prototype | Production |
|---|---|---|
| **Voice interface** | Browser microphone and speaker; the call is simulated, as the brief requires | Outbound telephony through an Indian CPaaS or SIP trunk, with real-time media streaming to the voice pipeline and calling-line identity registered for commercial calls |
| **Speech-to-text** | **Sarvam Saaras v4** through the server: the browser records each turn and stops when the retailer pauses. The language is auto-detected, so a mid-call switch to English is heard as English. "Codemix" mode returns English words such as brand names and pack sizes in Latin script, and the catalogue's brand and product names are sent as key terms. The browser's own recogniser is the fallback; its confidence score is passed to the agent, which re-confirms low-confidence turns. | Streaming Indic ASR benchmarked on real kirana call audio (code-mixed Hindi-English, regional accents, shop noise). Vendors such as Sarvam, Google, Microsoft, Deepgram and AI4Bharat models are candidates. Add a custom vocabulary of brand and pack names. |
| **Text-to-speech** | **Sarvam Bulbul** with one female voice ("priya") across all 11 supported languages. The language is chosen from the script of each reply. The browser's own voices are the fallback. | Neural Indic TTS with a consistent, warm female voice per language, streamed sentence by sentence so Asha starts speaking within about a second |
| **Language model** | **Sarvam-105B** (`sarvam-105b`) through Sarvam's Chat Completions API, with tool calling and low reasoning effort. `sarvam-105b-conversations`, Sarvam's faster voice variant, takes over while the main model is overloaded. Sarvam caches the repeated prompt automatically. The model sits behind one interface, so the session, tools and guardrails do not depend on it; adapters for Claude and Gemini exist but are not used. | Sarvam-105B on an Enterprise agreement with dedicated capacity (the peak needs about 21,600 requests a minute, §2.6); streaming; the scenario suite gates every model or prompt change |
| **Conversation logic** | Prompt for tone, call flow and exceptions; code for every rule with consequences (§2.3) | Same, plus per-market prompt variants and A/B-tested call openings |
| **Recommendation engine** | Rules over purchase history and stock (§3), computed when identity is confirmed | Computed nightly for the next day's call list, with demand forecasts and scheme data as they become available |
| **Data integration** | Workbook loader with validation; SQLite for calls, orders, reservations and tasks; REST mock of the distributor order system | Adapters for each distributor's DMS; master data from Marico's systems; an event stream of orders and tasks to the SFA and CRM tools |

**Why our own tool loop rather than a hosted agent platform?** A phone call is a sequence of short, latency-sensitive turns, and each turn needs fast access to local business data and rules. Running the loop in our own service keeps the tools in-process, keeps every request under our control (caching, guardrails, audit), and makes the agent easy to test with a scripted model. It also made switching models a small adapter: the Sarvam client translates the same requests and replies to Sarvam's chat format. A hosted agent platform, built for long-running tasks in a managed sandbox, adds latency and moves the business rules further from the data, with no benefit here.

### 2.3 "The model talks, the code decides"

| Rule | Enforced by |
|---|---|
| Nothing about the shop's own purchases is discussed, and no order is taken, before the store's identity is confirmed | The briefing (history, suggestions, open issues) reaches the model only through `confirm_identity`; the cart tools refuse until it succeeds |
| Never sell more than the distributor has | `EXCEEDS_STOCK` / `OUT_OF_STOCK`, with stock re-checked at placement |
| Never guess a box or case size | `UNIT_CONVERSION_UNKNOWN`: the data has no case size (MOQ is 1 for every SKU) |
| Re-confirm unusual quantities ("pachaas" vs "pandrah") | `NEEDS_RECONFIRMATION` above max(12, 3 × the retailer's usual quantity) |
| No order without a read-back of the exact current cart | `READ_BACK_REQUIRED`: cart versions, the read-back must match the latest version |
| No discounts, schemes or special prices | Prices come only from the price list; requests are escalated to the sales representative |
| Unusually large orders go to a person | Orders above 3 × the retailer's typical value are held as `PENDING_REVIEW` instead of being submitted |
| Do-not-call is permanent | The planner suppresses those retailers, the call API refuses to dial them, and a request made during a call is recorded at once |

### 2.4 Call flow

1. **Open** in the retailer's preferred language. Asha introduces herself as Marico's AI sales assistant, confirms the store and asks whether it is a good time to talk. Calls have no time limit.
2. **Identity** is confirmed, and the briefing is loaded: due items, stock, the cross-sell candidate and any open issues.
3. **Open issues** are acknowledged first, for example a complaint raised earlier.
4. **Replenishment**: lead with up to three items, anchored on last time ("pichhli baar 500 ml ke 16 liye the"). The retailer sets the quantity; Asha suggests one, with a reason, only if asked or if they seem unsure.
5. **Capture** each item as soon as it is said.
6. **Cross-sell**: one suggestion, only if the call is going well.
7. **Read back** the whole order and its value.
8. **Place** the order only on an explicit yes.
9. **Close** with a thank-you that mentions the order value.

Exceptions such as busy, callback, complaint, human request, do-not-call, wrong person, poor line or abuse can interrupt the flow at any step.

### 2.5 Integration: the structured order record

Every confirmed order is written as JSON and submitted to the distributor order-system endpoint (`POST /api/oms/v1/orders`). The endpoint validates fields and arithmetic, rejects anything not confirmed by the retailer, and de-duplicates by order ID, so retries are safe. An abridged example from the brief's sample conversation:

```json
{
  "order_id": "ORD-20261120-R039-001",
  "channel": "AI_TELECALL",
  "business_date": "2026-11-20",
  "retailer": {"retailer_id": "R039", "name": "Anand Stores", "city": "Patna", "contact_id": "TEST-0039"},
  "distributor_id": "D004",
  "language": "Hindi",
  "lines": [
    {"sku_id": "P001", "product": "Parachute Coconut Oil 500 ml", "quantity_units": 15, "unit_price_inr": 176,
     "line_value_inr": 2640, "line_source": "retailer_request", "quantity_as_spoken": "500 ml ke 15"},
    {"sku_id": "P002", "product": "Parachute Coconut Oil 200 ml", "quantity_units": 10, "unit_price_inr": 84,
     "line_value_inr": 840, "line_source": "retailer_request", "quantity_as_spoken": "200 ml ke 10"},
    {"sku_id": "P006", "product": "Saffola Gold 1 litre", "quantity_units": 10, "unit_price_inr": 168,
     "line_value_inr": 1680, "line_source": "agent_cross_sell", "quantity_as_spoken": "10 litre"}
  ],
  "total_units": 35,
  "order_value_inr": 5160,
  "confirmation": {"status": "CONFIRMED_BY_RETAILER", "retailer_utterance": "Haan, confirm kar dijiye.",
                   "read_back_cart_version": 3},
  "status": "SUBMITTED_TO_DISTRIBUTOR",
  "change_log": ["… every add / change / read-back with time and cart version …"],
  "oms_sync": {"accepted": true, "dms_order_ref": "DMS-D004-814045AA", "duplicate": false}
}
```

`line_source` records whether each line was the retailer's own request, a replenishment suggestion, a cross-sell or a substitute for an unavailable item, so the impact of each lever can be measured directly from orders.

### 2.6 Scaling to 5 lakh outlets a day

The figures come from `analysis/impact_model.py`. They read "5 lakh outlets called in a day" as 5 lakh connected conversations.

**Load**

| | Per day | At peak |
|---|---|---|
| Connected conversations | 5,00,000 | ~5,000 concurrent (17:00–19:00) |
| Dials, at a 65% first-attempt connect rate and up to 3 attempts | ~7.4 lakh | ~6,000 telephony channels including ringing and retries |
| Call minutes | 15 lakh | |
| Model requests (≈13 per call) | ~64 lakh | ~360 per second |

The evening window drives capacity: 40% of retailers in the data prefer 17:00–19:00. Spread evenly across the four windows, the same volume needs about 3,100 concurrent conversations. Offering retailers in the busy window a slot earlier in the day is the cheapest capacity lever.

**What changes from the prototype**

| Area | Production design |
|---|---|
| Call workers | Stateless voice workers (telephony ⇄ ASR ⇄ agent ⇄ TTS) that scale horizontally; call state in a shared store so a worker can fail without dropping the call |
| Briefings | Call plans and briefings computed in a nightly batch, so the call path only reads them |
| Stock | A reservation service per distributor, with expiry of unconfirmed holds and a sync from DMS stock at least daily |
| Model access | A gateway with per-market rate limits, retries and fallbacks; a cached static prompt (about 4,700 tokens) so most of each request is a cache read. The evening peak needs about 360 model requests a second (21,600 a minute), more than ten times Sarvam's largest published plan (2,000 a minute on Business), so production needs an Enterprise agreement with dedicated capacity |
| Latency | Streaming end to end: partial transcripts, streamed model output, TTS starting on the first sentence. Target about 1 second from the end of the retailer's speech to the start of Asha's reply. The prototype waits for the model's full reply, then starts speaking its first sentence while the rest of the voice is generated. |
| Distributor integration | One adapter per DMS behind the same order schema, with an outbox and idempotent retries |
| Human desk | A queue for escalations, complaints and orders held for review, with service levels by urgency; human agents see the transcript and cart |
| Monitoring | Per-call metrics (connect, conversion, AOV, escalation, ASR confidence, latency), sampled transcript QA, and alerts on drift in conversion or escalation rates by market |

**Compliance and trust** (to be confirmed with Marico legal)

- Telemarketing rules: TRAI commercial-communication rules for calling-number series, DND/NCPR scrubbing where they apply, and calling-hour limits. The do-not-call list is shared across every channel.
- DPDP Act 2023: notice and a lawful basis for processing retailer data, purpose limitation, and retention limits for recordings and transcripts.
- Disclosure: Asha says she is an AI assistant in the first line and answers honestly if asked. In production, recording consent would also be captured at the start of the call.
- Data minimisation: nothing about the shop is said until identity is confirmed; contact numbers never reach the model.

**Rollout**

| Phase | Scope | Exit criteria |
|---|---|---|
| 0. Prototype (this) | Simulated calls, synthetic data | Scenario suite passes |
| 1. Pilot | 1 distributor, 1–2 languages, ~1,000 retailers, A/B against human telecallers, 6–8 weeks | Order accuracy ≥ 99.5% after read-back; conversion and AOV at least equal to control; retailer complaints about the call < 1% |
| 2. Regional | 5 languages, ~20 distributors, ~25,000 calls/day | Escalation rate stable below target; latency target met at load |
| 3. National ramp | All languages, ~1 lakh calls/day, DMS adapters for the main systems | Cost per order below the human baseline; human desk sized to the volume of escalations |
| 4. Full scale | 5 lakh calls/day | Capacity plan for the evening peak; continuous evaluation and QA in place |

---

## 3. Business logic (deliverable C)

All thresholds are configurable (`.env.example`). Values below are the defaults.

### 3.1 When to call

The planner looks at each retailer on the business date:

- **Suppressed** if they are flagged do-not-call in the data or asked not to be called. They are never dialled.
- **Callback** if they asked to be called on that date. These go to the top of the list at the time they asked for.
- **Due** if they are at 85% or more of their usual buying cycle (days since most recent order ÷ purchase frequency), or at 50% or more and the items projected to run out are already worth at least their typical order value.
- **Not due** otherwise, with the date they will become due.

Due retailers are ranked by **expected order value = P(order) × expected basket**:

- P(order) is a starting heuristic: 0.35, rising with cycle progress, plus 0.10 if three or more items have run out, minus 0.10 for an open complaint and minus 0.05 per regular item that is out of stock at the distributor. It is bounded to 0.05–0.9 and should be replaced by a model trained on pilot outcomes.
- The expected basket is the value of due items, capped at 1.5 × the typical order value.

Calls are slotted in the retailer's preferred window across the available lines. A retailer who does not answer is retried after 45 minutes, up to 3 times in the window, then the next day; after 2 days without an answer the retailer is handed to the salesman's beat plan.

*On the business date:* 41 retailers to call, 56 not due, 3 suppressed. Expected 28.5 orders worth ₹1,74,623. Example: R039 Anand Stores is at 100% of an 11-day cycle with 7 items projected out (₹7,988 to replenish). P(order) is 0.74, and it is slotted at 12:00 in its 12–14 window.

### 3.2 What to recommend

For each SKU the retailer buys, using its own history:

- Daily sales rate *v* = average monthly quantity ÷ 30
- Projected stock in the shop = max(0, last order quantity − *v* × days since that order)
- Days to stock-out = projected stock ÷ *v*
- **Due now** if it runs out within delivery lead time (2 days) + 3 days; **due soon** if it runs out before the next expected order; otherwise **not due**.

Asha leads with the top three due items, ranked by urgency and then value. She never pushes items that are not due, and skips items that are out of stock at the distributor, flagging them with an alternative instead.

### 3.3 How much to recommend

**Suggested quantity = sales rate × (buying cycle + lead time) − projected stock**, rounded up. It is then:

- bounded to between 1 and twice the larger of the last two orders, so a slowing SKU is not over-pushed and a growing one is not under-served;
- capped at the distributor's available stock;
- for Low-stock SKUs where the distributor's retailers together need more than it holds, capped at a pro-rata share (stock × this retailer's need ÷ total need), so the first caller does not take everything.

*Example:* R039, Parachute 500 ml. Last order 16, sells about 17 a month, 25 days ago, so about 2 are left, roughly 3 days of sales. Cover for 11 + 2 days is 7.4, minus 1.8 in hand, rounds up to **6**. Asha does not quote it unless asked: she anchors on the last order and lets the retailer decide. The suggestion is the fallback, and the basis for spotting implausible quantities.

### 3.4 When to cross-sell

Candidates are SKUs the retailer has never bought and that are in stock at its distributor (at least 2 units). Each is scored on four signals:

| Signal | Weight |
|---|---|
| The workbook's cross-sell hint, after checking it against history (21 hints cannot apply as written; see DQ07) | 0.35 |
| Co-listing: how often shops with a similar range stock it (cosine similarity) | 0.25 |
| Peer adoption: share of retailers of the same outlet type who buy it | 0.20 |
| A preferred brand of the retailer | 0.20 |

The top candidate becomes the **one** suggestion of the call, labelled as a first listing, a trade-up or a range extension. It comes with a trial quantity of 2 to 6 units and a one-line reason (the retailer's margin, or that similar shops stock it).

Asha makes it only **after the main order is captured** and only when the call is going well. She skips it if the retailer is busy, irritated, complaining or not ordering today, and does not push or offer a second option after a "no".

*Example:* R039 has the hint "Saffola Gold replenishment" but has never bought Saffola Gold, and Saffola is one of its preferred brands. It becomes a first listing of Saffola Gold 1 L (score 0.895), as in the brief's sample call.

### 3.5 When to escalate to a person

| Trigger | Action |
|---|---|
| Retailer asks for a person or their sales representative | Escalate (no obstruction); agree a callback time if wanted |
| Discount, scheme, credit or special-price request | Explain politely that Asha cannot offer it; escalate to the representative (commercial terms) |
| Complaint about an earlier order (wrong item, wrong quantity, damaged, expired, missing, billing) | Ticket with details, which also escalates; acknowledged again on the next call while open |
| Two failed attempts to understand each other, or a very poor line | Offer a human callback |
| Angry or abusive | Apologise once, escalate as urgent, end the call |
| Question Asha cannot answer reliably (ingredients, health claims, delivery dates, policy) | Say the representative will confirm; escalate. Asha never makes things up. |
| Order above 3 × typical value | Accepted, but held for review before it goes to the distributor |
| The model declines to respond, or cannot be reached mid-call after retries | Polite hand-off line, escalation recorded, call closed (an order already placed in that call stands) |

Market information the retailer volunteers, such as competitor promotions, prices, or products customers ask for, is recorded as an insight for the sales team.

---

## 4. Business impact (deliverable D)

### 4.1 What changes, and how to measure it

| Outcome | Mechanism | Modelled effect* | Pilot metric |
|---|---|---|---|
| **Retailer engagement** | Calls only when due, in the retailer's window and language, short (≈3 min), relevant to their own shop; complaints captured and followed up; do-not-call respected everywhere | On the business date, calling every callable retailer would reach 56 of 97 before they need to reorder; the planner waits until they are due | Answer rate, call duration, opt-outs, CSAT on a one-question survey |
| **Calling productivity** | No ceiling on concurrent calls; each call starts from a briefing; retries timed to the window | 5 lakh conversations a day ≈ the work of ~8,300 telecallers; 96% of retailers reached within 3 attempts (at an assumed 65% connect rate) | Connected calls per day, reach rate, cost per connected call |
| **Order conversion** | Called at the reorder point, opened with what has actually run out, with a quantity suggestion if they are unsure | 35% → 40% (+5 pp) | Orders ÷ connected calls, A/B against human telecallers |
| **Average order value** | Every due SKU prompted (not just the one the retailer remembers), plus one cross-sell per call | ₹5,946 → ₹6,374 (+7%) | AOV by `line_source`: shows how much came from prompts and cross-sell |
| **Assortment penetration** | One targeted new-listing suggestion per call, with a small trial quantity | 50% → 55% of the 20 SKUs per retailer in six months | New SKUs listed per retailer per month; repeat rate of trial SKUs |
| **Cost per order** | Lower cost per connected call, higher conversion | ₹60 (human) → ₹15–18 (AI on Sarvam) | Fully loaded cost ÷ orders |

\* *Modelled effects are planning assumptions, not results. They are listed in `ASSUMPTIONS` at the top of `analysis/impact_model.py`, and each is meant to be replaced by a pilot measurement. Baselines (typical order value, assortment, cycle, windows) come from the synthetic data.*

### 4.2 Unit economics per connected call

| Option | Model | Voice + infra | Human follow-up | **Per connected call** | **Per order** | Per day at 5 lakh |
|---|---|---|---|---|---|---|
| Human telecaller | – | – | – | **₹21** | **₹60** | ₹1.04 crore |
| **AI agent, Sarvam-105B (prototype)** | ₹0.15 | ₹5.20 | ₹1.67 | **₹7.02** | **₹18** | ₹35 lakh |
| AI agent, Claude Opus 5.5 | ₹9.10 | ₹5.20 | ₹1.67 | **₹15.97** | **₹40** | ₹80 lakh |
| AI agent, Claude Sonnet 5.5 | ₹4.55 | ₹5.20 | ₹1.67 | **₹11.42** | **₹29** | ₹57 lakh |
| AI agent, Claude Haiku 5.5 | ₹0.28 | ₹5.20 | ₹1.67 | **₹7.15** | **₹18** | ₹36 lakh |

At list prices the AI call costs ₹7.02. Volume pricing on telephony and speech (Sarvam publishes lower volume tiers) brings voice and infrastructure to about ₹4.20, so the planning range is **₹6–7 per connected call (₹15–18 per order, ₹30–35 lakh a day at 5 lakh calls)**.

How the figures are built:

- **Human baseline:** ₹30,000 a month, 26 days, 60 connected calls a day, plus telephony.
- **AI voice and infrastructure:** telephony (₹0.50/min) and compute (₹0.20/min) for the whole call, plus the cost of unanswered attempts. Speech uses Sarvam's pay-as-you-go list prices: ₹0.49 per minute of retailer audio for Saaras, and ₹2.00 per 1,000 characters for Bulbul v4 Flash. Bulbul speaks about 750 characters per minute (measured), so the TTS line is about ₹2.25 per call. Volume tiers are cheaper.
- **Human follow-up:** 8% of calls create work for a person.
- **Model cost:** list prices (Sarvam: ₹10 per million input tokens, ₹0.25 cached, ₹25 output, introductory pricing until the end of 2026); about 117,000 cached-read, 5,000 cache-write and 2,700 output tokens per call, estimated from the prototype's prompt size and a 13-request call. The measured Sarvam cost in the scenario run was ₹0.14 a call (§1.3).

The prototype runs on Sarvam-105B, so the language model is a small line: telephony, compute and speech dominate the AI cost. The Claude rows are for comparison; the code has an adapter for Claude and the same scenario suite can be run on it. Production should pick the model by running the suite on each candidate and comparing order accuracy and conversation quality, not only price. Splitting the work is another option: a fast model for routine turns, a stronger one for complaints and negotiation. Sarvam's introductory prices end with 2026, so the model line should be re-priced when the contract is signed.

Not included: platform build, the human desk's fixed costs, and distributor integration work. These are one-time or fixed costs, small per call at this volume, but they belong in the business case.

### 4.3 What it is worth

At 5 lakh connected calls a day and the modelled conversion and AOV, about **₹127 crore of orders a day** would flow through the channel. Every 1% of AOV is worth about ₹1.3 crore a day in order value. That is why the pilot should measure the replenishment and cross-sell levers separately, using `line_source`.

---

## 5. Roadmap: prototype to production (deliverable E)

| Workstream | Needed for production |
|---|---|
| **Data and integration** | Real master data (outlets, SKUs with case sizes, price lists by distributor and channel); daily DMS stock; order submission and status back from each DMS; schemes and credit limits, so the agent can quote what the representative would |
| **Voice** | CPaaS and telephony contracts with registered calling identities; ASR and TTS benchmark on 50–100 hours of real kirana calls per language (word error rate on brand and quantity words matters most); streaming pipeline; barge-in (retailer interrupts Asha) |
| **Conversation quality** | An evaluation set built from real pilot calls (anonymised), extending the 21 scenarios; automatic regression on every prompt or model change; weekly transcript QA by sales managers; per-language reviews by native speakers |
| **Business logic** | Replace the P(order) heuristic with a model trained on call outcomes; demand forecasts that use seasonality and festivals; cross-sell weights learned from acceptance and repeat rates; scheme-aware suggestions |
| **Operations** | Human desk for escalations, complaints and held orders, with service levels; integration with the salesman's beat (shared visit and call history); retailer-facing order confirmation by SMS or WhatsApp |
| **Governance** | Legal review (telemarketing rules, DPDP, recording consent); a do-not-call list shared across all channels; data retention policy; access controls and audit logs; red-team testing of the agent (attempts to get discounts, data about other shops, prompt injection through speech) |
| **Measurement** | A/B design with human-telecaller control groups by market; a dashboard of the six impact metrics by language, distributor and segment |

**Main risks and mitigations**

| Risk | Mitigation |
|---|---|
| ASR errors on numbers and brand names produce wrong orders | Re-confirmation on low confidence and unusual quantities; mandatory read-back; order-level review hold; per-language ASR benchmark before launch |
| Retailers dislike talking to an AI | Honest disclosure, short calls, called only when useful, easy hand-off to a person, opt-out respected immediately; measure opt-out and CSAT from day one |
| Stock snapshot is stale and accepted orders cannot be fulfilled | Reservation at confirmation, daily DMS sync, distributor acknowledgement status back to the retailer |
| Model behaviour changes with a new version or prompt change | Pinned model version; scenario regression suite gates every change |
| Cost per call above plan | Model tiering, prompt caching (already designed in), shorter calls, window smoothing to cut peak capacity |
| Model provider capacity at the evening peak | Enterprise agreement with dedicated capacity; a second provider behind the same interface (adapters exist); calls handed to people when the model is unavailable |

---

## Appendix A: Data-quality findings

The workbook was checked on load. The full list is available from `GET /api/data-quality`.

| ID | Finding | How the prototype handles it |
|---|---|---|
| DQ01 (critical) | R001 Sharma Traders, the brief's sample retailer, is flagged Do-Not-Call, as are R025 and R082 | Never dialled; the demo uses R039 Anand Stores, which has a similar profile |
| DQ02 | README says 100 inventory rows and 20 scenarios; the workbook has 200 and 19 | Counts rows, uses all of them |
| DQ03 | Every history row satisfies order date + days since = 2026-11-20 | Business "today" is 2026-11-20 (configurable) |
| DQ04 | Stock status thresholds: 0 = out, 1–15 = low, ≥16 = available | Status is recomputed from live stock with the same thresholds |
| DQ05 | Purchase history is one row per retailer-SKU, not a transaction log | Per-SKU projections; cross-sell affinity from co-listing across retailers |
| DQ06 | Typical order value is a median 2.5 × smaller than re-ordering every SKU | Retailers order a subset; at most 3 prompts per call; review hold above 3 × typical |
| DQ07 | 21 cross-sell labels cannot apply as written (e.g. "200 ml → 500 ml trade-up" for shops that do not buy the 200 ml) | Labels are hints, re-checked against history and stock |
| DQ08 | 32 retailers name a preferred brand they have never bought | Used as a cross-sell signal |
| DQ09 | Segment mixes value tiers with "Rural / Semi-urban" | Treated as two attributes when finding peers |
| DQ10 | Demand exceeds stock for 125 of 200 distributor-SKU pairs; 16 pairs out of stock affect 50 retailers | Reservations, pro-rata caps on Low-stock items, alternatives |
| DQ11 | No case or box size for any SKU | "Boxes" are never converted; Asha asks for pieces |
| DQ12 | Saffola Gold comes in 1 L and 5 L packs | "10 litre" = 10 × 1 L per the README; Asha checks when the shop usually buys 5 L |
| DQ13 | Language is set per retailer, not per state | Opening language from the retailer record, then mirrors the retailer |

## Appendix B: Scenario coverage

| ID | Scenario | Demo retailer | Surprise | Result, final run (Sarvam-105B) |
|---|---|---|---|---|
| BRIEF | Brief's sample call (Parachute + Saffola Gold) | R039 Anand Stores, Patna (Hindi) | | Pass |
| CS01 | Interested retailer | R064 Mahalaxmi Agency, Indore | | Pass |
| CS02 | Busy retailer | R003 | | Pass |
| CS03 | Out-of-stock SKU | R047 Royal General Store, Mumbai (Saffola Gold out at D005) | ✓ | Pass |
| CS04 | Quantity changed midway | R064 | ✓ | Pass |
| CS05 | Hindi → English switch | R084 | ✓ | Pass |
| CS06 | Complaint about previous order | R022 | ✓ | Pass |
| CS07 | Boxes instead of pieces | R002 | ✓ | Pass |
| CS08 | Discount request | R013 (Telugu) | | Pass |
| CS09 | Not interested | R051 (Tamil) | | Pass |
| CS10 | Asks for a human | R027 | | Pass |
| CS11 | Ambiguous quantity | R064 | | Pass |
| CS12 | SKU ambiguity ("chhoti bottle") | R039 | | Pass |
| CS13 | Stock constraint | R084 | | Pass |
| CS14 | Cross-sell opportunity | R089 (Marathi) | | Pass |
| CS15 | Wrong retailer | R022 | | Pass |
| CS16 | Do-not-call request | R046 (Gujarati) | | Pass |
| CS17 | Order summary correction | R039 | | Pass |
| CS18 | Unclear speech (low ASR confidence) | R064 | | Pass |
| CS19 | No order but demand signal | R005 (Gujarati) | | Pass |
| SX1 | Refuses order, agrees to callback | R094 (Telugu) | ✓ | Pass |

All 21 passed in one run of the final code (§1.3). Retailers were chosen so that each scenario's data is true for them. For example, CS03 needs a retailer whose distributor really is out of the requested product, and CS13 one whose requested quantity really exceeds stock.

## Appendix C: Key assumptions

- The business date is 2026-11-20, the date implied by the data.
- "10 litre Saffola Gold" means ten 1-litre packs, per the workbook README.
- Delivery lead time is 2 days.
- Prices are the distributor billing prices; MRP is shown for reference only.
- "5 lakh outlets called in a day" means 5 lakh connected conversations.
- All commercial uplift and cost inputs are planning assumptions, listed in `analysis/impact_model.py`, to be replaced by pilot data.
