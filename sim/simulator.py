"""LLM-played retailer for automated scenario testing."""
from __future__ import annotations

from typing import Any

from app.agent.session import fallback_params

SIM_SYSTEM = """\
You are role-playing a retailer who receives a phone call from a sales agent. This is a test of the agent, so \
stay in character and follow your script.

Your script: {persona}

Store on record: {store}, {city}. Preferred language: {language}.

Rules:
- Reply with only what you would say on the phone: one or two short sentences, the way a busy Indian shopkeeper \
talks. No narration, no stage directions, no quotation marks.
- Use the language and script your script asks for (Hindi and Marathi in Devanagari, Tamil in Tamil script, \
Telugu in Telugu script, Gujarati in Gujarati script, English in Latin script).
- Do not help the agent or volunteer information your script does not ask you to share. If the agent asks \
something your script does not cover, answer briefly and naturally in character.
- When the call is over (the agent has said goodbye, or you have nothing more to say), reply with exactly [HANGUP] and nothing else. Never put [HANGUP] after a sentence: when you agree, confirm or refuse, say so and wait for the agent's answer.
"""


class RetailerSimulator:
    def __init__(self, llm: Any, model: str, persona: str, store: str, city: str, language: str):
        self.llm = llm
        self.model = model
        self.system = SIM_SYSTEM.format(persona=persona, store=store, city=city, language=language)
        self.messages: list[dict[str, Any]] = []
        self.usage = {"input_tokens": 0, "output_tokens": 0, "cache_read_input_tokens": 0,
                      "cache_creation_input_tokens": 0}

    def reply(self, agent_text: str) -> str:
        self.messages.append({"role": "user", "content": agent_text or "(the agent is silent)"})
        response = self.llm.create(
            model=self.model,
            max_tokens=4000,
            system=self.system,
            messages=self.messages,
            cache_control={"type": "ephemeral"},
            output_config={"effort": "low"},
            **fallback_params(self.model),
        )
        self.messages.append({"role": "assistant", "content": list(response.content)})
        u = getattr(response, "usage", None)
        if u is not None:
            for k in self.usage:
                self.usage[k] += int(getattr(u, k, 0) or 0)
        if response.stop_reason == "refusal":
            return "[HANGUP]"
        text = " ".join(b.text for b in response.content if getattr(b, "type", "") == "text").strip()
        return text or "[HANGUP]"
