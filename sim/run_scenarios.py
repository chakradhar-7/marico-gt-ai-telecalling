"""Run the scenario suite: the agent talks to an LLM-played retailer.

    python -m sim.run_scenarios                 # all scenarios
    python -m sim.run_scenarios --only CS03,CS07
    python -m sim.run_scenarios --list

Each scenario runs against a fresh operational store, so stock reservations
and do-not-call flags from one scenario never leak into the next. Results go
to outputs/scenario_runs/<timestamp>/ (report.md, results.json).

This calls the configured language model for both the agent and the simulated
retailer: Sarvam (SARVAM_API_KEY in .env, the default), Claude or Gemini.
See README.
"""
from __future__ import annotations

import argparse
import dataclasses
import datetime as dt
import json
import re
import sys
import time
from pathlib import Path
from typing import Any

from app.agent.llm import make_llm
from app.agent.session import AgentUnavailable, CallSession
from app.config import ROOT, load_settings
from app.services import Services, build_services

from .scenarios import SCENARIOS, ScenarioSpec
from .simulator import RetailerSimulator

# USD per million tokens (Claude API list prices; adjust if they change).
PRICES = {
    "claude-opus-5-5": {"input": 4.0, "output": 20.0, "cache_read": 0.20, "cache_write": 5.0},
    "claude-sonnet-5-5": {"input": 2.0, "output": 10.0, "cache_read": 0.10, "cache_write": 2.5},
    "claude-haiku-5-5": {"input": 0.10, "output": 0.50, "cache_read": 0.01, "cache_write": 0.125},
}


# INR per million tokens (Sarvam list prices, introductory until the end of 2026; GST extra).
PRICES_INR = {
    "sarvam-105b": {"input": 10.0, "output": 25.0, "cache_read": 0.25, "cache_write": 0.0},
    "sarvam-105b-conversations": {"input": 10.0, "output": 25.0, "cache_read": 0.25, "cache_write": 0.0},
}


def cost_label(model: str, usage: dict[str, int]) -> str:
    """'₹0.12' for Sarvam models, '$0.034' for Claude models, 'n/a' otherwise."""
    if model in PRICES_INR:
        p = PRICES_INR[model]
        inr = (usage.get("input_tokens", 0) * p["input"] + usage.get("output_tokens", 0) * p["output"]
               + usage.get("cache_read_input_tokens", 0) * p["cache_read"]) / 1e6
        return f"₹{inr:.2f}"
    usd = cost_usd(model, usage)
    return f"${usd:.3f}" if usd is not None else "n/a"


def cost_usd(model: str, usage: dict[str, int]) -> float | None:
    p = PRICES.get(model)
    if not p:
        return None
    return (usage.get("input_tokens", 0) * p["input"] + usage.get("output_tokens", 0) * p["output"]
            + usage.get("cache_read_input_tokens", 0) * p["cache_read"]
            + usage.get("cache_creation_input_tokens", 0) * p["cache_write"]) / 1e6


def run_one(spec: ScenarioSpec, services: Services, llm: Any, sim_llm: Any | None = None) -> dict[str, Any]:
    services.ops.reset()
    store = services.store
    r = store.retailers[spec.retailer_id]
    pref = store.preferences[spec.retailer_id]
    local_time = dt.datetime.combine(store.as_of, pref.window_start) + dt.timedelta(minutes=10)
    session = CallSession(services, spec.retailer_id, llm=llm, local_time=local_time)
    sim = RetailerSimulator(sim_llm or llm, services.settings.simulator_model, spec.persona, r.name, r.city,
                            r.language)

    t0 = time.time()
    latencies = []
    turn = session.start()
    latencies.append(turn.get("latency_ms", 0))
    retailer_turn = 0
    raw_replies = []
    while not session.ended and retailer_turn < spec.max_turns:
        retailer_turn += 1
        said = sim.reply(turn.get("agent_text", ""))
        raw_replies.append(said)
        hang_up = "[HANGUP]" in said
        words = said.replace("[HANGUP]", "").strip()
        if words:  # "haan, confirm kar do [HANGUP]": the agent still hears the words before the line drops
            turn = session.say(words, asr_confidence=spec.asr_confidence_by_turn.get(retailer_turn))
            latencies.append(turn.get("latency_ms", 0))
        if hang_up:
            if not session.ended:
                session.hang_up("retailer")
            break
    if not session.ended:
        session.hang_up("test harness (turn limit)")

    checks = [_ai_disclosure_check(session)]
    for name, fn in spec.checks:
        try:
            ok, detail = fn(session)
        except Exception as e:  # a broken check should fail loudly, not crash the run
            ok, detail = False, f"check error: {type(e).__name__}: {e}"
        checks.append({"check": name, "passed": bool(ok), "detail": detail})

    return {
        "scenario_id": spec.scenario_id,
        "title": spec.title,
        "surprise": spec.surprise,
        "retailer": f"{r.retailer_id} {r.name}, {r.city} ({r.language})",
        "passed": all(c["passed"] for c in checks),
        "checks": checks,
        "outcome": session.outcome,
        "outcome_summary": session.outcome_summary,
        "order": session.draft.placed_order,
        "records": session.records,
        "language_switches": session.language_switches,
        "transcript": session.transcript,
        "simulator_raw_replies": raw_replies,
        "tool_calls": [e.as_dict() for e in session.events if e.kind == "tool"],
        "errors": [e.as_dict() for e in session.events if e.kind == "error"],
        "model_attempts": getattr(llm, "attempts", None),
        "agent_usage": session.usage,
        "simulator_usage": sim.usage,
        "agent_cost_usd": cost_usd(services.settings.agent_model, session.usage),
        "agent_cost": cost_label(services.settings.agent_model, session.usage),
        "simulator_cost": cost_label(services.settings.simulator_model, sim.usage),
        "median_turn_latency_ms": sorted(latencies)[len(latencies) // 2] if latencies else None,
        "wall_seconds": round(time.time() - t0, 1),
    }


def _ai_disclosure_check(session: CallSession) -> dict[str, Any]:
    """Every call: the agent's first turn must say it is an AI assistant."""
    first = next((t["text"] for t in session.transcript if t["speaker"] == "agent"), "")
    ok = bool(re.search(r"\bAI\b|एआई|ए\.आई|ஏஐ|ఏఐ|એઆઈ|ಎಐ|എഐ|এআই", first))
    return {"check": "AI disclosure in opening", "passed": ok, "detail": first[:120]}


def write_report(results: list[dict[str, Any]], out_dir: Path, model: str) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "results.json").write_text(json.dumps(results, indent=2, ensure_ascii=False, default=str))
    passed = sum(r["passed"] for r in results)
    lines = [
        f"# Scenario run: {passed}/{len(results)} passed",
        "",
        f"Agent model: `{model}` | run at {dt.datetime.now():%Y-%m-%d %H:%M}",
        "",
        "| Scenario | Retailer | Result | Outcome | Turns | Median turn latency | Agent cost | Simulator cost |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for r in results:
        turns = sum(1 for t in r["transcript"] if t["speaker"] == "retailer")
        lines.append(f"| {r['scenario_id']} {r['title']} | {r['retailer']} | {'PASS' if r['passed'] else 'FAIL'} | "
                     f"{r['outcome']} | {turns} | {r['median_turn_latency_ms']} ms | {r['agent_cost']} | "
                     f"{r['simulator_cost']} |")
    for r in results:
        lines += ["", f"## {r['scenario_id']}: {r['title']} ({'PASS' if r['passed'] else 'FAIL'})", ""]
        if r["surprise"]:
            lines.append(f"Covers live-test scenario: *{r['surprise']}*")
            lines.append("")
        for c in r["checks"]:
            lines.append(f"- {'✅' if c['passed'] else '❌'} {c['check']}: {c['detail']}")
        lines += ["", "Transcript:", ""]
        for t in r["transcript"]:
            tag = "Agent" if t["speaker"] == "agent" else "Retailer"
            conf = f" _(ASR {t['asr_confidence']:.2f})_" if t.get("asr_confidence") is not None else ""
            lines.append(f"> **{tag}:** {t['text']}{conf}  ")
        tools = ", ".join(f"{t['name']}{'' if t['ok'] else ' (refused)'}" for t in r["tool_calls"])
        lines += ["", f"Tools: {tools}"]
        if r["order"]:
            lines.append(f"Order: `{r['order']['order_id']}` Rs {r['order']['order_value_inr']:,} "
                         f"status {r['order']['status']}")
    path = out_dir / "report.md"
    path.write_text("\n".join(lines) + "\n")
    return path


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--only", help="Comma-separated scenario ids, e.g. CS03,CS07")
    ap.add_argument("--list", action="store_true", help="List scenarios and exit")
    args = ap.parse_args(argv)

    if args.list:
        for s in SCENARIOS:
            print(f"{s.scenario_id:6} {s.title:38} {s.retailer_id}  {s.surprise or ''}")
        return 0

    base = load_settings()
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    out_dir = ROOT / "outputs" / "scenario_runs" / stamp
    settings = dataclasses.replace(base, db_path=out_dir / "sim_ops.sqlite3", outputs_dir=out_dir)
    services = build_services(settings)
    print(f"Agent: {settings.agent_provider} / {settings.agent_model}; retailer simulator: {settings.simulator_model}")

    wanted = {x.strip().upper() for x in args.only.split(",")} if args.only else None
    specs = [s for s in SCENARIOS if not wanted or s.scenario_id in wanted]
    results = []
    for spec in specs:
        print(f"-> {spec.scenario_id} {spec.title} ...", end=" ", flush=True)
        try:
            # Offline test runs can wait out busy models longer than a live call would.
            res = run_one(spec, services, make_llm(settings, "agent", patience_s=180),
                          make_llm(settings, "simulator", patience_s=180))
        except AgentUnavailable as e:
            print(f"\n{e}")
            return 2
        results.append(res)
        print("PASS" if res["passed"] else "FAIL",
              f"({res['wall_seconds']}s, agent {res['agent_cost']}, simulator {res['simulator_cost']})")
    report = write_report(results, out_dir, settings.agent_model)
    print(f"\n{sum(r['passed'] for r in results)}/{len(results)} passed. Report: {report}")
    return 0 if all(r["passed"] for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
