"""HTTP API and web console for the AI telecalling prototype.

Run:  uvicorn app.server:app --reload    (then open http://127.0.0.1:8000)
API docs: http://127.0.0.1:8000/docs
"""
from __future__ import annotations

import datetime as dt
import os
import threading
from dataclasses import asdict
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .agent.language import LOCALES
from .agent.session import AgentUnavailable, CallSession
from .config import ROOT
from .services import build_services
from .speech import SarvamSpeech, SpeechError, tts_supported

services = build_services()


def _build_speech() -> SarvamSpeech | None:
    st = services.settings
    key = os.environ.get("SARVAM_API_KEY", "").strip()
    if st.speech_provider != "sarvam" or not key:
        return None
    # Brand and product names help the recogniser (Saaras v4 key terms: up to 50, 64 chars each).
    terms: list[str] = ["Marico"]
    for p in services.store.products.values():
        for t in (p.brand, p.name):
            if t and t not in terms and len(t) <= 64:
                terms.append(t)
    return SarvamSpeech(api_key=key, stt_model=st.sarvam_stt_model, stt_mode=st.sarvam_stt_mode,
                        tts_model=st.sarvam_tts_model, speaker=st.sarvam_speaker, pace=st.sarvam_pace,
                        keyterms=terms[:50])


speech = _build_speech()
sessions: dict[str, CallSession] = {}
_sessions_lock = threading.Lock()

app = FastAPI(
    title="Marico GT AI Telecalling Agent (prototype)",
    description="Voice sales agent for General Trade retailers: call planning, conversation, order capture and "
                "distributor OMS integration. All data is synthetic.",
    version="1.0",
)
WEB = ROOT / "web"
app.mount("/static", StaticFiles(directory=str(WEB)), name="static")


@app.middleware("http")
async def _always_fresh_console(request: Request, call_next):
    """Make the browser check for a newer page, stylesheet and script on every load (a 304 if unchanged),
    so an edited console is never shown with a cached, older stylesheet or script."""
    response = await call_next(request)
    if request.url.path == "/" or request.url.path.startswith("/static/"):
        response.headers["Cache-Control"] = "no-cache"
    return response


class StartCall(BaseModel):
    retailer_id: str
    local_time: str | None = None  # HH:MM, optional; defaults to now
    channel: Literal["voice", "text"] = "voice"  # phone call, or typed chat (WhatsApp-style)


class Say(BaseModel):
    text: str
    asr_confidence: float | None = None


def _credentials_status() -> dict[str, Any]:
    if services.settings.agent_provider == "sarvam":
        if os.environ.get("SARVAM_API_KEY"):
            return {"configured": True, "source": "SARVAM_API_KEY"}
        return {"configured": False, "source": None,
                "help": "Add SARVAM_API_KEY to the .env file and restart the server."}
    if services.settings.agent_provider == "gemini":
        if os.environ.get("GEMINI_API_KEY"):
            return {"configured": True, "source": "GEMINI_API_KEY"}
        return {"configured": False, "source": None,
                "help": "Add GEMINI_API_KEY to the .env file and restart the server."}
    if os.environ.get("ANTHROPIC_API_KEY"):
        return {"configured": True, "source": "ANTHROPIC_API_KEY"}
    if os.environ.get("ANTHROPIC_AUTH_TOKEN"):
        return {"configured": True, "source": "ANTHROPIC_AUTH_TOKEN"}
    profile_dir = Path.home() / ".config" / "anthropic"
    if profile_dir.exists():
        return {"configured": True, "source": "ant auth login profile (unverified)"}
    return {"configured": False, "source": None,
            "help": "Run `ant auth login` (or set ANTHROPIC_API_KEY) and restart the server."}


def _session(call_id: str) -> CallSession:
    s = sessions.get(call_id)
    if s is None:
        raise HTTPException(404, f"Unknown call {call_id}")
    return s


def _agent_error(e: AgentUnavailable) -> JSONResponse:
    return JSONResponse(status_code=503, content={"error": "agent_unavailable", "message": str(e)})


# ------------------------------------------------------------------- pages
@app.get("/", include_in_schema=False)
def index() -> HTMLResponse:
    # Version the asset URLs by file time, so a browser holding an older copy fetches the new one.
    html = (WEB / "index.html").read_text(encoding="utf-8")
    for name in ("styles.css", "app.js"):
        html = html.replace(f'/static/{name}"', f'/static/{name}?v={int((WEB / name).stat().st_mtime)}"')
    return HTMLResponse(html, headers={"Cache-Control": "no-cache"})


# ------------------------------------------------------------------ status
@app.get("/api/health")
def health() -> dict[str, Any]:
    st = services.settings
    return {
        "ok": True,
        "as_of_date": services.store.as_of.isoformat(),
        "agent_provider": st.agent_provider,
        "agent_model": st.agent_model,
        "agent_effort": st.agent_effort,
        "speech": {
            "provider": "sarvam" if speech else "browser",
            "tts_locales": sorted({loc for loc in LOCALES.values() if tts_supported(loc)}) if speech else [],
            "voice": f"{st.sarvam_tts_model} / {st.sarvam_speaker}" if speech else None,
            "stt": f"{st.sarvam_stt_model} ({st.sarvam_stt_mode})" if speech else None,
        },
        "persona": st.persona_name,
        "credentials": _credentials_status(),
        "data": {"retailers": len(services.store.retailers), "products": len(services.store.products),
                 "source": str(services.store.source_path.name)},
    }


# ------------------------------------------------------------------ speech
class TTSBody(BaseModel):
    text: str
    locale: str


def _speech_http_error(e: SpeechError) -> HTTPException:
    return HTTPException(e.status if 400 <= e.status < 600 else 502, str(e))


@app.post("/api/speech/tts", tags=["speech"])
def speech_tts(body: TTSBody) -> Response:
    """Agent text -> WAV audio (Sarvam Bulbul)."""
    if speech is None:
        raise HTTPException(503, "Sarvam speech is not configured (set SARVAM_API_KEY in .env).")
    if not body.text.strip():
        raise HTTPException(400, "Empty text.")
    try:
        audio = speech.synthesize(body.text, body.locale)
    except SpeechError as e:
        raise _speech_http_error(e) from e
    return Response(content=audio, media_type="audio/wav")


@app.post("/api/speech/stt", tags=["speech"])
async def speech_stt(request: Request, lang: str | None = None) -> dict[str, Any]:
    """Retailer audio (request body, e.g. audio/webm from the browser) -> text (Sarvam Saaras).

    `lang` is a locale such as hi-IN, or "unknown"/omitted to auto-detect.
    """
    if speech is None:
        raise HTTPException(503, "Sarvam speech is not configured (set SARVAM_API_KEY in .env).")
    audio = await request.body()
    if not audio:
        raise HTTPException(400, "No audio received.")
    if len(audio) > 5_000_000:
        raise HTTPException(413, "Audio too long (keep each turn under 30 seconds).")
    content_type = request.headers.get("content-type", "audio/webm")
    try:
        return await run_in_threadpool(speech.transcribe, audio, content_type, lang)
    except SpeechError as e:
        raise _speech_http_error(e) from e


# --------------------------------------------------------------- reference
@app.get("/api/retailers")
def retailers() -> list[dict[str, Any]]:
    plan = {c["retailer_id"]: c for grp in ("calls", "not_due", "suppressed", "representative_callbacks")
            for c in services.planner.build_plan()[grp]}
    out = []
    for r in services.store.retailers.values():
        p = services.store.preferences[r.retailer_id]
        c = plan.get(r.retailer_id, {})
        out.append({**asdict(r), "window": p.window_label, "do_not_call": services.planner.is_suppressed(r.retailer_id)[0],
                    "plan_decision": c.get("decision"), "priority_rank": c.get("priority_rank"),
                    "typical_order_value_inr": p.typical_order_value_inr})
    return out


@app.get("/api/retailers/{retailer_id}")
def retailer_detail(retailer_id: str) -> dict[str, Any]:
    st = services.store
    if retailer_id not in st.retailers:
        raise HTTPException(404, "Unknown retailer")
    r, p = st.retailers[retailer_id], st.preferences[retailer_id]
    briefing = services.recommender.briefing(retailer_id, services.inventory.stock,
                                             services.settings.max_replenishment_prompts)
    return {
        "retailer": asdict(r),
        "preferences": {**asdict(p), "window": p.window_label, "window_start": str(p.window_start),
                        "window_end": str(p.window_end)},
        "plan": asdict(services.planner.assess(retailer_id)),
        "briefing": briefing,
        "replenishment_detail": [asdict(l) for l in services.recommender.replenishment(retailer_id, services.inventory.stock)],
        "orders": services.ops.list_orders(retailer_id),
        "tasks": services.ops.list_tasks(retailer_id=retailer_id),
    }


@app.get("/api/products")
def products() -> list[dict[str, Any]]:
    return [asdict(p) for p in services.store.products.values()]


@app.get("/api/stock/{distributor_id}")
def stock(distributor_id: str) -> list[dict[str, Any]]:
    return [{**v.as_dict(), "product": services.store.products[k].display}
            for k, v in services.inventory.stock_map(distributor_id).items()]


@app.get("/api/plan")
def plan() -> dict[str, Any]:
    return services.planner.build_plan()


@app.get("/api/data-quality")
def data_quality() -> list[dict[str, str]]:
    return services.store.quality_report()


@app.get("/api/scenarios")
def scenarios() -> list[dict[str, Any]]:
    from sim.scenarios import scenario_catalogue
    return scenario_catalogue(services.store)




@app.get("/api/catalog/search")
def catalog_search(q: str) -> dict[str, Any]:
    return services.catalog.search(q)


# -------------------------------------------------------------------- calls
@app.post("/api/calls")
def start_call(body: StartCall):
    if body.retailer_id not in services.store.retailers:
        raise HTTPException(404, "Unknown retailer")
    suppressed, why = services.planner.is_suppressed(body.retailer_id)
    if suppressed:
        raise HTTPException(403, f"Call blocked: {why}")
    now = dt.datetime.now()
    local = now
    if body.local_time:
        hh, mm = body.local_time.split(":")
        local = now.replace(hour=int(hh), minute=int(mm), second=0, microsecond=0)
    session = CallSession(services, body.retailer_id, local_time=local, channel=body.channel)
    pref = services.store.preferences[body.retailer_id]
    outside = not (pref.window_start <= local.time() <= pref.window_end)
    try:
        result = session.start()
    except AgentUnavailable as e:
        return _agent_error(e)
    with _sessions_lock:
        sessions[session.call_id] = session
    result["outside_preferred_window"] = outside
    result["preferred_window"] = pref.window_label
    return result


@app.post("/api/calls/{call_id}/say")
def say(call_id: str, body: Say):
    s = _session(call_id)
    try:
        return s.say(body.text, body.asr_confidence)
    except AgentUnavailable as e:
        return _agent_error(e)


@app.post("/api/calls/{call_id}/hangup")
def hangup(call_id: str) -> dict[str, Any]:
    return _session(call_id).hang_up("retailer")


@app.get("/api/calls/{call_id}")
def call_state(call_id: str) -> dict[str, Any]:
    return _session(call_id).snapshot()


# --------------------------------------------------------------- back office
@app.get("/api/backoffice")
def backoffice() -> dict[str, Any]:
    ops = services.ops
    return {
        "orders": ops.list_orders(),
        "callbacks": ops.list_tasks("callback"),
        "complaints": ops.list_tasks("complaint"),
        "escalations": ops.list_tasks("escalation"),
        "do_not_call": ops.list_tasks("dnc"),
        "insights": ops.list_tasks("insight"),
        "calls": [{k: c.get(k) for k in ("call_id", "channel", "retailer_id", "retailer_name", "started_at", "ended_at", "outcome",
                                          "outcome_summary", "order_id", "language_start", "language_end", "turns",
                                          "usage")}
                  for c in ops.list_calls()],
    }


@app.get("/api/backoffice/calls/{call_id}")
def backoffice_call(call_id: str) -> dict[str, Any]:
    c = services.ops.get_call(call_id)
    if c is None:
        raise HTTPException(404, "Unknown call")
    return c


@app.post("/api/admin/reset")
def reset() -> dict[str, Any]:
    """Clear orders, reservations and tasks (restores snapshot stock). Demo helper."""
    services.ops.reset()
    with _sessions_lock:
        sessions.clear()
    return {"ok": True}


# ------------------------------------------------------ distributor OMS (mock)
@app.post("/api/oms/v1/orders", tags=["distributor OMS (mock)"])
def oms_intake(order: dict[str, Any]):
    """Mock distributor order intake: validates arithmetic and confirmation, idempotent on order_id."""
    ack = services.oms.submit(order)
    return JSONResponse(status_code=200 if ack.get("accepted") else 422, content=ack)
