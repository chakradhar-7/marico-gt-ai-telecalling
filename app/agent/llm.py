"""Builds the language-model client for the configured provider (see app/config.py)."""
from __future__ import annotations

import os
from typing import Any

import anthropic

from ..config import Settings
from .errors import AgentUnavailable


def make_llm(settings: Settings, role: str = "agent", patience_s: float | None = None) -> Any:
    """A Messages-API-shaped client: `.create(**kwargs)` returns an Anthropic-style message.

    role "agent" serves the call; role "simulator" plays the retailer in scenario tests.
    """
    if settings.agent_provider == "sarvam":
        key = os.environ.get("SARVAM_API_KEY", "").strip()
        if not key:
            raise AgentUnavailable("AGENT_PROVIDER is sarvam but SARVAM_API_KEY is empty. Add it to .env and restart.")
        from .sarvam_llm import SarvamMessages
        models = settings.sarvam_models if role == "agent" else settings.sarvam_simulator_models
        effort = settings.agent_effort if role == "agent" else "low"
        patience = patience_s or float(os.environ.get("SARVAM_PATIENCE_S", "45"))
        return SarvamMessages(api_key=key, models=list(models), reasoning_effort=effort, patience_s=patience)
    if settings.agent_provider == "gemini":
        key = os.environ.get("GEMINI_API_KEY", "").strip()
        if not key:
            raise AgentUnavailable("AGENT_PROVIDER is gemini but GEMINI_API_KEY is empty. Add it to .env and restart.")
        from .gemini_llm import GeminiMessages  # imported only when used
        models = settings.gemini_models if role == "agent" else settings.gemini_simulator_models
        effort = settings.agent_effort if settings.agent_effort in ("low", "medium", "high") else "low"
        # A live call gives up after GEMINI_PATIENCE_S; the scenario runner passes a longer wait.
        patience = patience_s or float(os.environ.get("GEMINI_PATIENCE_S", "45"))
        return GeminiMessages(api_key=key, models=list(models), thinking_level=effort, patience_s=patience)
    return anthropic.Anthropic().beta.messages
