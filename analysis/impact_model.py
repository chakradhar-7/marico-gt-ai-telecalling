"""Business impact and scale model.

    python -m analysis.impact_model            # writes outputs/impact_model.md and .json

Every figure is either computed from the synthetic workbook (marked "data") or
derived from an explicit planning assumption (ASSUMPTIONS below). The
assumptions are placeholders for pilot measurements and vendor quotes; change
them here and re-run.
"""
from __future__ import annotations

import dataclasses
import json
import math
import statistics
import tempfile
from collections import Counter
from pathlib import Path

from app.agent.prompts import build_static_prompt
from app.agent.tools import TOOLS
from app.config import ROOT, load_settings
from app.services import build_services

ASSUMPTIONS = {
    # --- scale target
    "target_conversations_per_day": 500_000,
    "avg_connected_call_min": 3.0,
    "first_attempt_connect_rate": 0.65,
    "max_attempts": 3,
    "unanswered_attempt_min": 0.5,
    "peak_overhead_factor": 1.2,  # ringing, retries and set-up on top of live conversations
    "retailer_turns_per_call": 8,
    "model_calls_per_retailer_turn": 1.6,  # tool round trips
    # --- money
    "usd_inr": 88.0,
    "telephony_inr_per_min": 0.50,
    # Speech at Sarvam AI's pay-as-you-go list prices (docs.sarvam.ai, Dec 2026); volume tiers are lower.
    "stt_inr_per_min": 0.49,          # Saaras, billed per second of retailer audio
    "tts_inr_per_1k_chars": 2.00,     # Bulbul v4 Flash (Bulbul v3: Rs 3.00)
    "tts_chars_per_agent_min": 750,   # measured: Bulbul speaks ~12.4 Hindi characters a second
    "agent_talk_share": 0.5,
    "infra_inr_per_min": 0.20,
    # --- human baseline
    "telecaller_cost_inr_per_month": 30_000,
    "working_days_per_month": 26,
    "telecaller_connected_calls_per_day": 60,
    "baseline_order_conversion": 0.35,
    "human_followup_share": 0.08,  # share of AI calls that create human work (complaints, requests)
    # --- commercial levers (hypotheses to validate in an A/B pilot)
    "cross_sell_acceptance": 0.15,
    "replenishment_completeness_uplift": 0.06,  # AOV from prompting every due SKU
    "conversion_uplift_pp": 0.05,  # calling at the reorder point, in the preferred window
    "trial_listing_retention": 0.6,
    "calls_per_retailer_per_month": 2.0,
}

# Sarvam list prices, INR per million tokens (docs.sarvam.ai, Dec 2026; introductory until the end of 2026,
# GST extra). Caching is automatic: a new (uncached) prompt token costs the input price.
MODEL_PRICES_INR = {
    "sarvam-105b": {"input": 10.0, "output": 25.0, "cache_read": 0.25, "cache_write": 10.0},
}
# Claude API list prices, USD per million tokens (5-minute cache writes), for comparison.
MODEL_PRICES = {
    "claude-opus-5-5": {"input": 4.0, "output": 20.0, "cache_read": 0.20, "cache_write": 5.0},
    "claude-sonnet-5-5": {"input": 2.0, "output": 10.0, "cache_read": 0.10, "cache_write": 2.5},
    "claude-haiku-5-5": {"input": 0.10, "output": 0.50, "cache_read": 0.01, "cache_write": 0.125},
}


def est_tokens(text: str) -> int:
    """Rough token estimate: ~4 chars/token for English, ~2.5 for Indic scripts."""
    indic = sum(1 for ch in text if 0x0900 <= ord(ch) <= 0x0D7F)
    return int((len(text) - indic) / 4 + indic / 2.5)


def llm_tokens_per_call(static_tokens: int, briefing_tokens: int, a: dict) -> dict[str, int]:
    """Token flow for one call with an append-only, cached conversation."""
    steps = int(round(a["retailer_turns_per_call"] * a["model_calls_per_retailer_turn"]))
    per_step_new = 120 + 90  # retailer text / tool results + previous assistant output echoed
    output_per_step = 60 + 150  # spoken reply or tool call + low-effort thinking
    cached_prefix = static_tokens
    read = write = out = 0
    for i in range(steps):
        new = per_step_new + (briefing_tokens if i == 2 else 0) + (180 if i == 0 else 0)  # call context once
        read += cached_prefix
        write += new
        out += output_per_step
        cached_prefix += new + output_per_step
    return {"model_calls": steps, "cache_read": read, "cache_write": write, "output": out}


def run() -> dict:
    tmp = Path(tempfile.mkdtemp())
    settings = dataclasses.replace(load_settings(), db_path=tmp / "ops.sqlite3", outputs_dir=tmp)
    sv = build_services(settings)
    st = sv.store
    a = ASSUMPTIONS

    # ------------------------------------------------------------ data facts
    prefs = list(st.preferences.values())
    typical = [p.typical_order_value_inr for p in prefs]
    plan = sv.planner.build_plan()
    calls = plan["calls"]
    windows = Counter(p.window_label for p in prefs if not p.do_not_call)
    plan_windows = plan["summary"]["by_window"]
    xs_values, xs_has = [], 0
    briefing_sizes = []
    for rid in st.retailers:
        b = sv.recommender.briefing(rid, sv.inventory.stock)
        briefing_sizes.append(est_tokens(json.dumps(b, ensure_ascii=False)) + 700)  # + distributor stock table
        primary = b["cross_sell"]["primary"]
        if primary:
            xs_has += 1
            xs_values.append(primary["trial_units"] * primary["unit_price_inr"])
    owned = [len(v) for v in st.history.values()]
    data = {
        "retailers": len(st.retailers),
        "skus": len(st.products),
        "languages": len({r.language for r in st.retailers.values()}),
        "distributors": len({r.distributor_id for r in st.retailers.values()}),
        "typical_order_value_inr_mean": round(statistics.mean(typical)),
        "typical_order_value_inr_median": round(statistics.median(typical)),
        "skus_per_retailer": statistics.mean(owned),
        "assortment_penetration": statistics.mean(owned) / len(st.products),
        "due_today": len(calls),
        "due_today_share": len(calls) / (len(st.retailers) - plan["summary"]["suppressed_do_not_call"]),
        "expected_orders_today": plan["summary"]["expected_orders"],
        "expected_order_value_today_inr": plan["summary"]["expected_order_value_inr"],
        "retailers_with_in_stock_cross_sell": xs_has,
        "median_cross_sell_trial_value_inr": statistics.median(xs_values) if xs_values else 0,
        "preferred_window_share": {k: round(v / sum(windows.values()), 3) for k, v in sorted(windows.items())},
        "todays_plan_by_window": plan_windows,
    }

    # ------------------------------------------------------------ scale math
    N = a["target_conversations_per_day"]
    miss = 1 - a["first_attempt_connect_rate"]
    dials_per_conversation = sum(miss ** k for k in range(a["max_attempts"]))
    reach = 1 - miss ** a["max_attempts"]
    peak_share = max(data["preferred_window_share"].values())
    peak_window = max(data["preferred_window_share"], key=data["preferred_window_share"].get)
    peak_window_min = 120
    peak_concurrency = N * peak_share * a["avg_connected_call_min"] / peak_window_min
    flat_minutes = 8 * 60  # 10:00-14:00 and 15:00-19:00 windows
    flat_concurrency = N * a["avg_connected_call_min"] / flat_minutes
    turn_seconds = a["avg_connected_call_min"] * 60 / a["retailer_turns_per_call"]
    peak_rps = peak_concurrency * a["model_calls_per_retailer_turn"] / turn_seconds
    scale = {
        "dials_per_conversation": round(dials_per_conversation, 2),
        "dials_per_day": int(N * dials_per_conversation),
        "reach_within_attempts": round(reach, 3),
        "peak_window": peak_window,
        "peak_window_share": peak_share,
        "peak_concurrent_conversations": int(peak_concurrency),
        "peak_channels_with_overhead": int(peak_concurrency * a["peak_overhead_factor"]),
        "concurrency_if_windows_balanced": int(flat_concurrency),
        "peak_model_requests_per_sec": int(peak_rps),
        "model_requests_per_day": int(N * a["retailer_turns_per_call"] * a["model_calls_per_retailer_turn"]),
        "call_minutes_per_day": int(N * a["avg_connected_call_min"]),
    }

    # ------------------------------------------------------------- unit cost
    static = est_tokens(build_static_prompt(st, settings.persona_name)) + est_tokens(json.dumps(TOOLS))
    briefing = int(statistics.median(briefing_sizes))
    tok = llm_tokens_per_call(static, briefing, a)
    llm_cost = {}
    for model, p in MODEL_PRICES_INR.items():
        inr = (tok["cache_read"] * p["cache_read"] + tok["cache_write"] * p["cache_write"]
               + tok["output"] * p["output"]) / 1e6
        llm_cost[model] = {"usd_per_call": round(inr / a["usd_inr"], 4), "inr_per_call": round(inr, 2)}
    for model, p in MODEL_PRICES.items():
        usd = (tok["cache_read"] * p["cache_read"] + tok["cache_write"] * p["cache_write"]
               + tok["output"] * p["output"]) / 1e6
        llm_cost[model] = {"usd_per_call": round(usd, 4), "inr_per_call": round(usd * a["usd_inr"], 2)}

    minutes = a["avg_connected_call_min"]
    agent_min = minutes * a["agent_talk_share"]
    tts_inr = agent_min * a["tts_chars_per_agent_min"] / 1000 * a["tts_inr_per_1k_chars"]
    stt_inr = (minutes - agent_min) * a["stt_inr_per_min"]  # only the retailer's audio is transcribed
    voice_inr = minutes * (a["telephony_inr_per_min"] + a["infra_inr_per_min"]) + stt_inr + tts_inr
    retry_inr = (dials_per_conversation - 1) * a["unanswered_attempt_min"] * a["telephony_inr_per_min"]
    human_day = a["telecaller_cost_inr_per_month"] / a["working_days_per_month"]
    human_telephony = minutes * a["telephony_inr_per_min"] + retry_inr
    human_per_call = human_day / a["telecaller_connected_calls_per_day"] + human_telephony
    conv_ai = a["baseline_order_conversion"] + a["conversion_uplift_pp"]
    unit = {"human": {
        "cost_per_connected_call_inr": round(human_per_call, 1),
        "telephony_inr_per_call": round(human_telephony, 2),
        "orders_per_telecaller_day": round(a["telecaller_connected_calls_per_day"] * a["baseline_order_conversion"], 1),
        "cost_per_order_inr": round(human_per_call / a["baseline_order_conversion"], 1),
    }}
    for model, c in llm_cost.items():
        per_call = c["inr_per_call"] + voice_inr + retry_inr + a["human_followup_share"] * human_per_call
        unit[model] = {
            "llm_inr_per_call": c["inr_per_call"],
            "voice_and_infra_inr_per_call": round(voice_inr + retry_inr, 2),
            "human_followup_inr_per_call": round(a["human_followup_share"] * human_per_call, 2),
            "cost_per_connected_call_inr": round(per_call, 2),
            "cost_per_order_inr": round(per_call / conv_ai, 1),
            "daily_cost_at_target_inr_lakh": round(per_call * N / 1e5, 1),
        }
    tokens = {"static_prefix_est": static, "briefing_est": briefing, **tok}

    # -------------------------------------------------------- commercial levers
    aov = data["typical_order_value_inr_median"]
    xs_add = a["cross_sell_acceptance"] * data["median_cross_sell_trial_value_inr"]
    aov_ai = aov * (1 + a["replenishment_completeness_uplift"]) + xs_add
    new_listings_per_month = a["calls_per_retailer_per_month"] * a["cross_sell_acceptance"] * a["trial_listing_retention"]
    pen0 = data["assortment_penetration"]
    pen6 = min(1.0, pen0 + 6 * new_listings_per_month / data["skus"])
    value_per_call_human = a["baseline_order_conversion"] * aov
    value_per_call_ai = conv_ai * aov_ai
    levers = {
        "baseline_aov_inr": aov,
        "ai_aov_inr": round(aov_ai),
        "aov_uplift_pct": round(100 * (aov_ai / aov - 1), 1),
        "cross_sell_value_per_order_inr": round(xs_add),
        "conversion_baseline": a["baseline_order_conversion"],
        "conversion_ai": conv_ai,
        "order_value_per_connected_call_human_inr": round(value_per_call_human),
        "order_value_per_connected_call_ai_inr": round(value_per_call_ai),
        "assortment_penetration_now": round(pen0, 3),
        "assortment_penetration_6_months": round(pen6, 3),
        "new_listings_per_retailer_per_month": round(new_listings_per_month, 3),
        "gmv_per_day_at_target_inr_crore": round(N * value_per_call_ai / 1e7, 1),
        "telecaller_equivalent_headcount": int(N / a["telecaller_connected_calls_per_day"]),
    }
    return {"assumptions": a, "model_prices_inr_per_mtok": MODEL_PRICES_INR, "model_prices_usd_per_mtok": MODEL_PRICES,
            "data": data, "scale": scale,
            "tokens_per_call": tokens, "unit_economics": unit, "levers": levers}


def to_markdown(r: dict) -> str:
    d, s, u, l, t = r["data"], r["scale"], r["unit_economics"], r["levers"], r["tokens_per_call"]
    inr = lambda x: f"Rs {x:,.0f}"  # noqa: E731
    rows = [
        "# Impact and scale model (generated by analysis/impact_model.py)",
        "",
        "## From the synthetic data",
        f"- {d['retailers']} retailers, {d['skus']} SKUs, {d['distributors']} distributors, {d['languages']} languages.",
        f"- Typical order value: median {inr(d['typical_order_value_inr_median'])}, mean {inr(d['typical_order_value_inr_mean'])}.",
        f"- Assortment penetration: {d['skus_per_retailer']:.0f} of {d['skus']} SKUs per retailer ({d['assortment_penetration']:.0%}).",
        f"- Call plan for the business date: {d['due_today']} retailers due ({d['due_today_share']:.0%} of callable), "
        f"{d['expected_orders_today']} expected orders worth {inr(d['expected_order_value_today_inr'])}.",
        f"- Preferred windows: " + ", ".join(f"{k} {v:.0%}" for k, v in d["preferred_window_share"].items()) + ".",
        f"- {d['retailers_with_in_stock_cross_sell']} retailers have an in-stock cross-sell candidate; median trial basket "
        f"{inr(d['median_cross_sell_trial_value_inr'])}.",
        "",
        "## Scale: 5 lakh conversations a day",
        f"- Dials per conversation {s['dials_per_conversation']} -> {s['dials_per_day']:,} dials/day; reach within "
        f"3 attempts {s['reach_within_attempts']:.0%}.",
        f"- Peak window {s['peak_window']} holds {s['peak_window_share']:.0%} of retailers -> "
        f"{s['peak_concurrent_conversations']:,} concurrent conversations "
        f"({s['peak_channels_with_overhead']:,} channels with overhead). Balanced windows would need "
        f"{s['concurrency_if_windows_balanced']:,}.",
        f"- Model requests: {s['model_requests_per_day']:,}/day, about {s['peak_model_requests_per_sec']:,}/s at peak.",
        f"- Call minutes: {s['call_minutes_per_day']:,}/day.",
        "",
        "## Unit economics (INR per connected call)",
        f"Estimated tokens per call: static prefix ~{t['static_prefix_est']:,}, briefing ~{t['briefing_est']:,}; "
        f"{t['model_calls']} model calls, {t['cache_read']:,} cache-read, {t['cache_write']:,} cache-write, "
        f"{t['output']:,} output tokens.",
        "",
        "| Option | LLM | Voice + infra | Human follow-up | Per connected call | Per order | Daily cost at 5 lakh |",
        "|---|---|---|---|---|---|---|",
        f"| Human telecaller | - | - | - | {inr(u['human']['cost_per_connected_call_inr'])} | "
        f"{inr(u['human']['cost_per_order_inr'])} | - |",
    ]
    for m in [k for k in u if k != "human"]:
        x = u[m]
        rows.append(f"| AI agent on {m} | {x['llm_inr_per_call']:.2f} | {x['voice_and_infra_inr_per_call']:.2f} | "
                    f"{x['human_followup_inr_per_call']:.2f} | {x['cost_per_connected_call_inr']:.2f} | "
                    f"{inr(x['cost_per_order_inr'])} | Rs {x['daily_cost_at_target_inr_lakh']} lakh |")
    rows += [
        "",
        "## Commercial levers (hypotheses for the pilot to validate)",
        f"- AOV {inr(l['baseline_aov_inr'])} -> {inr(l['ai_aov_inr'])} (+{l['aov_uplift_pct']}%): complete "
        f"replenishment prompts plus one cross-sell ({inr(l['cross_sell_value_per_order_inr'])} per order on average).",
        f"- Conversion {l['conversion_baseline']:.0%} -> {l['conversion_ai']:.0%}; order value per connected call "
        f"{inr(l['order_value_per_connected_call_human_inr'])} -> {inr(l['order_value_per_connected_call_ai_inr'])}.",
        f"- Assortment penetration {l['assortment_penetration_now']:.0%} -> {l['assortment_penetration_6_months']:.0%} "
        f"in six months ({l['new_listings_per_retailer_per_month']} retained new listings per retailer per month).",
        f"- 5 lakh conversations a day is the work of ~{l['telecaller_equivalent_headcount']:,} telecallers; "
        f"order value routed through the channel ~Rs {l['gmv_per_day_at_target_inr_crore']} crore/day.",
        "",
        "Assumptions: see `ASSUMPTIONS` in analysis/impact_model.py.",
    ]
    return "\n".join(rows) + "\n"


def main() -> None:
    result = run()
    out = ROOT / "outputs"
    out.mkdir(exist_ok=True)
    (out / "impact_model.json").write_text(json.dumps(result, indent=2, default=str))
    md = to_markdown(result)
    (out / "impact_model.md").write_text(md)
    print(md)


if __name__ == "__main__":
    main()
