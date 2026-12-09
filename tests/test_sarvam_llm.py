"""Sarvam chat adapter, without network calls: a scripted HTTP transport stands in for the API."""
import json

import httpx
import pytest

from app.agent import sarvam_llm
from app.agent.errors import AgentUnavailable, ModelCallFailed
from app.agent.sarvam_llm import SarvamMessages
from app.agent.session import CallSession
from app.agent.tools import TOOLS
from app.config import resolve_agent_provider


def chat(content=None, *calls, finish=None, prompt=1000, cached=600, completion=30):
    tool_calls = [{"id": cid, "type": "function", "function": {"name": name, "arguments": args}}
                  for name, args, cid in calls] or None
    return {"id": "chatcmpl-1", "object": "chat.completion", "model": "sarvam-105b",
            "choices": [{"index": 0, "finish_reason": finish or ("tool_calls" if tool_calls else "stop"),
                         "message": {"role": "assistant", "content": content, "tool_calls": tool_calls,
                                     "reasoning_content": "thinking..."}}],
            "usage": {"prompt_tokens": prompt, "completion_tokens": completion,
                      "prompt_tokens_details": {"cached_tokens": cached},
                      "completion_tokens_details": {"reasoning_tokens": 10}}}


def call(name, args, cid):
    return name, json.dumps(args, ensure_ascii=False), cid


def error(code, msg="busy", headers=None):
    return httpx.Response(code, json={"error": {"message": msg, "code": "x"}}, headers=headers or {})


class Script:
    def __init__(self, replies):
        self.replies = list(replies)
        self.requests = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append({"headers": dict(request.headers), "body": json.loads(request.content)})
        nxt = self.replies.pop(0)
        return nxt if isinstance(nxt, httpx.Response) else httpx.Response(200, json=nxt)


def sarvam(replies, models=("sarvam-105b", "sarvam-105b-conversations"), patience=5.0):
    sarvam_llm._COOLDOWN_UNTIL.clear()
    script = Script(replies)
    llm = SarvamMessages(api_key="test-key", models=list(models), reasoning_effort="low", patience_s=patience,
                         client=httpx.Client(transport=httpx.MockTransport(script)))
    return llm, script


def test_sarvam_runs_a_full_call_through_the_real_session(services):
    llm, script = sarvam([
        chat("नमस्ते! मैं आशा, Marico की AI सेल्स असिस्टेंट। क्या मेरी बात Anand Stores से हो रही है?"),
        chat(None, call("confirm_identity", {"status": "confirmed", "speaker_note": "owner"}, "c1")),
        chat(" ", call("set_order_item", {"sku_id": "P001", "quantity_units": 15, "unit_basis": "selling_units",
                                          "quantity_as_spoken": "15", "source": "retailer_request",
                                          "large_quantity_reconfirmed": False}, "c2"),
             call("get_order_summary", {}, "c3"), call("get_order_summary", {}, "c3b")),
        chat("Parachute 500 ml के 15 पीस, कुल ₹2,640। कन्फर्म कर दूँ?"),
        chat(None, call("place_order", {"retailer_confirmation_words": "हाँ"}, "c4"),
             call("end_call", {"outcome": "order_placed", "summary": "P001 x15"}, "c5")),
        chat("धन्यवाद जी!"),
    ])
    s = CallSession(services, "R039", llm=llm)
    s.start()
    s.say("हाँ जी, बोलिए")
    s.say("500 ml के 15")
    end = s.say("हाँ")
    assert end["ended"] and s.draft.placed_order["order_value_inr"] == 15 * 176

    first, last = script.requests[0], script.requests[-1]
    assert first["headers"]["api-subscription-key"] == "test-key"
    body = first["body"]
    # Tools are declared from the same JSON schemas Claude uses, in the OpenAI function format.
    assert [t["function"]["name"] for t in body["tools"]] == [t["name"] for t in TOOLS]
    assert body["tools"][0]["function"]["parameters"] == TOOLS[0]["input_schema"]
    assert body["model"] == "sarvam-105b" and body["reasoning_effort"] == "low"
    # One system message (static prompt + call context) comes first.
    assert body["messages"][0]["role"] == "system" and "Asha" in body["messages"][0]["content"]
    assert sum(m["role"] == "system" for m in body["messages"]) == 1
    msgs = last["body"]["messages"]
    # The model's tool calls go back with JSON-string arguments; results follow as tool messages with the same id.
    calls = [c for m in msgs if m["role"] == "assistant" for c in m.get("tool_calls") or []]
    assert {c["id"] for c in calls} >= {"c1", "c2", "c3", "c4", "c5"}
    assert json.loads(next(c for c in calls if c["id"] == "c2")["function"]["arguments"])["sku_id"] == "P001"
    tool_ids = [m["tool_call_id"] for m in msgs if m["role"] == "tool"]
    assert tool_ids[:3] == ["c1", "c2", "c3"]
    for i, m in enumerate(msgs):  # every tool message follows its assistant call or another tool message
        if m["role"] == "tool":
            assert msgs[i - 1]["role"] in ("tool", "assistant")
    # Reasoning traces are not spoken or sent back.
    assert not any("thinking..." in (m.get("content") or "") for m in msgs)
    assert s.usage["cache_read_input_tokens"] == 600 * len(script.requests)
    assert s.usage["input_tokens"] == 400 * len(script.requests)


def test_overloaded_model_falls_back_to_the_next(services):
    llm, script = sarvam([chat("नमस्ते जी! मैं आशा, Marico की AI सेल्स असिस्टेंट बोल रही हूँ।"),
                          error(503), chat("जी, बोलिए।")])
    s = CallSession(services, "R039", llm=llm)
    s.start()
    out = s.say("हाँ जी")
    assert out["agent_text"] == "जी, बोलिए।"
    assert llm.served_by == ["sarvam-105b", "sarvam-105b-conversations"]
    sent = script.requests[-1]["body"]
    # The voice variant does not reason, so no effort is sent to it.
    assert sent["model"] == "sarvam-105b-conversations" and "reasoning_effort" not in sent


def test_all_models_busy_hands_over_to_a_person(services):
    llm, _ = sarvam([chat("नमस्ते जी! मैं आशा, Marico की AI सेल्स असिस्टेंट बोल रही हूँ।")] + [error(503)] * 50,
                    patience=0.5)
    s = CallSession(services, "R039", llm=llm)
    s.start()
    out = s.say("हाँ जी")
    assert out["ended"] and out["outcome"] == "escalated_to_human"
    assert any(e.name == "model_unavailable" for e in s.events)


@pytest.mark.parametrize("code,words", [(403, "API key"), (401, "API key"), (402, "credits")])
def test_bad_key_or_no_credits_is_agent_unavailable(code, words):
    llm, _ = sarvam([error(code, "nope")])
    with pytest.raises(AgentUnavailable, match=words):
        llm.create(model="sarvam-105b", max_tokens=100, messages=[{"role": "user", "content": "hi"}])


def test_rate_limit_is_waited_out_on_the_same_model():
    llm, script = sarvam([error(429, "Rate limit exceeded", {"retry-after": "0"}), chat("ok")])
    msg = llm.create(model="sarvam-105b", max_tokens=100, messages=[{"role": "user", "content": "hi"}])
    assert msg.content[0].text == "ok"
    assert [r["body"]["model"] for r in script.requests] == ["sarvam-105b", "sarvam-105b"]


def test_content_filter_maps_to_refusal():
    llm, _ = sarvam([chat("", finish="content_filter")])
    msg = llm.create(model="sarvam-105b", max_tokens=100, messages=[{"role": "user", "content": "hi"}])
    assert msg.stop_reason == "refusal" and msg.content == []


def test_unreadable_tool_arguments_are_asked_again_then_fail():
    bad = chat(None, ("check", "{not json", "c1"))
    llm, script = sarvam([bad, chat(None, call("get_order_summary", {}, "c2"))])
    msg = llm.create(model="sarvam-105b", max_tokens=100, messages=[{"role": "user", "content": "hi"}])
    assert msg.stop_reason == "tool_use" and msg.content[0].input == {} and len(script.requests) == 2
    llm, _ = sarvam([bad, bad, bad])
    with pytest.raises(ModelCallFailed):
        llm.create(model="sarvam-105b", max_tokens=100, messages=[{"role": "user", "content": "hi"}])


def test_bad_request_on_every_model_fails_fast():
    llm, script = sarvam([error(400, "bad field"), error(400, "bad field")], patience=30)
    with pytest.raises(ModelCallFailed, match="bad field"):
        llm.create(model="sarvam-105b", max_tokens=100, messages=[{"role": "user", "content": "hi"}])
    assert len(script.requests) == 2


def test_consecutive_user_turns_are_merged():
    llm, script = sarvam([chat("ok")])
    llm.create(model="sarvam-105b", max_tokens=100, system=[{"type": "text", "text": "sys"}], messages=[
        {"role": "user", "content": "one"},
        {"role": "user", "content": [{"type": "text", "text": "two"}]}])
    msgs = script.requests[0]["body"]["messages"]
    assert [m["role"] for m in msgs] == ["system", "user"] and msgs[1]["content"] == "one\n\ntwo"


def test_provider_resolution_prefers_sarvam(monkeypatch):
    for k in ("AGENT_PROVIDER", "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "GEMINI_API_KEY", "SARVAM_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("SARVAM_API_KEY", "k")
    monkeypatch.setenv("GEMINI_API_KEY", "g")
    assert resolve_agent_provider() == "sarvam"
    monkeypatch.setenv("AGENT_PROVIDER", "gemini")
    assert resolve_agent_provider() == "gemini"
