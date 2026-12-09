"""Sarvam's language model as the agent's model, behind the same interface as Claude.

`SarvamMessages.create(**kwargs)` accepts the Anthropic Messages API request the
call session builds (system blocks, tools, messages with tool_use / tool_result
blocks), sends it to Sarvam's OpenAI-style Chat Completions API
(POST /v2/chat/completions) and returns an Anthropic-shaped message. The session,
its tools and its guardrails run unchanged.

Sarvam specifics handled here:
* Format. Anthropic tool_use blocks become `tool_calls` (arguments as a JSON
  string) and tool_result blocks become `role: "tool"` messages. The reply's
  reasoning trace (`reasoning_content`) is not spoken and not sent back.
* Models. `sarvam-105b` (128K context, reasoning effort from AGENT_EFFORT) and
  `sarvam-105b-conversations` (32K, tuned for voice, no reasoning). Requests go
  to the first model in the list; the next is used while one is overloaded.
* Errors map onto the session's two outcomes: AgentUnavailable (bad key or no
  credits left: the call cannot start) and ModelCallFailed (nothing answered in
  time: the session hands the call to a person). Rate limits (429) are waited
  out within the call's patience.
* Prompt caching is automatic on Sarvam's side: cached prompt tokens are
  reported as cache reads.
"""
from __future__ import annotations

import json
import time
import uuid
from typing import Any

import httpx
from anthropic.types.beta import BetaMessage

from .errors import AgentUnavailable, ModelCallFailed

API_URL = "https://api.sarvam.ai/v2/chat/completions"
# Models that just failed are skipped for a while, across all calls in this process.
_COOLDOWN_UNTIL: dict[str, float] = {}
_EFFORTS = ("low", "medium", "high", "max")


def _dump(block: Any) -> dict[str, Any]:
    if hasattr(block, "model_dump"):
        return block.model_dump(exclude_none=True)
    return dict(block)


def _error_message(resp: httpx.Response) -> str:
    try:
        err = resp.json().get("error") or {}
        return str(err.get("message") or err)[:300]
    except ValueError:
        return resp.text[:300]


def _parse_arguments(raw: Any) -> dict[str, Any] | None:
    """Tool arguments arrive as a JSON string. None if they are not a JSON object."""
    if isinstance(raw, dict):
        return raw
    if raw in (None, ""):
        return {}
    try:
        value = json.loads(raw)
    except (TypeError, ValueError):
        return None
    return value if isinstance(value, dict) else None


class SarvamMessages:
    """Drop-in for `anthropic.Anthropic().beta.messages` backed by Sarvam's chat models."""

    def __init__(self, api_key: str, models: list[str], reasoning_effort: str | None = "low",
                 request_timeout_s: float = 30.0, patience_s: float = 45.0,
                 client: httpx.Client | None = None, url: str = API_URL):
        if not models:
            raise ValueError("at least one Sarvam model is required")
        self.models = list(models)
        self.reasoning_effort = reasoning_effort if reasoning_effort in _EFFORTS else None
        self.request_timeout_s = request_timeout_s
        self.patience_s = patience_s
        self.url = url
        self.client = client or httpx.Client()
        self._headers = {"api-subscription-key": api_key, "Content-Type": "application/json"}
        self.current: str | None = None  # model that served the conversation so far
        self.attempts: list[dict[str, Any]] = []  # every request: model, result, seconds (diagnostics)
        self.served_by: list[str] = []

    # ----------------------------------------------------------- request
    def create(self, **kwargs: Any) -> BetaMessage:
        messages = self._messages(kwargs.get("system"), kwargs["messages"])
        tools = [{"type": "function", "function": {"name": t["name"], "description": t.get("description", ""),
                                                   "parameters": t["input_schema"]}}
                 for t in kwargs.get("tools") or []]
        requested = kwargs.get("model") or ""
        deadline = time.time() + self.patience_s
        tried: list[str] = []
        rejected: set[str] = set()  # models that answered 400 to this request
        rate_limited = empties = 0
        while True:
            now = time.time()
            if now >= deadline:
                raise ModelCallFailed(f"No Sarvam model answered within {self.patience_s:.0f}s "
                                      f"(tried: {', '.join(tried) or 'none'}).")
            model = self._next_model(requested, skip=rejected)
            if model is None:  # every model is cooling down: wait for the first to come back
                time.sleep(min(2.0, max(0.1, deadline - now)))
                continue
            body: dict[str, Any] = {"model": model, "messages": messages,
                                    "max_tokens": kwargs.get("max_tokens") or 4000}
            if tools:
                body["tools"] = tools
            if self.reasoning_effort and not model.endswith("-conversations"):
                body["reasoning_effort"] = self.reasoning_effort
            t0 = time.time()
            try:
                resp = self.client.post(self.url, headers=self._headers, json=body,
                                        timeout=min(self.request_timeout_s, max(3.0, deadline - now)))
            except httpx.HTTPError as e:  # network errors, timeouts
                self._log(model, type(e).__name__, t0)
                _COOLDOWN_UNTIL[model] = time.time() + 20
                tried.append(f"{model} {type(e).__name__}")
                continue
            code = resp.status_code
            if code != 200:
                detail = _error_message(resp)
                self._log(model, str(code), t0, detail)
                tried.append(f"{model} {code}")
                if code in (401, 403):
                    raise AgentUnavailable(f"Sarvam rejected the API key ({code}). Check SARVAM_API_KEY in .env.")
                if code == 402:
                    raise AgentUnavailable("Sarvam credits are used up (402). Add credits at dashboard.sarvam.ai.")
                if code == 429:  # the limit is per account, so another model would not help: wait
                    rate_limited += 1
                    retry_after = resp.headers.get("retry-after")
                    wait = float(retry_after) if retry_after and retry_after.isdigit() else min(2.0 ** rate_limited, 8.0)
                    time.sleep(min(wait, max(0.0, deadline - time.time())))
                    continue
                if code == 404 or code >= 500:
                    _COOLDOWN_UNTIL[model] = time.time() + (600 if code == 404 else 20)
                    continue
                rejected.add(model)  # 400/413/422: try the request once on each other model
                if all(m in rejected for m in self._model_order(requested)):
                    raise ModelCallFailed(f"Sarvam error {code} on {model}: {detail}")
                continue
            try:
                message = self._to_message(resp.json(), model)
            except ValueError:
                message = None
            if message is None:  # empty or unreadable reply: ask again, a few times
                self._log(model, "empty", t0)
                tried.append(f"{model} empty")
                empties += 1
                if empties >= 3:
                    raise ModelCallFailed(f"Sarvam returned no usable reply 3 times ({', '.join(tried)}).")
                continue
            self._log(model, "ok", t0)
            _COOLDOWN_UNTIL.pop(model, None)
            self.current = model
            self.served_by.append(model)
            return message

    def _log(self, model: str, result: str, t0: float, detail: str | None = None) -> None:
        entry = {"model": model, "result": result, "seconds": round(time.time() - t0, 1)}
        if detail:
            entry["detail"] = detail
        self.attempts.append(entry)

    def _next_model(self, requested: str, skip: set[str] = frozenset()) -> str | None:
        now = time.time()
        for m in self._model_order(requested):
            if m not in skip and _COOLDOWN_UNTIL.get(m, 0) <= now:
                return m
        return None

    def _model_order(self, requested: str) -> list[str]:
        order = list(self.models)
        if requested.startswith("sarvam") and requested not in order:
            order.insert(0, requested)
        elif requested in order:
            order.remove(requested)
            order.insert(0, requested)
        if self.current and self.current in order:
            order.remove(self.current)
            order.insert(0, self.current)
        return order

    @staticmethod
    def _messages(system: Any, history: list[dict[str, Any]]) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        if isinstance(system, list):
            system = "\n\n".join(b["text"] for b in system if b.get("text"))
        if system:
            out.append({"role": "system", "content": system})

        def add_user_text(text: str) -> None:
            if not text:
                return
            if out and out[-1]["role"] == "user":  # keep turns alternating
                out[-1]["content"] += "\n\n" + text
            else:
                out.append({"role": "user", "content": text})

        for m in history:
            content = m["content"]
            if m["role"] == "assistant":
                if isinstance(content, str):
                    out.append({"role": "assistant", "content": content})
                    continue
                texts, calls = [], []
                for b in content:
                    d = _dump(b)
                    if d.get("type") == "text" and d.get("text", "").strip():
                        texts.append(d["text"].strip())
                    elif d.get("type") == "tool_use":
                        calls.append({"id": d["id"], "type": "function",
                                      "function": {"name": d["name"],
                                                   "arguments": json.dumps(d.get("input") or {}, ensure_ascii=False)}})
                msg: dict[str, Any] = {"role": "assistant", "content": "\n".join(texts) or None}
                if calls:
                    msg["tool_calls"] = calls
                elif msg["content"] is None:
                    continue
                out.append(msg)
                continue
            if isinstance(content, str):
                add_user_text(content)
                continue
            texts = []
            for item in content:
                d = _dump(item)
                if d.get("type") == "tool_result":
                    raw = d.get("content")
                    if isinstance(raw, list):
                        raw = " ".join(x.get("text", "") for x in raw if isinstance(x, dict))
                    out.append({"role": "tool", "tool_call_id": d["tool_use_id"],
                                "content": raw if isinstance(raw, str) else json.dumps(raw, ensure_ascii=False)})
                elif d.get("type") == "text" and d.get("text"):
                    texts.append(d["text"])
            add_user_text("\n\n".join(texts))
        return out

    # ---------------------------------------------------------- response
    @staticmethod
    def _to_message(data: dict[str, Any], model: str) -> BetaMessage | None:
        u = data.get("usage") or {}
        cached = int(((u.get("prompt_tokens_details") or {}).get("cached_tokens")) or 0)
        usage = {"input_tokens": max(0, int(u.get("prompt_tokens") or 0) - cached),
                 "output_tokens": int(u.get("completion_tokens") or 0),
                 "cache_read_input_tokens": cached, "cache_creation_input_tokens": 0}
        base = {"id": data.get("id") or f"msg_{uuid.uuid4().hex[:16]}", "type": "message", "role": "assistant",
                "model": data.get("model") or model, "stop_sequence": None, "usage": usage}
        choices = data.get("choices") or []
        if not choices:
            return None
        choice = choices[0]
        reason = choice.get("finish_reason") or "stop"
        if reason == "content_filter":
            return BetaMessage.model_validate({**base, "content": [], "stop_reason": "refusal"})
        msg = choice.get("message") or {}
        blocks: list[dict[str, Any]] = []
        text = (msg.get("content") or "").strip()
        if text:
            blocks.append({"type": "text", "text": text})
        for call in msg.get("tool_calls") or []:
            fn = call.get("function") or {}
            args = _parse_arguments(fn.get("arguments"))
            if args is None or not fn.get("name"):
                return None  # unreadable tool call: ask again rather than run it
            blocks.append({"type": "tool_use", "id": call.get("id") or f"call_{uuid.uuid4().hex[:16]}",
                           "name": fn["name"], "input": args})
        if not blocks:
            return None
        has_tools = any(b["type"] == "tool_use" for b in blocks)
        stop = "tool_use" if has_tools else ("max_tokens" if reason == "length" else "end_turn")
        return BetaMessage.model_validate({**base, "content": blocks, "stop_reason": stop})
