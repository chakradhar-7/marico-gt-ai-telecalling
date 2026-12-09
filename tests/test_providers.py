"""Gemini adapter, Sarvam speech endpoints and .env loading, without network calls."""
import json
import os

import pytest
from fastapi.testclient import TestClient
from google.genai import errors, types

from app.agent import gemini_llm
from app.agent.errors import AgentUnavailable, ModelCallFailed
from app.agent.gemini_llm import SKIP_SIGNATURE, GeminiMessages
from app.agent.session import CallSession
from app.agent.tools import TOOLS
from app.config import load_env_file


# ------------------------------------------------------------- fake Gemini
def _resp(*parts, finish="STOP", block_reason=None):
    content = types.Content(role="model", parts=list(parts))
    return types.GenerateContentResponse(
        candidates=[types.Candidate(content=content, finish_reason=finish)] if parts or finish != "STOP" else [],
        prompt_feedback=types.GenerateContentResponsePromptFeedback(block_reason=block_reason) if block_reason else None,
        usage_metadata=types.GenerateContentResponseUsageMetadata(prompt_token_count=1000, candidates_token_count=20,
                                                                 thoughts_token_count=10, cached_content_token_count=600))


def text(t, sig=b"sig-text"):
    return types.Part(text=t, thought_signature=sig)


def call(name, args, cid, sig=b"sig-call"):
    return types.Part(function_call=types.FunctionCall(id=cid, name=name, args=args), thought_signature=sig)


class FakeModels:
    def __init__(self, script):
        self.script = list(script)
        self.requests = []

    def generate_content(self, model, contents, config):
        self.requests.append({"model": model, "contents": contents, "config": config})
        nxt = self.script.pop(0)
        if isinstance(nxt, Exception):
            raise nxt
        return nxt


class FakeClient:
    def __init__(self, script):
        self.models = FakeModels(script)


def gemini(script, models=("gemini-a", "gemini-b"), patience=5.0):
    gemini_llm._COOLDOWN_UNTIL.clear()
    return GeminiMessages(api_key="x", models=list(models), patience_s=patience, client=FakeClient(script))


def api_error(code, msg="busy"):
    return errors.ServerError(code, {"error": {"code": code, "message": msg, "status": "X"}}) if code >= 500 else \
        errors.ClientError(code, {"error": {"code": code, "message": msg, "status": "X"}})


def test_gemini_runs_a_full_call_through_the_real_session(services):
    llm = gemini([
        _resp(text("नमस्ते! मैं आशा, Marico की AI सेल्स असिस्टेंट। क्या मेरी बात Anand Stores से हो रही है?")),
        _resp(call("confirm_identity", {"status": "confirmed", "speaker_note": "owner"}, "c1")),
        _resp(call("set_order_item", {"sku_id": "P001", "quantity_units": 15, "unit_basis": "selling_units",
                                      "quantity_as_spoken": "15", "source": "retailer_request",
                                      "large_quantity_reconfirmed": False}, "c2"),
              call("get_order_summary", {}, "c3"), call("get_order_summary", {}, "c3b")),
        _resp(text("Parachute 500 ml के 15 पीस, कुल ₹2,640। कन्फर्म कर दूँ?")),
        _resp(call("place_order", {"retailer_confirmation_words": "हाँ"}, "c4"),
              call("end_call", {"outcome": "order_placed", "summary": "P001 x15"}, "c5")),
        _resp(text("धन्यवाद जी!")),
    ])
    s = CallSession(services, "R039", llm=llm)
    s.start()
    s.say("हाँ जी, बोलिए")
    s.say("500 ml के 15")
    end = s.say("हाँ")
    assert end["ended"] and s.draft.placed_order["order_value_inr"] == 15 * 176

    reqs = llm.client.models.requests
    # Tools are declared from the same JSON schemas Claude uses.
    decls = reqs[0]["config"].tools[0].function_declarations
    assert [d.name for d in decls] == [t["name"] for t in TOOLS]
    # The system prompt (static + per-call context) is sent as the system instruction.
    assert "Asha" in reqs[0]["config"].system_instruction
    # Thought signatures from the model's own turns are sent back untouched.
    later = reqs[-1]["contents"]
    sigs = [p.thought_signature for c in later if c.role == "model" for p in c.parts]
    assert b"sig-call" in sigs and SKIP_SIGNATURE not in sigs
    # Tool results go back as function responses with the matching id and name.
    fr = [p.function_response for c in later if c.role == "user" for p in c.parts if p.function_response]
    assert {(f.id, f.name) for f in fr} >= {("c1", "confirm_identity"), ("c2", "set_order_item")}
    assert isinstance(fr[0].response, dict)
    # Turns alternate (Gemini rejects two user turns in a row).
    roles = [c.role for c in later]
    assert all(a != b for a, b in zip(roles, roles[1:]))
    assert s.usage["cache_read_input_tokens"] > 0


def test_busy_model_falls_back_and_marks_foreign_history(services):
    llm = gemini([
        _resp(text("Namaste!")),
        api_error(503),               # gemini-a busy on the next turn
        _resp(text("Ji, boliye.")),   # gemini-b answers
    ])
    s = CallSession(services, "R039", llm=llm)
    s.start()
    out = s.say("Haan ji")
    assert out["agent_text"] == "Ji, boliye." and llm.served_by == ["gemini-a", "gemini-b"]
    sent_to_b = llm.client.models.requests[-1]
    assert sent_to_b["model"] == "gemini-b"
    # gemini-a's text turn is rebuilt without its signature for gemini-b.
    model_parts = [p for c in sent_to_b["contents"] if c.role == "model" for p in c.parts]
    assert model_parts and all(p.thought_signature in (None, SKIP_SIGNATURE) for p in model_parts)


def test_all_models_busy_hands_over_to_a_person(services):
    llm = gemini([_resp(text("Namaste!"))] + [api_error(503)] * 50, patience=0.5)
    s = CallSession(services, "R039", llm=llm)
    s.start()
    out = s.say("Haan ji")
    assert out["ended"] and out["outcome"] == "escalated_to_human"
    assert any(e.name == "model_unavailable" for e in s.events)


def test_bad_key_is_agent_unavailable():
    llm = gemini([api_error(400, "API key not valid. Please pass a valid API key.")])
    with pytest.raises(AgentUnavailable):
        llm.create(model="gemini-a", system=[{"type": "text", "text": "x"}], messages=[{"role": "user", "content": "hi"}])


def test_safety_block_maps_to_refusal():
    llm = gemini([_resp(finish="SAFETY")])
    msg = llm.create(model="gemini-a", messages=[{"role": "user", "content": "hi"}])
    assert msg.stop_reason == "refusal" and msg.content == []


def test_unexpected_client_error_is_model_call_failed():
    llm = gemini([api_error(400, "Invalid argument")])
    with pytest.raises(ModelCallFailed):
        llm.create(model="gemini-a", messages=[{"role": "user", "content": "hi"}])


# ------------------------------------------------------------- .env loading
def test_env_file_does_not_override_shell(tmp_path, monkeypatch):
    f = tmp_path / ".env"
    f.write_text("# comment\nFOO_TEST_KEY=from-file\nBAR_TEST_KEY='quoted'\nEMPTY_TEST_KEY=\n")
    monkeypatch.setenv("FOO_TEST_KEY", "from-shell")
    monkeypatch.delenv("BAR_TEST_KEY", raising=False)
    monkeypatch.delenv("EMPTY_TEST_KEY", raising=False)
    load_env_file(f)
    assert os.environ["FOO_TEST_KEY"] == "from-shell"
    assert os.environ["BAR_TEST_KEY"] == "quoted"
    assert "EMPTY_TEST_KEY" not in os.environ


# --------------------------------------------------------- speech endpoints
class FakeSpeech:
    def __init__(self):
        self.calls = []

    def synthesize(self, text, locale):
        self.calls.append(("tts", text, locale))
        return b"RIFF....WAVEfake"

    def transcribe(self, audio, content_type, lang):
        self.calls.append(("stt", len(audio), content_type, lang))
        return {"transcript": "हाँ जी", "language_code": "hi-IN", "language_probability": 1.0, "request_id": "r"}


def test_speech_endpoints_proxy_to_sarvam(monkeypatch):
    import app.server as server
    fake = FakeSpeech()
    monkeypatch.setattr(server, "speech", fake)
    c = TestClient(server.app)
    r = c.post("/api/speech/tts", json={"text": "नमस्ते", "locale": "hi-IN"})
    assert r.status_code == 200 and r.headers["content-type"] == "audio/wav" and r.content.startswith(b"RIFF")
    r = c.post("/api/speech/stt?lang=unknown", content=b"\x1a\x45\xdf\xa3webm", headers={"Content-Type": "audio/webm"})
    assert r.status_code == 200 and r.json()["transcript"] == "हाँ जी"
    assert fake.calls[-1] == ("stt", 8, "audio/webm", "unknown")
    assert c.post("/api/speech/stt", content=b"").status_code == 400


def test_speech_endpoints_report_when_not_configured(monkeypatch):
    import app.server as server
    monkeypatch.setattr(server, "speech", None)
    c = TestClient(server.app)
    assert c.post("/api/speech/tts", json={"text": "x", "locale": "hi-IN"}).status_code == 503
    assert c.get("/api/health").json()["speech"]["provider"] == "browser"


def test_daily_quota_429_cools_the_model_down_for_the_retry_delay():
    quota = errors.ClientError(429, {"error": {"code": 429, "message": "quota", "status": "RESOURCE_EXHAUSTED",
                                               "details": [{"retryDelay": "50556s"}]}})
    llm = gemini([quota, _resp(text("ok"))])
    llm.create(model="gemini-a", messages=[{"role": "user", "content": "hi"}])
    import time
    assert gemini_llm._COOLDOWN_UNTIL["gemini-a"] > time.time() + 50000
    assert llm.served_by == ["gemini-b"]
