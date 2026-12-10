# AI-powered General Trade telecalling: working prototype

An AI sales agent ("Asha") that calls a General Trade retailer, confirms who it is talking to, works out what is running low, recommends products from the retailer's own purchase history, checks distributor stock, captures the order in the retailer's language, reads it back, gets explicit confirmation and sends a structured order to a (mock) distributor order-management system. It handles objections, complaints, callbacks, do-not-call requests and hand-offs to a human.

The full solution write-up (architecture, business logic, impact, roadmap) is in [docs/SOLUTION.md](docs/SOLUTION.md). The slides are in [presentations/](presentations/): the [solution presentation](presentations/Solution_Presentation.pdf) (architecture, technology stack, integrations) and the [scalability approach](presentations/Scalability_Approach.pdf).

All data is the synthetic workbook supplied with the challenge. No real phone calls are made: the "call" runs in the browser, using its microphone and speaker or a typed chat.

## Quick start

Requirements: Python 3.10 or newer, and Chrome or Edge for the best voice support. Run every command from the project root.

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env      # then put your Sarvam key in .env (see below)
uvicorn app.server:app --port 8000
# open http://127.0.0.1:8000
```

### One key: Sarvam AI

Everything runs on Sarvam AI with a single key, `SARVAM_API_KEY` in `.env`, from dashboard.sarvam.ai. Sign-up comes with ₹100 of free credit, and nothing is billed automatically when it runs out: calls then stop with a clear message. Never paste the key into a chat or commit `.env` (it is in `.gitignore`).

| Part | Sarvam model | Cost (list price) |
|---|---|---|
| Agent's language model | **Sarvam-105B** (`sarvam-105b`, tool calling, low reasoning effort), with `sarvam-105b-conversations` as the fallback | ₹10 per million input tokens, ₹0.25 cached, ₹25 output (introductory price until the end of 2026). About ₹0.14 per call measured in the scenario run, because most of the prompt is cached. |
| Speech-to-text | **Saaras v4**, code-mixed mode, language detected automatically | ₹0.49 per minute of retailer speech |
| Voice | **Bulbul v3**, speaker Priya | ₹3 per 1,000 characters spoken |

The page header shows which model and voice are active, and a red banner appears if the key is missing. The call plan, back office and tests work without any key. If Sarvam's model does not answer within `SARVAM_PATIENCE_S` (45 s), Asha apologises and the call is handed to a person. The browser's built-in speech can stand in for Sarvam's voice (**Voice** menu under ⚙), and the code also has adapters for Claude and Gemini (`AGENT_PROVIDER`); neither is used by default.

All other settings (models, thresholds, file paths) are listed with their defaults in [.env.example](.env.example).

## The console

| Tab | What it shows |
|---|---|
| **Call console** | Pick a retailer (search, or filter by due today, not due and do-not-call) and start a call. Click the microphone, or press **Space**, and talk: recording stops by itself when you pause, and the language is detected automatically. You can also type, or click one of the suggested replies, which follow the call's language and stage. **Text chat** starts a typed conversation instead, as on WhatsApp: Asha writes first, keeps her messages short, and there is no voice either way. Each of Asha's actions appears in the conversation as it happens (identity confirmed, item added, read-back, order placed), and the call ends with a summary card. The ⚙ button holds the voice settings: voice engine, speech on or off, hands-free listening, a simulated poor line, and a sound test. The right-hand panel has four tabs: **Order** (progress from items to distributor, the live cart, the order sent to the distributor), **Actions** (every tool call), **Briefing** (what Asha was told, locked until identity is confirmed) and **Follow-ups** (callbacks, tickets, escalations, insights). |
| **Today's call plan** | Who to call on the business date (2026-11-20, derived from the data), in which slot of their preferred window, why, and what to lead with. Filter by window, language or text; **Call** dials straight from the plan, and clicking a row opens the retailer. It also lists who is not due, who is suppressed (do-not-call) and who a sales representative will call instead. |
| **Back office** | Orders, with status and distributor reference; callbacks, complaints, escalations, do-not-call requests and market insights raised by calls; and the call log. Click a call to read its transcript. |

## Five-minute demo

1. **Brief's sample call.** The brief's retailer, R001 Sharma Traders, is flagged Do-Not-Call in the data, so the console refuses to dial it (click it to see). Use **R039 Anand Stores, Patna** (Hindi; buys Parachute; Saffola is a preferred brand it has never bought).
2. Start the call and reply as the retailer, for example:
   - "Haan bataiye. Parachute ka stock thoda kam hai."
   - "500 ml ke 15 aur 200 ml ke 10 de dijiye."
   - Asha suggests Saffola Gold: "Haan, 10 litre bhej dena."
   - Asha reads the order back: "Haan, confirm kar dijiye."
3. The structured order appears in the workspace and the back office: Parachute 500 ml × 15, 200 ml × 10, Saffola Gold 1 L × 10, ₹5,160, `SUBMITTED_TO_DISTRIBUTOR`, with a DMS reference from the mock order system.

Surprise scenarios (any retailer; R039 used here):

| Scenario | Say | Expected behaviour |
|---|---|---|
| Hindi → English | "Can we continue in English?" | Asha switches to English; the voice and recognition locale switch with her. |
| Out-of-stock product | "Parachute 1 litre bhi chahiye" | D004 has none. Asha says so and offers Parachute 500 ml (in stock) instead. |
| Complaint about the last order | "Pichhli baar 200 ml ki jagah 100 ml aa gaya tha" | Apologises, asks for the details, raises a complaint ticket, then asks whether to continue with today's order. |
| Quantity changed midway | "500 ml 15 nahi, 20 kar do" | The quantity is replaced, not added. Asha must read the order back again before she can place it. |
| "10 boxes" | "200 ml ke 10 box bhej do" | The data has no box size, so Asha asks how many pieces that is. She never guesses a conversion. |
| Refuses, agrees to a callback | "Abhi order nahi, kal shaam 6 baje call karna" | No pushing. A callback is scheduled for the time given. It appears in the back office, and the planner puts it first on that day's plan. |

Turn on **Poor line (next turn)** to simulate a poor phone line for the next reply. Asha then confirms what she heard instead of acting on it.

## Tests

```bash
pytest -q                                  # 62 tests, no API or speech calls
python -m playwright install chromium      # once
python tests/ui_smoke.py /tmp/screens      # browser run of a full call against a scripted model
```

The unit tests cover data loading, the recommendation and planning rules, product search, language detection, every order guardrail, the mock order system, and the agent loop. The agent-loop tests use a scripted stand-in for the model. They check tool dispatch, the identity gate, refusals and API failures, and that each request extends the previous one exactly (needed for prompt caching). The Sarvam adapter is tested the same way, against a scripted HTTP transport: the tool-call format in both directions, fallback between models, rate limits, a missing key or exhausted credits, and unreadable tool arguments. So are the speech endpoints and the `.env` loader.

## Scenario evaluation with a simulated retailer

```bash
python -m sim.run_scenarios --list         # 21 scenarios
python -m sim.run_scenarios                # all of them, on the configured model (about 10 minutes and ₹6 on Sarvam)
python -m sim.run_scenarios --only CS07,SX1
```

A second model plays the retailer from the scenario's script, the real agent handles the call, and each run is checked against expected outcomes: order placed or not, tickets raised, units never converted from boxes, and so on. Every scenario also checks that Asha said she is an AI assistant in her first turn. The report goes to `outputs/scenario_runs/<timestamp>/report.md`, with transcripts, tool calls and model attempts in `results.json`.

> **Results (10 Dec 2026, Sarvam-105B as agent and as simulated retailer):** all 21 scenarios pass in one run of the final code ([report](outputs/scenario_runs/20261210-003620/report.md)). The agent's model cost was ₹3.02 for the 21 calls, ₹0.14 a call on average (₹0.03–0.22), and the simulator cost ₹2.52. A call used about 10 model requests; 96% of input tokens were served from Sarvam's cache. The median scenario's typical turn took 1.7 s, and all 215 model requests succeeded at the first attempt. Two earlier runs scored 19/21; the failures led to three agent fixes, described in [docs/SOLUTION.md §1.3](docs/SOLUTION.md).
>
> **Cost:** Sarvam's model is paid from the account's credit (₹100 on sign-up). A full run costs about ₹5 including the simulator. When the credit runs out Sarvam returns an error (402), the console says so, and calls are handed to a person.

## Impact model

```bash
python -m analysis.impact_model            # writes outputs/impact_model.md and .json
```

It computes baselines from the workbook, plus the load, unit cost and commercial levers at 5 lakh calls a day. Every assumption is listed in one dictionary at the top of the file.

## Repository layout

| Folder | What it holds |
|---|---|
| [`app/`](app/) | The server and the business logic: data loading, call planning, recommendations, stock, order rules and the mock distributor order system |
| [`app/agent/`](app/agent/) | Asha, the AI agent: her instructions, her 13 tools, the conversation loop and the model connection |
| [`web/`](web/) | The browser console: call console, today's call plan and back office (HTML, CSS and JavaScript, no build step) |
| [`sim/`](sim/) | The scenario runner: a simulated retailer goes through 21 scripted situations and every call is checked |
| [`tests/`](tests/) | 62 unit tests (no API calls) and a browser end-to-end test |
| [`analysis/`](analysis/) | The impact and scale model behind the load and cost figures |
| [`data/`](data/) | The synthetic workbook supplied with the challenge |
| [`docs/`](docs/) | The full solution write-up |
| [`presentations/`](presentations/) | The solution presentation and the scalability approach (PDF) |
| [`outputs/`](outputs/) | Created at run time: orders, the operations database and reports. Only the latest scenario report is kept in the repository |

### Main files in `app/`

| File | Role |
|---|---|
| `config.py` | Settings from environment variables and `.env` |
| `data_store.py` | Loads and validates the workbook; the data-quality report |
| `planner.py` | Who to call today, in which window, and why |
| `recommender.py` | Replenishment and cross-sell rules, each suggestion with a reason |
| `catalog.py` | Product search across colloquial names, Hindi script and pack sizes |
| `inventory.py` | Live stock: the distributor's snapshot minus reservations |
| `order_engine.py` | The cart and its guardrails, the read-back, placing the order, the structured order record |
| `oms.py` | Mock distributor order system: validation and de-duplication |
| `ops_store.py` | SQLite store for calls, orders, stock reservations and follow-up tasks |
| `speech.py` | Sarvam speech-to-text and text-to-speech |
| `server.py` | FastAPI: the REST API, the mock order endpoint and the console |
| `agent/prompts.py` | Asha's instructions and the per-call context (retailer, language, voice or chat) |
| `agent/tools.py` | The 13 tools she can call |
| `agent/session.py` | One call or chat: the conversation loop, the identity check and the call record |
| `agent/language.py` | Detects the language of each message |
| `agent/sarvam_llm.py` | The connection to Sarvam-105B |
