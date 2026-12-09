"""One phone call: conversation state, the model/tool loop and call outcome.

Design notes
* The message history is append-only. Model responses are echoed back
  unchanged (thinking blocks included), and tool results and retailer turns
  are only ever appended. That keeps the prompt-cache prefix and the model's
  earlier reasoning valid on every turn.
* Business rules live in tools (order engine, inventory, recommender). The
  model chooses what to say and which tool to call; the tools decide what is
  allowed.
* Purchase history is not in the prompt: it is released by confirm_identity
  only after the person on the line is confirmed (wrong-person scenario).
"""
from __future__ import annotations

import datetime as dt
import json
import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Protocol

import anthropic

from ..order_engine import OrderDraft
from ..ops_store import now_iso
from ..services import Services
from .errors import AgentUnavailable, ModelCallFailed
from .language import detect_language, locale_for
from .llm import make_llm
from .prompts import SCRIPTS, build_call_context, build_static_prompt
from .tools import TOOL_NAMES, TOOLS

FALLBACK_BETA = "server-side-fallback-2026-07-01"


def fallback_params(model: str) -> dict[str, Any]:
    """Server-side refusal fallback: Claude models that have one (not Haiku); nothing for other providers."""
    if not model.startswith("claude-") or model.startswith("claude-haiku"):
        return {}
    return {"betas": [FALLBACK_BETA], "fallbacks": "default"}

MAX_MODEL_STEPS_PER_TURN = 8
LOW_CONFIDENCE = 0.6
TOOLS_REQUIRING_IDENTITY = {"set_order_item", "remove_order_item", "get_order_summary", "place_order"}




class MessagesAPI(Protocol):
    def create(self, **kwargs: Any) -> Any: ...


def _block_type(block: Any) -> str:
    return block.get("type") if isinstance(block, dict) else getattr(block, "type", "")


def echoable_content(content: list[Any]) -> list[Any]:
    """Apply the fallback echo rule before appending a response to history.

    If a refusal fallback happened mid-output, thinking and tool_use blocks
    produced before the last 'fallback' block must not be echoed back; the
    fallback block itself stays where it was. Without a fallback block the
    content is returned unchanged.
    """
    types = [_block_type(b) for b in content]
    if "fallback" not in types:
        return list(content)
    last = max(i for i, t in enumerate(types) if t == "fallback")
    drop = {"thinking", "redacted_thinking", "tool_use"}
    return [b for i, b in enumerate(content) if i >= last or types[i] not in drop]


@dataclass
class CallEvent:
    kind: str  # tool | system | language | error
    name: str
    at: str
    input: dict[str, Any] | None = None
    output: dict[str, Any] | None = None
    ok: bool = True

    def as_dict(self) -> dict[str, Any]:
        return {"kind": self.kind, "name": self.name, "at": self.at, "input": self.input,
                "output": self.output, "ok": self.ok}


@dataclass
class CallSession:
    services: Services
    retailer_id: str
    llm: MessagesAPI | None = None
    local_time: dt.datetime | None = None
    call_id: str = field(default_factory=lambda: "CALL-" + uuid.uuid4().hex[:10].upper())
    channel: str = "voice"  # "voice": phone call; "text": typed chat (WhatsApp-style)

    def __post_init__(self) -> None:
        if self.channel not in ("voice", "text"):
            raise ValueError(f"unknown channel {self.channel!r}")
        s = self.services
        self.retailer = s.store.retailers[self.retailer_id]
        self.pref = s.store.preferences[self.retailer_id]
        if self.llm is None:
            self.llm = make_llm(s.settings, "agent")
        if self.local_time is None:
            self.local_time = dt.datetime.now()
        # Built deterministically from master data, so it is byte-identical
        # across calls and the cache breakpoint below is shared by all calls.
        static = build_static_prompt(s.store, s.settings.persona_name)
        self.system = [
            {"type": "text", "text": static, "cache_control": {"type": "ephemeral"}},
            {"type": "text", "text": build_call_context(s.store, self.retailer, self.call_id, self.local_time,
                                                        self.channel)},
        ]
        self.messages: list[dict[str, Any]] = []
        self.transcript: list[dict[str, Any]] = []
        self.events: list[CallEvent] = []
        self.identity_status: str = "unverified"
        self.briefing: dict[str, Any] | None = None
        self.language = self.retailer.language
        self.language_switches: list[dict[str, str]] = []
        self.draft = OrderDraft(self.retailer, self.call_id, s.store, s.inventory, s.recommender, s.ops, s.oms,
                                s.settings)
        self.outcome: str | None = None
        self.outcome_summary: str | None = None
        self.ended = False
        self.started_at = now_iso()
        self.ended_at: str | None = None
        self.usage = {"input_tokens": 0, "output_tokens": 0, "cache_read_input_tokens": 0,
                      "cache_creation_input_tokens": 0, "model_calls": 0}
        self.records: dict[str, list[dict[str, Any]]] = {"callbacks": [], "complaints": [], "escalations": [],
                                                          "insights": [], "dnc": []}
        self._lock = threading.Lock()
        self._cross_sell_reminded = False

    # ================================================================ public
    def start(self) -> dict[str, Any]:
        """Retailer picks up (voice) or the chat opens (text); the agent speaks or writes first."""
        if self.channel == "text":
            return self._turn("<chat_event>Chat opened with the retailer's WhatsApp number. Write the first "
                              "message.</chat_event>", display_text="", asr_confidence=None,
                              record_retailer=False, opening=True)
        return self._turn("<call_event>Call connected. The retailer picked up and said:</call_event> Hello?",
                          display_text="Hello?", asr_confidence=None, record_retailer=True, opening=True)

    def say(self, text: str, asr_confidence: float | None = None) -> dict[str, Any]:
        text = (text or "").strip()
        if not text:
            text_for_model = "<call_event>The retailer has been silent for about 8 seconds.</call_event>"
            return self._turn(text_for_model, display_text="(silence)", asr_confidence=None, record_retailer=True)
        content = text
        if asr_confidence is not None and asr_confidence < LOW_CONFIDENCE:
            content = f"[ASR low confidence {asr_confidence:.2f}] {text}"
        return self._turn(content, display_text=text, asr_confidence=asr_confidence, record_retailer=True)

    def hang_up(self, by: str = "retailer") -> dict[str, Any]:
        with self._lock:
            if not self.ended:
                self._event("system", "hang_up", {"by": by})
                if self.outcome is None:
                    self.outcome = ("order_placed" if self.draft.placed_order
                                    else "no_order_callback_scheduled" if self.records["callbacks"]
                                    else "escalated_to_human" if self.records["escalations"]
                                    else "call_dropped_or_hung_up")
                    what = "Chat" if self.channel == "text" else "Call"
                    self.outcome_summary = f"{what} ended by {by} before the agent closed it."
                self._finish()
            return self.snapshot()

    # ============================================================ core loop
    def _turn(self, user_content: str, display_text: str, asr_confidence: float | None,
              record_retailer: bool, opening: bool = False) -> dict[str, Any]:
        with self._lock:
            if self.ended:
                return {"error": "call already ended", **self.snapshot()}
            t0 = time.time()
            if record_retailer:
                heard = detect_language(display_text, self.retailer.language) if display_text else None
                if self.channel == "text" and heard == "English":
                    heard = None  # typed Hindi in Latin letters (Hinglish) cannot be told apart from English
                self.transcript.append({"speaker": "retailer", "text": display_text, "at": now_iso(),
                                        "asr_confidence": asr_confidence, "language": heard})
            self.messages.append({"role": "user", "content": user_content})
            first_event = len(self.events)
            try:
                spoken = self._generate()
            except AgentUnavailable as e:
                if e.args and e.args[-1] == "nothing generated":  # roll the turn back cleanly
                    self.messages.pop()
                    if record_retailer:
                        self.transcript.pop()
                raise
            if opening:
                spoken = self._check_opening_language(spoken)

            agent_text = " ".join(spoken).strip()
            if agent_text:
                lang = detect_language(agent_text, self.retailer.language) or self.language
                if lang != self.language:
                    self.language_switches.append({"from": self.language, "to": lang, "at": now_iso()})
                    self._event("language", "language_switch", {"from": self.language, "to": lang})
                    self.language = lang
                self.transcript.append({"speaker": "agent", "text": agent_text, "at": now_iso(),
                                        "language": self.language})
            if self.outcome is not None and not self.ended:
                self._finish()
            result = self.snapshot()
            result.update({
                "agent_text": agent_text,
                "language": self.language,
                "tts_locale": locale_for(self.language),
                "turn_events": [e.as_dict() for e in self.events[first_event:]],
                "latency_ms": int((time.time() - t0) * 1000),
            })
            return result

    def _generate(self) -> list[str]:
        """Run the model (and its tool calls) until it has something to say. Returns the spoken text."""
        spoken: list[str] = []
        for step in range(MAX_MODEL_STEPS_PER_TURN):
            try:
                response = self._call_model()
            except AgentUnavailable as e:
                if step == 0:
                    raise AgentUnavailable(*e.args, "nothing generated") from e
                raise
            if response is None:  # API error after the SDK's own retries
                return [self._hand_over("the language model could not be reached")]
            content = echoable_content(list(response.content))
            if response.stop_reason == "refusal":
                # Nothing more is sent to the model, so the (possibly empty) refused
                # turn is not added to the history.
                self._event("error", "refusal", output={"stop_details": str(getattr(response, "stop_details", ""))},
                            ok=False)
                return [self._hand_over("the model declined to continue")]
            self.messages.append({"role": "assistant", "content": content})
            texts = [b.text for b in content if _block_type(b) == "text" and b.text.strip()]
            tool_uses = [b for b in content if _block_type(b) == "tool_use"]
            spoken.extend(texts)
            if not tool_uses:
                break
            results = [self._run_tool(b.name, b.input, b.id) for b in tool_uses]
            self.messages.append({"role": "user", "content": results})
        return spoken

    def _check_opening_language(self, spoken: list[str]) -> list[str]:
        """The first line must be in the retailer's language; ask once for a rewrite before anything is spoken."""
        text = " ".join(spoken).strip()
        want = self.retailer.language
        letters = sum(ch.isalpha() for ch in text)
        got = detect_language(text, want) if letters >= 20 else None  # too short to judge reliably
        if self.outcome is not None or got is None or got == want:
            return spoken
        self._event("system", "opening_language_retry", {"expected": want, "got": got})
        self.messages.append({"role": "user", "content": (
            f"<system_note>Your opening was in {got}, not {want}. Say the same opening again, entirely in {want} "
            f"in {SCRIPTS.get(want, 'its own')} script (only \"AI\", \"Marico\" and brand names in Latin letters)."
            "</system_note>")})
        try:
            retry = self._generate()
        except AgentUnavailable:
            return spoken
        return retry if " ".join(retry).strip() else spoken

    def _call_model(self) -> Any | None:
        s = self.services.settings
        try:
            response = self.llm.create(
                model=s.agent_model,
                max_tokens=s.agent_max_tokens,
                system=self.system,
                tools=TOOLS,
                messages=self.messages,
                cache_control={"type": "ephemeral"},
                output_config={"effort": s.agent_effort},
                **fallback_params(s.agent_model),
            )
        except anthropic.AuthenticationError as e:
            self._event("error", "authentication", output={"message": str(e)}, ok=False)
            raise AgentUnavailable(f"Claude API rejected the credentials: {e}") from e
        except TypeError as e:
            if "authentication" not in str(e).lower():
                raise
            raise AgentUnavailable(
                "No Claude API credentials found. Run `ant auth login` or set ANTHROPIC_API_KEY, then restart.") from e
        except ModelCallFailed as e:
            self._event("error", "model_unavailable", output={"message": str(e)}, ok=False)
            return None
        except anthropic.APIConnectionError as e:
            self._event("error", "connection", output={"message": str(e)}, ok=False)
            return None
        except anthropic.RateLimitError as e:
            self._event("error", "rate_limited", output={"message": str(e)}, ok=False)
            return None
        except anthropic.APIStatusError as e:
            self._event("error", f"api_status_{e.status_code}", output={"message": str(e)}, ok=False)
            return None
        self.usage["model_calls"] += 1
        u = getattr(response, "usage", None)
        if u is not None:
            for k in ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"):
                self.usage[k] += int(getattr(u, k, 0) or 0)
        return response

    def _hand_over(self, cause: str) -> str:
        """End the call safely when the model cannot continue, and return the line to speak.

        If the call was already closing (end_call recorded an outcome, e.g. an order was
        placed), keep that outcome and just say goodbye. Otherwise a person follows up.
        """
        if self.outcome is not None:
            return "धन्यवाद जी! नमस्ते।" if self.language in ("Hindi", "Marathi") else "Thank you! Goodbye."
        self._record("escalations", "escalation", {
            "reason": "other", "details": f"Agent could not continue the call ({cause}); human follow-up.",
            "urgency": "normal"})
        self.outcome = "escalated_to_human"
        self.outcome_summary = f"Call handed to a sales representative: {cause}."
        return self._technical_fallback_line()

    def _technical_fallback_line(self) -> str:
        if self.language == "English":
            return "Sorry, the line is not clear on my side. Our sales representative will call you back shortly."
        return ("माफ़ कीजिए, मेरी तरफ़ लाइन साफ़ नहीं है। हमारे सेल्स रिप्रेज़ेंटेटिव आपको जल्दी कॉल करेंगे।"
                if self.language in ("Hindi", "Marathi") else
                "Sorry, the line is not clear on my side. Our sales representative will call you back shortly.")

    # ================================================================ tools
    def _run_tool(self, name: str, tool_input: Any, tool_use_id: str) -> dict[str, Any]:
        args = tool_input if isinstance(tool_input, dict) else {}
        # Some models write the text "null" for an empty optional field.
        args = {k: (None if isinstance(v, str) and v.strip().lower() == "null" else v) for k, v in args.items()}
        try:
            if name not in TOOL_NAMES:
                out = {"ok": False, "error": "UNKNOWN_TOOL", "message": f"No tool named {name}."}
            elif name in TOOLS_REQUIRING_IDENTITY and self.identity_status != "confirmed":
                out = {"ok": False, "error": "IDENTITY_NOT_VERIFIED",
                       "message": "Confirm you are speaking to the retailer (confirm_identity) first."}
            else:
                out = getattr(self, f"_tool_{name}")(**args)
        except TypeError as e:  # schema mismatch despite strict mode
            out = {"ok": False, "error": "BAD_ARGUMENTS", "message": str(e)}
        except Exception as e:  # never let a tool crash the call
            out = {"ok": False, "error": "TOOL_FAILURE", "message": f"{type(e).__name__}: {e}"}
        ok = bool(out.get("ok", True))
        self._event("tool", name, args, out, ok)
        return {
            "type": "tool_result",
            "tool_use_id": tool_use_id,
            "content": json.dumps(out, ensure_ascii=False, default=str),
            **({} if ok else {"is_error": True}),
        }

    def _tool_confirm_identity(self, status: str, speaker_note: str) -> dict[str, Any]:
        self.identity_status = status
        if status == "wrong_person":
            return {"ok": True, "instruction": "Apologise for the trouble and end the call (end_call outcome "
                                               "'wrong_person'). Do not mention the retailer's purchases or orders."}
        if status == "not_available":
            return {"ok": True, "instruction": "Ask for a good time to call back and use schedule_callback. Do not "
                                               "discuss purchases with this person."}
        s = self.services
        open_issues = [
            {"type": t["kind"], "id": t["task_id"], "category": t.get("category"), "details": t.get("description")}
            for t in s.ops.list_tasks(retailer_id=self.retailer_id)
            if t["kind"] == "complaint" and t.get("status") == "OPEN"
        ]
        self.briefing = s.recommender.briefing(self.retailer_id, s.inventory.stock,
                                               s.settings.max_replenishment_prompts, open_issues)
        stock = s.inventory.stock_map(self.retailer.distributor_id)
        self.briefing["distributor_stock"] = {
            sku: {"available": v.available_units, "status": v.status} for sku, v in stock.items()
        }
        return {"ok": True, "speaker": speaker_note, "briefing": self.briefing}

    def _tool_search_products(self, query: str) -> dict[str, Any]:
        res = self.services.catalog.search(query)
        for c in res["candidates"]:
            sv = self.services.inventory.stock(self.retailer.distributor_id, c["sku_id"])
            c["available_units"], c["stock_status"] = sv.available_units, sv.status
            if self.identity_status == "confirmed":
                h = self.services.store.history_record(self.retailer_id, c["sku_id"])
                c["retailer_last_qty"] = h.last_qty if h else None
        return {"ok": True, **res}

    def _tool_check_stock(self, sku_ids: list[str]) -> dict[str, Any]:
        out = []
        for sku in sku_ids:
            p = self.services.store.products.get(sku)
            if p is None:
                out.append({"sku_id": sku, "error": "unknown SKU"})
                continue
            sv = self.services.inventory.stock(self.retailer.distributor_id, sku)
            row = {"sku_id": sku, "product": p.display, "available_units": sv.available_units, "status": sv.status,
                   "unit_price_inr": p.price_inr}
            if sv.available_units <= 0:
                row["alternatives"] = self.services.recommender.alternatives(
                    sku, self.retailer.distributor_id, self.services.inventory.stock)
            out.append(row)
        return {"ok": True, "distributor_id": self.retailer.distributor_id, "stock": out}

    def _tool_set_order_item(self, sku_id: str, quantity_units: int, unit_basis: str, quantity_as_spoken: str,
                             source: str, large_quantity_reconfirmed: bool) -> dict[str, Any]:
        return self.draft.set_item(sku_id, quantity_units, unit_basis, quantity_as_spoken, source,
                                   large_quantity_reconfirmed)

    def _tool_remove_order_item(self, sku_id: str, reason: str) -> dict[str, Any]:
        return self.draft.remove_item(sku_id, reason)

    def _tool_get_order_summary(self) -> dict[str, Any]:
        nudge = self._cross_sell_nudge()
        if nudge:  # the read-back is not marked as done: the model fetches the summary again after the suggestion
            return {"ok": True, "cart": self.draft.cart(), "read_back_started": False, "instruction": nudge}
        return self.draft.summary()

    def _cross_sell_nudge(self) -> str | None:
        """Once per call, before the first read-back: the one cross-sell suggestion, if not made yet."""
        if self._cross_sell_reminded or not self.briefing or not self.draft.lines or self.draft.placed_order:
            return None
        primary = (self.briefing.get("cross_sell") or {}).get("primary")
        self._cross_sell_reminded = True
        if not primary or any(l["sku_id"] == primary["sku_id"] or l.get("line_source") == "agent_cross_sell"
                              for l in self.draft.lines.values()):
            return None
        return (f"Before the read-back: if you have not yet suggested {primary['product']} (cross_sell.primary) "
                "in this call, suggest it now in one line with its reason and ask, even if the retailer said "
                "'nothing else' earlier. Do not read the order back in the same reply. After they answer (add it "
                "only on a clear yes), call get_order_summary again and read the order back. If you already "
                "suggested it, or the retailer is busy, irritated or complaining, call get_order_summary again "
                "now and read back.")

    def _tool_place_order(self, retailer_confirmation_words: str) -> dict[str, Any]:
        return self.draft.place(retailer_confirmation_words, self.identity_status == "confirmed", self.language)

    def _tool_schedule_callback(self, when_text: str, callback_date: str | None, callback_time: str | None,
                                reason: str, with_human_representative: bool) -> dict[str, Any]:
        rec = self._record("callbacks", "callback", {
            "when_text": when_text, "callback_date": callback_date or self.services.store.as_of.isoformat(),
            "callback_time": callback_time, "reason": reason, "with_human_representative": with_human_representative,
            "preferred_window": self.pref.window_label, "language": self.language,
        })
        if with_human_representative and not self.records["escalations"]:
            # A person has to make this call: put it in the sales representatives' queue too.
            self._record("escalations", "escalation", {
                "reason": "retailer_requested", "urgency": "normal", "callback_task_id": rec["task_id"],
                "details": f"Retailer asked for a call from their sales representative ({when_text}): {reason}",
                "routed_to": f"Sales representative for distributor {self.retailer.distributor_id}",
            })
        return {"ok": True, "task_id": rec["task_id"],
                "message": "Callback scheduled. Confirm the time back to the retailer, then close politely."}

    def _tool_log_complaint(self, category: str, description: str, related_product: str | None,
                            retailer_expectation: str) -> dict[str, Any]:
        last_orders = [
            {"sku_id": h.sku_id, "last_qty": h.last_qty, "order_date": h.order_date.isoformat()}
            for h in self.services.store.history_for(self.retailer_id)
            if related_product and self.services.store.products[h.sku_id].brand.lower() in related_product.lower()
        ]
        rec = self._record("complaints", "complaint", {
            "category": category, "description": description, "related_product": related_product,
            "retailer_expectation": retailer_expectation, "distributor_id": self.retailer.distributor_id,
            "matching_history": last_orders, "sla": "Representative to call back within 24 hours",
        })
        esc = self._record("escalations", "escalation", {
            "reason": "complaint", "details": f"Complaint {rec['task_id']}: {category} - {description}",
            "urgency": "high" if category in ("product_quality", "damaged_or_leaking", "expired_or_near_expiry")
            else "normal",
        })
        return {"ok": True, "ticket_id": rec["task_id"], "escalation_id": esc["task_id"], "sla": rec["sla"],
                "message": "Complaint logged and routed to the sales team. Tell the retailer the ticket is raised "
                           "and someone will call within 24 hours. Do not promise refunds or replacements."}

    def _tool_escalate_to_human(self, reason: str, details: str, urgency: str) -> dict[str, Any]:
        rec = self._record("escalations", "escalation", {
            "reason": reason, "details": details, "urgency": urgency,
            "routed_to": f"Sales representative for distributor {self.retailer.distributor_id}",
        })
        return {"ok": True, "escalation_id": rec["task_id"],
                "message": "Escalation recorded; a sales representative will call back. Tell the retailer this."}

    def _tool_record_do_not_call(self, retailer_words: str) -> dict[str, Any]:
        rec = self._record("dnc", "dnc", {"retailer_words": retailer_words, "effective": "immediately"})
        return {"ok": True, "task_id": rec["task_id"],
                "message": "Do-not-call recorded. The retailer is removed from future call plans."}

    def _tool_record_market_insight(self, insight_type: str, details: str,
                                    brand_or_competitor: str | None) -> dict[str, Any]:
        rec = self._record("insights", "insight", {
            "insight_type": insight_type, "details": details, "brand_or_competitor": brand_or_competitor,
            "city": self.retailer.city, "distributor_id": self.retailer.distributor_id,
        }, status="NOTED")
        return {"ok": True, "task_id": rec["task_id"], "message": "Insight noted for the sales team."}

    def _tool_end_call(self, outcome: str, summary: str, market_info: str = "") -> dict[str, Any]:
        if outcome == "order_placed" and self.draft.placed_order is None:
            outcome = "other"
            summary = "[agent reported order_placed but no order was placed] " + summary
        info = (market_info or "").strip()
        if info and info.lower().strip(".") not in ("none", "no", "n/a", "na", "nothing") and not self.records["insights"]:
            # Market information heard but not recorded during the call: keep it for the sales team.
            self._record("insights", "insight", {
                "insight_type": "other", "details": info, "brand_or_competitor": None, "source": "end_call",
                "city": self.retailer.city, "distributor_id": self.retailer.distributor_id,
            }, status="NOTED")
        self.outcome, self.outcome_summary = outcome, summary
        return {"ok": True, "message": "Call closed. Now say a short goodbye (one sentence)."}

    # ============================================================== helpers
    def _record(self, bucket: str, kind: str, payload: dict[str, Any], status: str = "OPEN") -> dict[str, Any]:
        rec = self.services.ops.add_task(kind, self.retailer_id, self.call_id, payload, status=status)
        self.records[bucket].append(rec)
        return rec

    def _event(self, kind: str, name: str, inp: dict | None = None, output: dict | None = None,
               ok: bool = True) -> None:
        self.events.append(CallEvent(kind, name, now_iso(), inp, output, ok))

    def _finish(self) -> None:
        self.ended = True
        self.ended_at = now_iso()
        self.services.ops.save_call(self.call_record())

    def call_record(self) -> dict[str, Any]:
        return {
            "call_id": self.call_id,
            "retailer_id": self.retailer_id,
            "retailer_name": self.retailer.name,
            "distributor_id": self.retailer.distributor_id,
            "channel": self.channel,
            "started_at": self.started_at,
            "ended_at": self.ended_at,
            "outcome": self.outcome,
            "outcome_summary": self.outcome_summary,
            "identity_status": self.identity_status,
            "language_start": self.retailer.language,
            "language_end": self.language,
            "language_switches": self.language_switches,
            "order_id": self.draft.placed_order["order_id"] if self.draft.placed_order else None,
            "records": {k: [r["task_id"] for r in v] for k, v in self.records.items()},
            "turns": sum(1 for t in self.transcript if t["speaker"] == "retailer"),
            "transcript": self.transcript,
            "usage": self.usage,
            "model": self.services.settings.agent_model,
        }

    def snapshot(self) -> dict[str, Any]:
        return {
            "call_id": self.call_id,
            "retailer_id": self.retailer_id,
            "retailer_name": self.retailer.name,
            "channel": self.channel,
            "identity_status": self.identity_status,
            "language": self.language,
            "tts_locale": locale_for(self.language),
            "briefing": self.briefing,
            "cart": self.draft.cart(),
            "order": self.draft.placed_order,
            "records": self.records,
            "transcript": self.transcript,
            "events": [e.as_dict() for e in self.events],
            "ended": self.ended,
            "outcome": self.outcome,
            "outcome_summary": self.outcome_summary,
            "usage": self.usage,
        }
