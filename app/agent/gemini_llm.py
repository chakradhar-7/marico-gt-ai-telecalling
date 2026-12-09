"""Google Gemini as the agent's language model, behind the same interface as Claude.

`GeminiMessages.create(**kwargs)` accepts the Anthropic Messages API request the
call session builds (system blocks, tools, messages with tool_use / tool_result
blocks) and returns an Anthropic-shaped message, so the session, its tools and
its guardrails run unchanged on either provider.

Gemini specifics handled here:
* Thought signatures. Gemini 3 models attach an opaque signature to their
  output and reject history in which it was removed. The original Gemini
  content of every reply is kept and sent back verbatim on the next request.
* Capacity. Free-tier models are often briefly overloaded (503/504) or rate
  limited (429). Requests stay on the model that served the call so far and
  move down the configured list only when it is unavailable. When history from
  one model is sent to another, its function calls carry Gemini's documented
  "skip_thought_signature_validator" marker instead of the first model's
  signature.
* Errors map onto the session's two outcomes: AgentUnavailable (bad or missing
  key: the call cannot start) and ModelCallFailed (nothing answered in time:
  the session hands the call to a person).
"""
from __future__ import annotations

import json
import time
import uuid
from typing import Any

from anthropic.types.beta import BetaMessage
from google import genai
from google.genai import errors, types

from .errors import AgentUnavailable, ModelCallFailed

SKIP_SIGNATURE = b"skip_thought_signature_validator"
# Models that just failed are skipped for a while, across all calls in this process.
_COOLDOWN_UNTIL: dict[str, float] = {}
_RETRYABLE = {429, 500, 502, 503, 504}
_REFUSAL_REASONS = {"SAFETY", "PROHIBITED_CONTENT", "BLOCKLIST", "SPII", "RECITATION", "MODEL_ARMOR"}


def _retry_delay(e: Exception) -> float | None:
    """Seconds from a 429's RetryInfo ("retryDelay": "50556s"), capped at a day."""
    details = getattr(e, "details", None)
    if not isinstance(details, dict):
        return None
    for d in (details.get("error", {}) or {}).get("details") or []:
        delay = d.get("retryDelay") if isinstance(d, dict) else None
        if isinstance(delay, str) and delay.endswith("s"):
            try:
                return min(float(delay[:-1]), 86400.0)
            except ValueError:
                return None
    return None


def _dump(block: Any) -> dict[str, Any]:
    if hasattr(block, "model_dump"):
        return block.model_dump(exclude_none=True)
    return dict(block)


def _key(blocks: list[Any]) -> str:
    return json.dumps([_dump(b) for b in blocks], sort_keys=True, ensure_ascii=False, default=str)


class GeminiMessages:
    """Drop-in for `anthropic.Anthropic().beta.messages` backed by Gemini."""

    def __init__(self, api_key: str, models: list[str], thinking_level: str | None = "low",
                 request_timeout_s: float = 20.0, patience_s: float = 45.0, client: Any = None):
        if not models:
            raise ValueError("at least one Gemini model is required")
        self.models = list(models)
        self.thinking_level = thinking_level
        self.patience_s = patience_s
        self.request_timeout_s = request_timeout_s
        self.attempts: list[dict[str, Any]] = []  # every request: model, result, seconds (diagnostics)
        self.client = client or genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(timeout=int(request_timeout_s * 1000),
                                           retry_options=types.HttpRetryOptions(attempts=1)))
        self.current: str | None = None  # model that served the conversation so far
        self._originals: dict[str, tuple[str, types.Content]] = {}
        self.served_by: list[str] = []

    # ----------------------------------------------------------- request
    def create(self, **kwargs: Any) -> BetaMessage:
        system = kwargs.get("system")
        if isinstance(system, list):
            system = "\n\n".join(b["text"] for b in system if b.get("text"))
        tools = kwargs.get("tools") or []
        requested = kwargs.get("model") or ""
        deadline = time.time() + self.patience_s
        tried: list[str] = []
        while True:
            now = time.time()
            if now >= deadline:
                raise ModelCallFailed(f"No Gemini model answered within {self.patience_s:.0f}s "
                                      f"(tried: {', '.join(tried) or 'none'}).")
            model = self._next_model(requested)
            if model is None:  # every model is cooling down: wait for the first to come back
                time.sleep(min(2.0, max(0.1, deadline - now)))
                continue
            contents = self._contents(kwargs["messages"], model)
            config = self._config(system, tools, kwargs.get("max_tokens"), model,
                                  timeout_s=min(self.request_timeout_s, max(3.0, deadline - now)))
            t0 = time.time()
            try:
                resp = self.client.models.generate_content(model=model, contents=contents, config=config)
            except errors.APIError as e:
                code = getattr(e, "code", None) or 0
                text = str(e)
                self._log(model, str(code), t0, text[:240] if code == 429 else None)
                if code in (401, 403) or "API_KEY_INVALID" in text or "API key not valid" in text:
                    raise AgentUnavailable(f"Gemini rejected the API key ({code}). Check GEMINI_API_KEY in .env.") from e
                if code in _RETRYABLE or code == 404:
                    wait = _retry_delay(e) if code == 429 else None  # daily quota: hours, not seconds
                    _COOLDOWN_UNTIL[model] = time.time() + (wait or (600 if code == 404 else 20 if code == 503 else 45))
                    tried.append(f"{model} {code}")
                    continue
                raise ModelCallFailed(f"Gemini error {code} on {model}: {text[:300]}") from e
            except Exception as e:  # network errors, timeouts
                self._log(model, type(e).__name__, t0)
                _COOLDOWN_UNTIL[model] = time.time() + 45
                tried.append(f"{model} {type(e).__name__}")
                continue
            message = self._to_message(resp, model)
            if message is None:  # empty reply: ask again
                self._log(model, "empty", t0)
                tried.append(f"{model} empty")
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

    def _next_model(self, requested: str) -> str | None:
        now = time.time()
        for m in self._model_order(requested):
            if _COOLDOWN_UNTIL.get(m, 0) <= now:
                return m
        return None

    def _model_order(self, requested: str) -> list[str]:
        order = list(self.models)
        if requested.startswith("gemini") and requested in order:
            order.remove(requested)
            order.insert(0, requested)
        elif requested.startswith("gemini"):
            order.insert(0, requested)
        if self.current and self.current in order:
            order.remove(self.current)
            order.insert(0, self.current)
        return order

    def _config(self, system: str | None, tools: list[dict], max_tokens: int | None,
                model: str, timeout_s: float = 20.0) -> types.GenerateContentConfig:
        cfg: dict[str, Any] = {
            "http_options": types.HttpOptions(timeout=int(timeout_s * 1000),
                                              retry_options=types.HttpRetryOptions(attempts=1)),
            "system_instruction": system or None,
            "max_output_tokens": max_tokens or 8000,
            "automatic_function_calling": types.AutomaticFunctionCallingConfig(disable=True),
        }
        if tools:
            cfg["tools"] = [types.Tool(function_declarations=[
                types.FunctionDeclaration(name=t["name"], description=t.get("description", ""),
                                          parameters_json_schema=t["input_schema"]) for t in tools])]
        if self.thinking_level and model.startswith("gemini-3"):
            cfg["thinking_config"] = types.ThinkingConfig(thinking_level=self.thinking_level)
        return types.GenerateContentConfig(**cfg)

    def _contents(self, messages: list[dict[str, Any]], model: str) -> list[types.Content]:
        names: dict[str, str] = {}
        for m in messages:
            if m["role"] == "assistant" and isinstance(m["content"], list):
                for b in m["content"]:
                    d = _dump(b)
                    if d.get("type") == "tool_use":
                        names[d["id"]] = d["name"]
        out: list[types.Content] = []
        for m in messages:
            if m["role"] == "assistant":
                content = self._assistant_content(m["content"], model)
            else:
                content = types.Content(role="user", parts=self._user_parts(m["content"], names))
            if not content.parts:
                continue
            if out and out[-1].role == content.role:  # Gemini wants alternating turns
                out[-1] = types.Content(role=content.role, parts=list(out[-1].parts) + list(content.parts))
            else:
                out.append(content)
        return out

    def _assistant_content(self, blocks: Any, model: str) -> types.Content:
        if isinstance(blocks, str):
            return types.Content(role="model", parts=[types.Part(text=blocks)])
        original = self._originals.get(_key(blocks))
        if original and original[0] == model:
            return original[1]
        parts = []
        for b in blocks:
            d = _dump(b)
            if d.get("type") == "text" and d.get("text"):
                parts.append(types.Part(text=d["text"]))
            elif d.get("type") == "tool_use":
                parts.append(types.Part(
                    function_call=types.FunctionCall(id=d["id"], name=d["name"], args=d.get("input") or {}),
                    thought_signature=SKIP_SIGNATURE))
        return types.Content(role="model", parts=parts)

    @staticmethod
    def _user_parts(content: Any, names: dict[str, str]) -> list[types.Part]:
        if isinstance(content, str):
            return [types.Part(text=content)] if content else []
        parts = []
        for item in content:
            d = _dump(item)
            if d.get("type") == "tool_result":
                raw = d.get("content")
                if isinstance(raw, list):
                    raw = " ".join(x.get("text", "") for x in raw if isinstance(x, dict))
                try:
                    payload = json.loads(raw) if isinstance(raw, str) else raw
                except ValueError:
                    payload = {"result": raw}
                if not isinstance(payload, dict):
                    payload = {"result": payload}
                parts.append(types.Part(function_response=types.FunctionResponse(
                    id=d["tool_use_id"], name=names.get(d["tool_use_id"], "tool"), response=payload)))
            elif d.get("type") == "text" and d.get("text"):
                parts.append(types.Part(text=d["text"]))
        return parts

    # ---------------------------------------------------------- response
    def _to_message(self, resp: Any, model: str) -> BetaMessage | None:
        u = getattr(resp, "usage_metadata", None)
        prompt = int(getattr(u, "prompt_token_count", 0) or 0)
        cached = int(getattr(u, "cached_content_token_count", 0) or 0)
        usage = {"input_tokens": max(0, prompt - cached),
                 "output_tokens": int(getattr(u, "candidates_token_count", 0) or 0)
                 + int(getattr(u, "thoughts_token_count", 0) or 0),
                 "cache_read_input_tokens": cached, "cache_creation_input_tokens": 0}
        base = {"id": f"msg_{uuid.uuid4().hex[:16]}", "type": "message", "role": "assistant", "model": model,
                "stop_sequence": None, "usage": usage}

        feedback = getattr(resp, "prompt_feedback", None)
        candidates = getattr(resp, "candidates", None) or []
        if (feedback is not None and getattr(feedback, "block_reason", None)) or not candidates:
            if feedback is not None and getattr(feedback, "block_reason", None):
                return BetaMessage.model_validate({**base, "content": [], "stop_reason": "refusal"})
            return None
        cand = candidates[0]
        reason = getattr(getattr(cand, "finish_reason", None), "name", "STOP")
        if reason in _REFUSAL_REASONS:
            return BetaMessage.model_validate({**base, "content": [], "stop_reason": "refusal"})

        blocks: list[dict[str, Any]] = []
        for p in (cand.content.parts if cand.content and cand.content.parts else []):
            if getattr(p, "thought", False):
                continue
            if p.function_call is not None:
                fc = p.function_call
                if not fc.id:
                    fc.id = f"call_{uuid.uuid4().hex[:16]}"  # keep the id in the stored original too
                blocks.append({"type": "tool_use", "id": fc.id, "name": fc.name, "input": dict(fc.args or {})})
            elif p.text and p.text.strip():
                blocks.append({"type": "text", "text": p.text.strip()})
        if not blocks:
            return None
        has_tools = any(b["type"] == "tool_use" for b in blocks)
        stop = "tool_use" if has_tools else ("max_tokens" if reason == "MAX_TOKENS" else "end_turn")
        message = BetaMessage.model_validate({**base, "content": blocks, "stop_reason": stop})
        self._originals[_key(list(message.content))] = (model, cand.content)
        return message
