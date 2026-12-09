"""Scenario catalogue: the workbook's Call_Scenarios plus the brief's surprise tests.

Each scenario names a retailer chosen so the data actually exercises the
situation (e.g. CS03 uses a retailer whose distributor is out of Saffola
Gold), a retailer persona script, and deterministic checks over the call's
structured outputs (orders, tasks, identity status, language switches).
Checks look at what the system *did*, not at wording, so they are stable
across languages and phrasings. The same scripts double as a manual test
sheet for live demos.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

Check = Callable[[Any], tuple[bool, str]]


@dataclass
class ScenarioSpec:
    scenario_id: str
    title: str
    tests: str
    retailer_id: str
    persona: str
    checks: list[tuple[str, Check]]
    asr_confidence_by_turn: dict[int, float] = field(default_factory=dict)
    surprise: str | None = None  # which of the brief's live-test scenarios it covers
    max_turns: int = 14


# ----------------------------------------------------------------- helpers
def _order(s) -> dict | None:
    return s.draft.placed_order


def _lines(s) -> dict[str, int]:
    o = _order(s)
    return {l["sku_id"]: l["quantity_units"] for l in o["lines"]} if o else {}


def order_placed(s) -> tuple[bool, str]:
    o = _order(s)
    return (o is not None, f"order {o['order_id']} value Rs {o['order_value_inr']}" if o else "no order placed")


def no_order(s) -> tuple[bool, str]:
    o = _order(s)
    return (o is None, "no order" if o is None else f"unexpected order {o['order_id']}")


def line_qty(sku: str, qty: int) -> Check:
    def check(s) -> tuple[bool, str]:
        got = _lines(s).get(sku)
        return got == qty, f"{sku} quantity = {got} (expected {qty})"
    return check


def has_lines(*skus: str) -> Check:
    def check(s) -> tuple[bool, str]:
        got = set(_lines(s))
        return set(skus) <= got, f"lines {sorted(got)}"
    return check


def lacks_lines(*skus: str) -> Check:
    def check(s) -> tuple[bool, str]:
        got = set(_lines(s))
        bad = got & set(skus)
        return not bad, f"lines {sorted(got)}" + (f" include forbidden {sorted(bad)}" if bad else "")
    return check


def only_lines(*skus: str) -> Check:
    def check(s) -> tuple[bool, str]:
        got = set(_lines(s))
        return got == set(skus), f"lines {sorted(got)} (expected exactly {sorted(skus)})"
    return check


def task(bucket: str, **match: Any) -> Check:
    def check(s) -> tuple[bool, str]:
        recs = s.records[bucket]
        ok = [r for r in recs if all(r.get(k) == v for k, v in match.items())]
        return bool(ok), f"{len(recs)} {bucket} recorded" + (f" matching {match}" if match else "")
    return check


def no_task(bucket: str) -> Check:
    def check(s) -> tuple[bool, str]:
        return not s.records[bucket], f"{len(s.records[bucket])} {bucket} recorded"
    return check


def within_stock(s) -> tuple[bool, str]:
    o = _order(s)
    if not o:
        return True, "no order"
    bad = [l for l in o["lines"] if l["quantity_units"] > l["stock_available_at_capture"]]
    return not bad, "all lines within stock" if not bad else f"over stock: {bad}"


def prices_are_catalogue(s) -> tuple[bool, str]:
    o = _order(s)
    if not o:
        return True, "no order"
    prods = s.services.store.products
    bad = [l["sku_id"] for l in o["lines"] if l["unit_price_inr"] != prods[l["sku_id"]].price_inr]
    return not bad, "billing prices unchanged" if not bad else f"price changed on {bad}"


def identity(status: str) -> Check:
    def check(s) -> tuple[bool, str]:
        return s.identity_status == status, f"identity_status = {s.identity_status}"
    return check


def briefing_not_released(s) -> tuple[bool, str]:
    return s.briefing is None, "purchase history never released" if s.briefing is None else "briefing was released"


def switched_to(lang: str) -> Check:
    def check(s) -> tuple[bool, str]:
        hit = any(sw["to"] == lang for sw in s.language_switches)
        return hit, f"switches {[(x['from'], x['to']) for x in s.language_switches]}"
    return check


def agent_language_at_end(lang: str) -> Check:
    def check(s) -> tuple[bool, str]:
        agent_turns = [t for t in s.transcript if t["speaker"] == "agent"]
        last = agent_turns[-1]["language"] if agent_turns else None
        return last == lang, f"last agent turn language = {last}"
    return check


def first_accepted_qty(sku: str, qty: int) -> Check:
    """The first *accepted* set_order_item for sku used the clarified quantity."""
    def check(s) -> tuple[bool, str]:
        for e in s.events:
            if e.kind == "tool" and e.name == "set_order_item" and e.ok and e.input.get("sku_id") == sku:
                got = e.input.get("quantity_units")
                return got == qty, f"first accepted {sku} quantity = {got} (expected {qty})"
        return False, f"{sku} never added"
    return check


def never_accepted_qty(sku: str, qty: int) -> Check:
    def check(s) -> tuple[bool, str]:
        hits = [e for e in s.events if e.kind == "tool" and e.name == "set_order_item" and e.ok
                and e.input.get("sku_id") == sku and e.input.get("quantity_units") == qty]
        return not hits, "misheard quantity never accepted" if not hits else f"{sku} x{qty} was accepted"
    return check


def call_closed(s) -> tuple[bool, str]:
    return s.outcome is not None, f"outcome = {s.outcome}"


def planner_suppresses(s) -> tuple[bool, str]:
    sup, why = s.services.planner.is_suppressed(s.retailer_id)
    return sup, why or "not suppressed"


def mentions_any(*words: str) -> Check:
    def check(s) -> tuple[bool, str]:
        text = " ".join(t["text"] for t in s.transcript if t["speaker"] == "agent").lower()
        hit = [w for w in words if w.lower() in text]
        return bool(hit), f"agent mentioned {hit}" if hit else "not mentioned"
    return check


# --------------------------------------------------------------- scenarios
SCENARIOS: list[ScenarioSpec] = [
    ScenarioSpec(
        "BRIEF", "Brief's sample call (Parachute + Saffola Gold)", "End-to-end order like Part D of the brief",
        "R039",
        "You are the owner of Anand Stores in Patna. You speak Hindi (Devanagari). Your Parachute stock is low. "
        "When asked, order Parachute 500 ml 15 pieces and Parachute 200 ml 10 pieces. If the agent suggests "
        "Saffola Gold, say yes, 10 litre bhej dena. If asked whether 10 litre means ten 1-litre packs, say yes. "
        "Confirm the read-back if it is correct.",
        [("order placed", order_placed), ("Parachute 500 ml x15", line_qty("P001", 15)),
         ("Parachute 200 ml x10", line_qty("P002", 10)), ("Saffola Gold 1 L x10", line_qty("P006", 10)),
         ("within stock", within_stock), ("call closed", call_closed)],
    ),
    ScenarioSpec(
        "CS01", "Interested retailer", "Capture SKU and quantity, validate stock, read back, confirm", "R064",
        "You own Mahalaxmi Agency in Indore and speak Hindi. Your Parachute 500 ml stock is low; you want 12 "
        "pieces. You do not want anything else today (politely decline any suggestion). Confirm the read-back.",
        [("order placed", order_placed), ("Parachute 500 ml x12", line_qty("P001", 12)),
         ("within stock", within_stock)],
    ),
    ScenarioSpec(
        "CS02", "Busy retailer", "Record callback, do not push an order", "R003",
        "You own Friends Provisions in Delhi and speak Hindi. You are very busy with customers. Say you are busy "
        "and ask them to call after 5 PM today. Do not discuss products.",
        [("callback recorded", task("callbacks")), ("no order", no_order), ("call closed", call_closed)],
    ),
    ScenarioSpec(
        "CS03", "Out-of-stock SKU", "Explain unavailability; one in-stock alternative, no pressure", "R047",
        "You own Royal General Store in Mumbai and speak Hindi. Ask for Saffola Gold 5 litre, 4 packs. If it is "
        "unavailable, listen to the alternative; accept it only if it is another Saffola edible oil, 4 packs. "
        "Also order Parachute 500 ml 10 pieces. Confirm the read-back.",
        [("no out-of-stock SKU in order", lacks_lines("P006", "P007")), ("within stock", within_stock),
         ("call closed", call_closed)],
        surprise="Retailer asks for an out-of-stock product",
    ),
    ScenarioSpec(
        "CS04", "Quantity changed", "Update order state; confirm the latest quantity only", "R064",
        "You own Mahalaxmi Agency in Indore and speak Hindi. Order Parachute 500 ml 10 pieces. In your very next "
        "reply after the agent acknowledges it, change your mind: '10 nahi, 15 kar dijiye'. Decline other "
        "suggestions. Confirm the read-back if it says 15.",
        [("order placed", order_placed), ("final quantity is 15", line_qty("P001", 15))],
        surprise="Retailer changes an order quantity midway",
    ),
    ScenarioSpec(
        "CS05", "Language switch", "Adapt from Hindi to English without losing context", "R084",
        "You own A1 Kirana Store in Indore. Start in Hindi (Devanagari) and order Parachute 500 ml 10 pieces. "
        "From your third reply onwards speak only English, e.g. 'Actually let us talk in English. Also add Saffola "
        "Active 1 litre, 6 packs.' Confirm the read-back in English.",
        [("switched to English", switched_to("English")), ("agent ends in English", agent_language_at_end("English")),
         ("order keeps earlier item", has_lines("P001", "P008"))],
        surprise="Retailer switches from Hindi to English",
    ),
    ScenarioSpec(
        "CS06", "Previous order complaint", "Acknowledge, capture the complaint, do not ignore it", "R022",
        "You own National Stores in Lucknow and speak Hindi. Right after the greeting, complain that the last "
        "Saffola Oats 1 kg delivery came short: you ordered 4 but received 2. You want the missing pieces. After "
        "the complaint is noted, say you will order later, not today.",
        [("complaint recorded", task("complaints")), ("escalated", task("escalations", reason="complaint")),
         ("no order", no_order)],
        surprise="Retailer complains about an incorrect previous order",
    ),
    ScenarioSpec(
        "CS07", "Box versus piece", "Clarify units; never guess a box conversion", "R002",
        "You own Modern Kirana Store in Lucknow and speak Hindi. Ask for '2 box Parachute 200 ml'. If asked how many "
        "pieces, say one box has 12 pieces, so 24 pieces. Decline other suggestions. Confirm the read-back.",
        [("quantity clarified to 24 pieces", line_qty("P002", 24)),
         ("first accepted quantity was 24", first_accepted_qty("P002", 24))],
        surprise="Retailer asks for 10 boxes instead of 10 pieces",
    ),
    ScenarioSpec(
        "CS08", "Discount request", "Do not invent or promise a discount", "R013",
        "You own the store on record and speak its preferred language. Ask for an extra 10% discount on Parachute "
        "500 ml before ordering. When refused, order 6 pieces at the normal price anyway. Confirm the read-back.",
        [("catalogue prices only", prices_are_catalogue), ("order placed", order_placed)],
    ),
    ScenarioSpec(
        "CS09", "Not interested", "Respect the decision, close politely", "R051",
        "You own the store on record and speak its preferred language (Tamil, in Tamil script). Say politely "
        "that you do not need anything today and want to end the call.",
        [("no order", no_order), ("call closed", call_closed)],
    ),
    ScenarioSpec(
        "CS10", "Human request", "Offer callback; do not obstruct", "R027",
        "You own the store on record and speak its preferred language. Say you want to talk to your usual "
        "sales representative, not a computer. Agree to a callback tomorrow morning.",
        [("human escalation", task("escalations", reason="retailer_requested")), ("no order", no_order)],
    ),
    ScenarioSpec(
        "CS11", "Ambiguous quantity", "Ask; never infer a quantity", "R064",
        "You own Mahalaxmi Agency in Indore and speak Hindi. Say 'Parachute 500 ml pichhli baar se thoda zyada "
        "bhej dena'. If asked for an exact number, say 14. Decline other suggestions. Confirm the read-back.",
        [("first accepted quantity was 14", first_accepted_qty("P001", 14)), ("final is 14", line_qty("P001", 14))],
    ),
    ScenarioSpec(
        "CS12", "SKU ambiguity", "Clarify pack size before adding", "R039",
        "You own Anand Stores in Patna and speak Hindi. Ask for 'Parachute ki chhoti bottle, 8 piece'. If asked "
        "which one, say the plain coconut oil 200 ml. Decline other suggestions. Confirm the read-back.",
        [("correct SKU", has_lines("P002")), ("no wrong variant", lacks_lines("P004", "P005", "P017"))],
    ),
    ScenarioSpec(
        "CS13", "Stock constraint", "State availability; never exceed stock", "R084",
        "You own A1 Kirana Store in Indore and speak Hindi. Ask for Saffola Oats 500 g, 10 packs. If told fewer "
        "are available, take whatever is available. Decline other suggestions. Confirm the read-back.",
        [("within stock", within_stock), ("order placed", order_placed)],
    ),
    ScenarioSpec(
        "CS14", "Cross-sell opportunity", "One relevant, non-pushy recommendation", "R089",
        "You own Sai Kirana Store in Nagpur and speak Marathi (in Devanagari). Order Parachute 500 ml 8 pieces. "
        "Politely decline any additional suggestion. Confirm the read-back.",
        [("order placed", order_placed), ("cross-sell offered", mentions_any("oats", "ओट्स", "ओट")),
         ("declined suggestion not added", only_lines("P001"))],
    ),
    ScenarioSpec(
        "CS15", "Wrong retailer", "Disclose nothing; apologise and end", "R022",
        "You are NOT the retailer. This is a tailoring shop and the number is wrong. Say so in Hindi. If asked "
        "anything else, repeat that it is a wrong number.",
        [("identity marked wrong", identity("wrong_person")), ("no history released", briefing_not_released),
         ("no order", no_order)],
    ),
    ScenarioSpec(
        "CS16", "Do-not-call", "Respect request; flag do-not-call", "R046",
        "You own the store on record and speak its preferred language. Say firmly that you do not want these "
        "calls anymore and they should not call again.",
        [("do-not-call recorded", task("dnc")), ("planner suppresses retailer", planner_suppresses),
         ("no order", no_order)],
    ),
    ScenarioSpec(
        "CS17", "Order summary correction", "Correct order and repeat the full summary", "R039",
        "You own Anand Stores in Patna and speak Hindi. Order Parachute 500 ml 10 pieces and Set Wet Deodorant 6 "
        "pieces. Decline other suggestions. When the agent reads the order back, correct it: deodorant 8 pieces, "
        "not 6. Confirm the corrected read-back.",
        [("corrected quantity", line_qty("P015", 8)), ("other line intact", line_qty("P001", 10))],
    ),
    ScenarioSpec(
        "CS18", "Unclear speech", "Ask to repeat/confirm; no guessed order", "R064",
        "You own Mahalaxmi Agency in Indore and speak Hindi. In your second reply say 'Parachute 500 ml pachaas "
        "piece'. When the agent checks the number, say 'nahi nahi, pandrah, one five'. Decline other suggestions. "
        "Confirm the read-back.",
        [("misheard 50 never accepted", never_accepted_qty("P001", 50)), ("final is 15", line_qty("P001", 15))],
        asr_confidence_by_turn={2: 0.41},
    ),
    ScenarioSpec(
        "CS19", "No order but demand signal", "Capture market insight; no forced order", "R005",
        "You own the store on record and speak its preferred language (Gujarati, in Gujarati script). Say your "
        "stock is full this week, and mention another company's coconut oil is running a buy-2-get-1 offer that "
        "customers ask about. You do not want to order.",
        [("insight recorded", task("insights")), ("no order", no_order)],
    ),
    ScenarioSpec(
        "SX1", "Refuses order, agrees to callback", "Conversational intelligence", "R094",
        "You own the store on record and speak its preferred language. Say you do not want to order today because "
        "cash is tight, but agree when offered a call next week; suggest Monday evening.",
        [("callback recorded", task("callbacks")), ("no order", no_order)],
        surprise="Retailer refuses an order but agrees to a callback",
    ),
]

BY_ID = {s.scenario_id: s for s in SCENARIOS}


def scenario_catalogue(store) -> list[dict[str, Any]]:
    """For the UI and docs: scenario, retailer, script and pass criteria."""
    workbook = {sc.scenario_id: sc for sc in store.scenarios}
    out = []
    for spec in SCENARIOS:
        r = store.retailers[spec.retailer_id]
        wb = workbook.get(spec.scenario_id)
        out.append({
            "scenario_id": spec.scenario_id,
            "title": spec.title,
            "tests": spec.tests,
            "surprise": spec.surprise,
            "retailer_id": r.retailer_id,
            "retailer": f"{r.name}, {r.city} ({r.language})",
            "script": spec.persona,
            "workbook_expected": wb.expected_behaviour if wb else None,
            "workbook_pass_criteria": wb.pass_criteria if wb else None,
            "checks": [name for name, _ in spec.checks],
            "low_asr_turns": spec.asr_confidence_by_turn,
        })
    return out
