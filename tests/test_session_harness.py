"""The agent loop, driven by a scripted fake model (no API calls).

Verifies tool dispatch, the identity gate, append-only history (each request's
messages extend the previous request's), the request shape (cache breakpoint,
fallbacks), refusal handling and an end-to-end order.
"""
import itertools

import anthropic
import httpx
from anthropic.types.beta import BetaMessage

from app.agent.session import CallSession, echoable_content, fallback_params

_ids = itertools.count(1)


def msg(*blocks, stop="end_turn"):
    content = []
    for b in blocks:
        if isinstance(b, str):
            content.append({"type": "text", "text": b})
        else:
            name, args = b
            content.append({"type": "tool_use", "id": f"tu_{next(_ids)}", "name": name, "input": args})
    return BetaMessage.model_validate({
        "id": f"msg_{next(_ids)}", "type": "message", "role": "assistant", "model": "claude-opus-5-5",
        "content": [{"type": "thinking", "thinking": "", "signature": "sig"}] + content,
        "stop_reason": "tool_use" if any(not isinstance(b, str) for b in blocks) else stop,
        "stop_sequence": None,
        "usage": {"input_tokens": 100, "output_tokens": 20, "cache_read_input_tokens": 900,
                  "cache_creation_input_tokens": 0},
    })


def _plain(messages):
    out = []
    for m in messages:
        c = m["content"]
        if isinstance(c, list):
            c = [b.model_dump() if hasattr(b, "model_dump") else b for b in c]
        out.append({"role": m["role"], "content": c})
    return out


class FakeLLM:
    def __init__(self, script):
        self.script = list(script)
        self.requests = []

    def create(self, **kwargs):
        self.requests.append({**kwargs, "messages": _plain(kwargs["messages"])})
        nxt = self.script.pop(0)
        if isinstance(nxt, Exception):
            raise nxt
        return nxt


def item(sku, qty):
    return ("set_order_item", {"sku_id": sku, "quantity_units": qty, "unit_basis": "selling_units",
                               "quantity_as_spoken": str(qty), "source": "retailer_request",
                               "large_quantity_reconfirmed": False})


def test_full_order_call(services):
    fake = FakeLLM([
        msg("नमस्ते! मैं आशा, Marico की AI सेल्स असिस्टेंट। क्या मेरी बात Anand Stores से हो रही है?"),
        msg(("confirm_identity", {"status": "confirmed", "speaker_note": "owner"})),
        msg("धन्यवाद जी। पिछली बार Parachute 500 ml के 2 पीस लिए थे, इस बार कितने भेजूँ?"),
        msg(item("P001", 15), item("P002", 10)),
        msg("जी, नोट कर लिया। और कुछ?"),
        msg(("get_order_summary", {}), ("get_order_summary", {})),  # 1st: cross-sell reminder
        msg("Parachute 500 ml 15 पीस और 200 ml 10 पीस, कुल ₹3,480। कन्फर्म कर दूँ?"),
        msg(("place_order", {"retailer_confirmation_words": "हाँ कन्फर्म कर दो"})),
        msg(("end_call", {"outcome": "order_placed", "summary": "Ordered Parachute 500 ml x15, 200 ml x10."})),
        msg("धन्यवाद जी, आपका ₹3,480 का ऑर्डर हो गया है। नमस्ते!"),
    ])
    s = CallSession(services, "R039", llm=fake)
    first = s.start()
    assert "Anand Stores" in first["agent_text"] and first["tts_locale"] == "hi-IN"
    s.say("हाँ जी, बोलिए")
    assert s.identity_status == "confirmed" and s.briefing is not None
    s.say("500 ml के 15 और 200 ml के 10 भेज दो")
    assert {l["sku_id"]: l["quantity_units"] for l in s.draft.cart()["lines"]} == {"P001": 15, "P002": 10}
    s.say("बस इतना ही")
    end = s.say("हाँ कन्फर्म कर दो")

    order = s.draft.placed_order
    assert order and order["order_value_inr"] == 15 * 176 + 10 * 84
    assert end["ended"] and end["outcome"] == "order_placed"
    assert services.ops.get_call(s.call_id)["order_id"] == order["order_id"]

    # Request shape: static system prompt carries the cache breakpoint; fallbacks opted in.
    req = fake.requests[0]
    assert req["system"][0]["cache_control"] == {"type": "ephemeral"}
    assert "cache_control" not in req["system"][1]
    assert req["cache_control"] == {"type": "ephemeral"}
    assert req["fallbacks"] == "default" and "server-side-fallback-2026-07-01" in req["betas"]
    assert all(t.get("strict") for t in req["tools"])
    context = req["system"][1]["text"]  # per-call context: no purchase data before verification
    for h in services.store.history_for("R039"):
        assert h.sku_id not in context
    assert "last_qty" not in context and "briefing" not in str(fake.requests[0]["messages"])

    # Append-only history: each request extends the previous one byte-for-byte.
    for prev, nxt in zip(fake.requests, fake.requests[1:]):
        assert nxt["messages"][: len(prev["messages"])] == prev["messages"]
        assert nxt["system"] == prev["system"] and nxt["tools"] == prev["tools"]


def test_wrong_person_gets_nothing(services):
    fake = FakeLLM([
        msg("नमस्ते! क्या मेरी बात National Stores से हो रही है?"),
        msg(("confirm_identity", {"status": "wrong_person", "speaker_note": "tailor shop"}),
            item("P001", 5)),  # a misbehaving model trying to order anyway
        msg(("end_call", {"outcome": "wrong_person", "summary": "Wrong number."})),
        msg("Maaf kijiye, galat number lag gaya. Dhanyavaad!"),
    ])
    s = CallSession(services, "R022", llm=fake)
    s.start()
    s.say("Nahi ji, yeh darzi ki dukaan hai, wrong number")
    assert s.identity_status == "wrong_person"
    assert s.briefing is None
    refused = [e for e in s.events if e.name == "set_order_item"]
    assert refused and refused[0].output["error"] == "IDENTITY_NOT_VERIFIED"
    assert s.ended and s.outcome == "wrong_person" and s.draft.placed_order is None


def test_refusal_escalates_and_speaks_fallback_line(services):
    refusal = BetaMessage.model_validate({
        "id": "msg_r", "type": "message", "role": "assistant", "model": "claude-opus-5-5", "content": [],
        "stop_reason": "refusal", "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 0},
    })
    s = CallSession(services, "R039", llm=FakeLLM([refusal]))
    out = s.start()
    assert "सेल्स" in out["agent_text"]
    assert s.records["escalations"]
    assert out["ended"] and out["outcome"] == "escalated_to_human"
    assert all(m["content"] for m in s.messages)  # no empty assistant turn left in history


def _connection_error():
    return anthropic.APIConnectionError(request=httpx.Request("POST", "https://api.anthropic.com/v1/messages"))


def test_api_failure_mid_call_hands_over_to_a_person(services):
    s = CallSession(services, "R039", llm=FakeLLM([msg("नमस्ते! क्या मेरी बात Anand Stores से हो रही है?"),
                                                   _connection_error()]))
    s.start()
    out = s.say("हाँ जी")
    assert out["ended"] and out["outcome"] == "escalated_to_human"
    assert s.records["escalations"] and "सेल्स" in out["agent_text"]


def test_api_failure_after_order_keeps_the_order_outcome(services):
    s = CallSession(services, "R039", llm=FakeLLM([
        msg("नमस्ते! क्या मेरी बात Anand Stores से हो रही है?"),
        msg(("confirm_identity", {"status": "confirmed", "speaker_note": "owner"}), item("P001", 5)),
        msg(("get_order_summary", {}), ("get_order_summary", {})),  # 1st: cross-sell reminder
        msg("Parachute 500 ml के 5 पीस, कुल ₹880। कन्फर्म कर दूँ?"),
        msg(("place_order", {"retailer_confirmation_words": "हाँ"}),
            ("end_call", {"outcome": "order_placed", "summary": "Parachute 500 ml x5."})),
        _connection_error(),  # the goodbye line fails
    ]))
    s.start()
    s.say("हाँ जी, 500 ml के 5 भेज दो")
    out = s.say("हाँ")
    assert out["ended"] and out["outcome"] == "order_placed"
    assert s.draft.placed_order is not None and not s.records["escalations"]


def test_low_confidence_turn_is_flagged_to_the_model(services):
    fake = FakeLLM([msg("Namaste!"), msg("Kya aapne pachaas kaha ya pandrah?")])
    s = CallSession(services, "R064", llm=fake)
    s.start()
    s.say("Parachute 500 ml pachaas piece", asr_confidence=0.41)
    last_user = fake.requests[-1]["messages"][-1]["content"]
    assert last_user.startswith("[ASR low confidence 0.41]")


def test_fallback_echo_rule():
    content = [
        {"type": "thinking", "thinking": "", "signature": "a"},
        {"type": "tool_use", "id": "x", "name": "check_stock", "input": {}},
        {"type": "fallback", "from": {"model": "a"}, "to": {"model": "b"}},
        {"type": "text", "text": "hello"},
    ]
    kept = [b["type"] for b in echoable_content(content)]
    assert kept == ["fallback", "text"]
    plain = [{"type": "text", "text": "x"}]
    assert echoable_content(plain) == plain


def test_fallback_params_only_for_models_that_have_one():
    assert fallback_params("claude-opus-5-5")["fallbacks"] == "default"
    assert fallback_params("claude-sonnet-5-5")["fallbacks"] == "default"
    assert fallback_params("claude-haiku-5-5") == {}


def test_opening_in_the_wrong_language_is_rewritten_before_it_is_spoken(services):
    # R046 prefers Gujarati; the model first answers in Hindi.
    fake = FakeLLM([msg("नमस्ते, मैं आशा, Marico की AI सेल्स असिस्टेंट बोल रही हूँ।"),
                    msg("નમસ્તે, હું આશા, Marico ની AI સેલ્સ આસિસ્ટન્ટ બોલું છું.")])
    s = CallSession(services, "R046", llm=fake)
    out = s.start()
    assert out["agent_text"].startswith("નમસ્તે") and out["language"] == "Gujarati"
    assert [t["speaker"] for t in s.transcript] == ["retailer", "agent"]  # the Hindi line was never spoken
    assert "Gujarati" in fake.requests[-1]["messages"][-1]["content"]
    assert any(e.name == "opening_language_retry" for e in s.events)


def test_cross_sell_reminder_comes_before_the_first_read_back(services):
    s = CallSession(services, "R039", llm=FakeLLM([
        msg("नमस्ते! मैं आशा, Marico की AI सेल्स असिस्टेंट। क्या मेरी बात Anand Stores से हो रही है?"),
        msg(("confirm_identity", {"status": "confirmed", "speaker_note": "owner"}), item("P001", 5)),
        msg(("get_order_summary", {})),                                   # reminder, not a read-back
        msg(("place_order", {"retailer_confirmation_words": "हाँ"})),     # so this is refused
        msg("एक सुझाव: Saffola Gold 1 litre पर अच्छा मार्जिन है। कुछ पैक भेज दूँ?"),
        msg(("get_order_summary", {})),                                   # the real read-back
        msg("Parachute 500 ml के 5 पीस, कुल ₹880। कन्फर्म कर दूँ?"),
        msg(("place_order", {"retailer_confirmation_words": "हाँ"}),
            ("end_call", {"outcome": "order_placed", "summary": "P001 x5", "market_info": ""})),
        msg("धन्यवाद जी!"),
    ]))
    s.start()
    s.say("हाँ जी, 500 ml के 5 भेज दो, और कुछ नहीं")
    tools = [e for e in s.events if e.kind == "tool"]
    first_summary = next(e for e in tools if e.name == "get_order_summary")
    primary = s.briefing["cross_sell"]["primary"]["product"]
    assert first_summary.output["read_back_started"] is False and primary in first_summary.output["instruction"]
    assert next(e for e in tools if e.name == "place_order").ok is False
    s.say("नहीं, बस इतना")
    end = s.say("हाँ")
    assert end["ended"] and s.draft.placed_order["order_value_inr"] == 5 * 176
    summaries = [e for e in s.events if e.kind == "tool" and e.name == "get_order_summary"]
    assert len(summaries) == 2 and "read_back_started" not in summaries[1].output  # reminded once only


def test_market_info_at_end_of_call_is_kept_once(services):
    def run(*end_blocks):
        s = CallSession(services, "R005", llm=FakeLLM([
            msg("નમસ્તે, હું Marico ની AI સેલ્સ આસિસ્ટન્ટ આશા બોલું છું. શું આ Mahalaxmi Daily Needs છે?"),
            msg(("confirm_identity", {"status": "confirmed", "speaker_note": "owner"}), *end_blocks),
            msg("આભાર, આવજો!"),
        ]))
        s.start()
        s.say("હા, પણ આ અઠવાડિયે ઓર્ડર નથી. બીજી કંપનીનું તેલ buy-2-get-1 માં છે.")
        return s.records["insights"]

    heard = "Competitor coconut oil buy-2-get-1 offer; customers ask for it."
    end = lambda info: ("end_call", {"outcome": "no_order_stocked_up", "summary": "Stocked up.", "market_info": info})
    insights = run(end(heard))
    assert len(insights) == 1 and insights[0]["details"] == heard and insights[0]["source"] == "end_call"
    assert run(end("none")) == []
    recorded = ("record_market_insight", {"insight_type": "competitor_promotion", "details": heard,
                                          "brand_or_competitor": None})
    assert len(run(recorded, end(heard))) == 1  # already recorded during the call: no duplicate


def test_representative_callback_goes_to_people_not_the_ai_plan(services):
    s = CallSession(services, "R027", llm=FakeLLM([
        msg("नमस्ते, मैं Marico की AI sales assistant आशा बोल रही हूँ। क्या मैं Gupta Stores से बात कर रही हूँ?"),
        msg(("confirm_identity", {"status": "confirmed", "speaker_note": "owner"}),
            ("schedule_callback", {"when_text": "कल सुबह", "callback_date": services.store.as_of.isoformat(),
                                   "callback_time": "null", "reason": "Wants their usual sales representative",
                                   "with_human_representative": True}),
            ("end_call", {"outcome": "no_order_callback_scheduled", "summary": "Wants a person.",
                          "market_info": ""})),
        msg("ठीक है जी, हमारे प्रतिनिधि आपको कॉल करेंगे। धन्यवाद!"),
    ]))
    s.start()
    s.say("मुझे अपने सेल्स वाले से बात करनी है, मशीन से नहीं।")
    assert s.records["callbacks"][0]["callback_time"] is None  # the text "null" means empty
    esc = s.records["escalations"]
    assert len(esc) == 1 and esc[0]["reason"] == "retailer_requested"
    plan = services.planner.build_plan()
    assert "R027" not in {c["retailer_id"] for c in plan["calls"]}
    assert [c["retailer_id"] for c in plan["representative_callbacks"]] == ["R027"]


def test_text_chat_opens_without_a_spoken_hello_and_is_recorded_as_a_chat(services):
    fake = FakeLLM([
        msg("नमस्ते! मैं आशा, Marico की AI सेल्स असिस्टेंट। क्या यह Anand Stores है? क्या अभी चैट करने का सही समय है?"),
        msg(("confirm_identity", {"status": "confirmed", "speaker_note": "owner"})),
        msg("धन्यवाद जी। इस बार Parachute 500 ml कितने भेजूँ?"),
    ])
    s = CallSession(services, "R039", llm=fake, channel="text")
    context = s.system[1]["text"]
    assert "channel: text chat (like WhatsApp)" in context and "channel: phone call" not in context
    first = s.start()
    assert "<chat_event>" in fake.requests[0]["messages"][0]["content"]
    assert [t["speaker"] for t in first["transcript"]] == ["agent"]  # no "Hello?" from the retailer
    assert first["channel"] == "text"
    s.say("Haan ji, main hi owner hoon")  # Hinglish in Latin letters
    assert s.transcript[-2]["speaker"] == "retailer" and s.transcript[-2]["language"] is None
    assert s.identity_status == "confirmed" and s.language_switches == []
    end = s.hang_up("retailer")
    assert end["outcome_summary"] == "Chat ended by retailer before the agent closed it."
    assert s.call_record()["channel"] == "text"


def test_voice_is_the_default_channel(services):
    s = CallSession(services, "R039", llm=FakeLLM([]))
    assert s.channel == "voice" and "channel: phone call" in s.system[1]["text"]
    assert s.call_record()["channel"] == "voice"
    try:
        CallSession(services, "R039", llm=FakeLLM([]), channel="sms")
    except ValueError:
        pass
    else:
        raise AssertionError("an unknown channel must be refused")
