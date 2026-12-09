"""Runtime settings, read from environment variables with sensible defaults.

Everything that a deployment would tune (model, effort, data source, persona,
business thresholds) lives here so that the business logic modules stay pure.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load_env_file(path: Path | None = None) -> None:
    """Load KEY=VALUE lines from the project's .env into the environment.

    Values already set in the environment win, and empty values are ignored, so
    `export X=...` in a shell still overrides the file.
    """
    path = path or ROOT / ".env"
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key, value = key.strip().removeprefix("export ").strip(), value.strip().strip('"').strip("'")
        if key and value and not os.environ.get(key):
            os.environ[key] = value


def _env(name: str, default: str) -> str:
    value = os.environ.get(name, "").strip()
    return value or default


def _list(name: str, default: str) -> tuple[str, ...]:
    return tuple(x.strip() for x in _env(name, default).split(",") if x.strip())


def resolve_agent_provider() -> str:
    """'sarvam', 'anthropic' or 'gemini'. AGENT_PROVIDER wins; otherwise whichever key is present (Sarvam first)."""
    choice = _env("AGENT_PROVIDER", "auto").lower()
    if choice in ("anthropic", "claude"):
        return "anthropic"
    if choice in ("sarvam", "gemini"):
        return choice
    if os.environ.get("SARVAM_API_KEY"):
        return "sarvam"
    if os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"):
        return "anthropic"
    if os.environ.get("GEMINI_API_KEY"):
        return "gemini"
    return "anthropic"


def resolve_speech_provider() -> str:
    choice = _env("SPEECH_PROVIDER", "auto").lower()
    if choice in ("sarvam", "browser"):
        return choice
    return "sarvam" if os.environ.get("SARVAM_API_KEY") else "browser"


# sarvam-105b reasons before answering (effort from AGENT_EFFORT); -conversations is the fast voice variant.
SARVAM_DEFAULT_MODELS = "sarvam-105b,sarvam-105b-conversations"
SARVAM_DEFAULT_SIM_MODELS = "sarvam-105b,sarvam-105b-conversations"
GEMINI_DEFAULT_MODELS = "gemini-3.5-flash,gemini-3.6-flash,gemini-3.8-flash,gemini-3.7-flash,gemini-3.5-flash-lite"
GEMINI_DEFAULT_SIM_MODELS = "gemini-3.1-flash-lite,gemini-3.5-flash-lite"


@dataclass(frozen=True)
class Settings:
    # Data and persistence
    data_path: Path
    db_path: Path
    outputs_dir: Path
    # Optional override for the business "today". By default the as-of date is
    # derived from the dataset (inventory snapshot date), see DataStore.as_of.
    as_of_date: str | None

    # Conversational AI
    agent_model: str
    agent_effort: str
    agent_max_tokens: int
    simulator_model: str
    persona_name: str

    # Business thresholds (documented in docs/SOLUTION.md, section C)
    delivery_lead_days: int
    low_stock_threshold: int
    max_replenishment_prompts: int
    large_qty_multiple: float
    review_order_value_multiple: float
    concurrent_lines: int
    avg_call_minutes: float

    # Provider choice (see README): Sarvam, Claude or Gemini for the agent; Sarvam or the browser for speech
    agent_provider: str = "anthropic"
    sarvam_models: tuple[str, ...] = ()
    sarvam_simulator_models: tuple[str, ...] = ()
    gemini_models: tuple[str, ...] = ()
    gemini_simulator_models: tuple[str, ...] = ()
    speech_provider: str = "browser"
    sarvam_stt_model: str = "saaras:v4"
    sarvam_stt_mode: str = "codemix"
    sarvam_tts_model: str = "bulbul:v3"
    sarvam_speaker: str = "priya"
    sarvam_pace: float = 1.0


def load_settings() -> Settings:
    load_env_file()
    provider = resolve_agent_provider()
    gemini_models = _list("GEMINI_MODELS", GEMINI_DEFAULT_MODELS)
    gemini_sim_models = _list("GEMINI_SIMULATOR_MODELS", GEMINI_DEFAULT_SIM_MODELS)
    sarvam_models = _list("SARVAM_MODELS", SARVAM_DEFAULT_MODELS)
    sarvam_sim_models = _list("SARVAM_SIMULATOR_MODELS", SARVAM_DEFAULT_SIM_MODELS)
    if provider == "sarvam":
        agent_model, simulator_model = sarvam_models[0], sarvam_sim_models[0]
    elif provider == "gemini":
        agent_model, simulator_model = gemini_models[0], gemini_sim_models[0]
    else:
        agent_model = _env("AGENT_MODEL", "claude-opus-5-5")
        simulator_model = _env("SIMULATOR_MODEL", "claude-opus-5-5")
    return Settings(
        data_path=Path(_env("MARICO_DATA_PATH", str(ROOT / "data" / "Marico_Synthetic_Data.xlsx"))),
        db_path=Path(_env("MARICO_DB_PATH", str(ROOT / "outputs" / "ops.sqlite3"))),
        outputs_dir=Path(_env("MARICO_OUTPUTS_DIR", str(ROOT / "outputs"))),
        as_of_date=os.environ.get("MARICO_AS_OF_DATE") or None,
        agent_model=agent_model,
        agent_effort=_env("AGENT_EFFORT", "low"),
        agent_max_tokens=int(_env("AGENT_MAX_TOKENS", "8000")),
        simulator_model=simulator_model,
        persona_name=_env("AGENT_PERSONA_NAME", "Asha"),
        delivery_lead_days=int(_env("DELIVERY_LEAD_DAYS", "2")),
        low_stock_threshold=int(_env("LOW_STOCK_THRESHOLD", "15")),
        max_replenishment_prompts=int(_env("MAX_REPLENISHMENT_PROMPTS", "3")),
        large_qty_multiple=float(_env("LARGE_QTY_MULTIPLE", "3")),
        review_order_value_multiple=float(_env("REVIEW_ORDER_VALUE_MULTIPLE", "3")),
        concurrent_lines=int(_env("CONCURRENT_LINES", "5")),
        avg_call_minutes=float(_env("AVG_CALL_MINUTES", "3")),
        agent_provider=provider,
        sarvam_models=sarvam_models,
        sarvam_simulator_models=sarvam_sim_models,
        gemini_models=gemini_models,
        gemini_simulator_models=gemini_sim_models,
        speech_provider=resolve_speech_provider(),
        sarvam_stt_model=_env("SARVAM_STT_MODEL", "saaras:v4"),
        sarvam_stt_mode=_env("SARVAM_STT_MODE", "codemix"),
        sarvam_tts_model=_env("SARVAM_TTS_MODEL", "bulbul:v3"),
        sarvam_speaker=_env("SARVAM_SPEAKER", "priya"),
        sarvam_pace=float(_env("SARVAM_PACE", "1.0")),
    )
