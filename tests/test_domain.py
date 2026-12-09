"""Deterministic business logic: data, recommendations, planner, catalogue, language."""
import datetime as dt

from app.agent.language import detect_language, locale_for


# ----------------------------------------------------------------------- data
def test_workbook_loads_completely(services):
    st = services.store
    assert len(st.retailers) == 100
    assert len(st.products) == 20
    assert sum(len(v) for v in st.history.values()) == 1000
    assert len(st.inventory) == 200
    assert len(st.scenarios) == 19
    assert st.as_of == dt.date(2026, 11, 20)
    assert not st.load_warnings


def test_quality_report_flags_dnc_sample_retailer(services):
    findings = {f["id"]: f for f in services.store.quality_report()}
    assert "R001 Sharma Traders" in findings["DQ01"]["finding"]
    assert findings["DQ01"]["severity"] == "critical"
    assert {"DQ02", "DQ07", "DQ10", "DQ11"} <= set(findings)


# ------------------------------------------------------------ recommendation
def test_replenishment_projection_matches_formula(services):
    # R001 / P014 Set Wet gel: last 9, avg 8/month, 44 days ago, cycle 28, lead 2
    lines = {l.sku_id: l for l in services.recommender.replenishment("R001", services.inventory.stock)}
    gel = lines["P014"]
    assert gel.projected_on_hand == 0.0
    assert gel.urgency == "due_now"
    assert gel.need_units == 8  # 8/30 * (28 + 2) = 8
    assert gel.suggested_units == 8


def test_low_stock_allocation_caps_suggestion_pro_rata(services):
    lines = {l.sku_id: l for l in services.recommender.replenishment("R022", services.inventory.stock)}
    gold5 = lines["P007"]  # D003 has 15 units for retailers needing more than that
    assert gold5.stock_status == "Low stock"
    assert gold5.suggested_units < gold5.need_units
    assert "pro-rata" in gold5.cap_reason


def test_out_of_stock_regular_gets_alternatives(services):
    alts = services.recommender.alternatives("P006", "D005", services.inventory.stock)
    assert alts, "expected an in-stock substitute for Saffola Gold at D005"
    assert all(a["available_units"] > 0 for a in alts)
    assert alts[0]["sku_id"] in {"P008"}  # Saffola Active: same brand and category


def test_alternative_prefers_nearest_pack_of_same_product(services):
    # D004 has no Parachute 1 L; the 500 ml is a closer substitute than the 200 ml.
    alts = services.recommender.alternatives("P003", "D004", services.inventory.stock)
    assert alts[0]["sku_id"] == "P001"


def test_cross_sell_only_new_in_stock_skus(services):
    owned = {h.sku_id for h in services.store.history_for("R039")}
    xs = services.recommender.cross_sell("R039", services.inventory.stock)
    assert xs
    for c in xs:
        assert c.sku_id not in owned
        assert c.stock_available >= 2
    # R039's label is "Saffola Gold replenishment" but it never bought Gold -> introduce Gold 1 L
    assert xs[0].sku_id == "P006"


def test_briefing_limits_prompts(services):
    b = services.recommender.briefing("R039", services.inventory.stock, max_prompts=3)
    assert len(b["lead_with"]) <= 3
    assert b["cross_sell"]["primary"] is not None


# -------------------------------------------------------------------- planner
def test_planner_suppresses_dnc_and_ranks_calls(services):
    plan = services.planner.build_plan()
    suppressed = {c["retailer_id"] for c in plan["suppressed"]}
    assert suppressed == {"R001", "R025", "R082"}
    ranks = [c["priority_rank"] for c in plan["calls"]]
    assert ranks == sorted(ranks) and ranks[0] == 1
    for c in plan["calls"]:
        pref = services.store.preferences[c["retailer_id"]]
        assert pref.window_start.strftime("%H:%M") <= c["slot_time"] < pref.window_end.strftime("%H:%M")


def test_recorded_dnc_suppresses_future_calls(services):
    assert not services.planner.is_suppressed("R039")[0]
    services.ops.add_task("dnc", "R039", "CALL-X", {"retailer_words": "mat karo call"})
    assert services.planner.is_suppressed("R039")[0]


def test_callback_today_goes_first(services):
    services.ops.add_task("callback", "R005", "CALL-X", {
        "callback_date": services.store.as_of.isoformat(), "callback_time": "17:30", "reason": "busy"})
    plan = services.planner.build_plan()
    assert plan["calls"][0]["retailer_id"] == "R005"
    assert plan["calls"][0]["decision"] == "callback"


# ------------------------------------------------------------------ catalogue
def test_catalog_exact_pack(services):
    res = services.catalog.search("Parachute 500 ml")
    assert res["candidates"][0]["sku_id"] == "P001"
    assert not res["needs_clarification"]


def test_catalog_small_bottle_is_ambiguous(services):
    res = services.catalog.search("Parachute chhoti bottle")
    assert res["needs_clarification"]


def test_catalog_devanagari_and_litres(services):
    assert services.catalog.search("पैराशूट 200 एमएल")["candidates"][0]["sku_id"] == "P002"
    assert services.catalog.search("saffola gold 5 litre")["candidates"][0]["sku_id"] == "P007"


# ------------------------------------------------------------------- language
def test_language_detection_by_script():
    assert detect_language("पिछली बार Parachute 500 ml के 12 पीस लिए थे", "Hindi") == "Hindi"
    assert detect_language("मागच्या वेळी Parachute घेतले होते", "Marathi") == "Marathi"
    assert detect_language("Sure, I have added ten pieces of Parachute 500 ml.", "Hindi") == "English"
    assert detect_language("சரி, பத்து பீஸ் சேர்த்துவிட்டேன்", "Tamil") == "Tamil"
    assert detect_language("ok", "Hindi") is None
    assert locale_for("Telugu") == "te-IN"
