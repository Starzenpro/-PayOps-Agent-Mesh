"""
LLM narrative provider — Claude/Anthropic in production, deterministic
local templating in dev/CI.

Every agent in this repo produces *both* a structured result (matches,
exceptions, KPIs — computed deterministically, never by the LLM) and a
short natural-language narrative on top of it. Keeping the numbers
LLM-free and only delegating the write-up matters for a payments
context: reconciliation outcomes must be reproducible and auditable,
not subject to model variance.
"""
from __future__ import annotations

from abc import ABC, abstractmethod

from app.config import get_settings

settings = get_settings()


class NarrativeProvider(ABC):
    @abstractmethod
    def narrate(self, system: str, prompt: str, max_tokens: int = 500) -> str:
        ...


class ClaudeProvider(NarrativeProvider):
    def __init__(self) -> None:
        import anthropic

        self._client = anthropic.Anthropic(api_key=settings.anthropic_api_key)

    def narrate(self, system: str, prompt: str, max_tokens: int = 500) -> str:
        resp = self._client.messages.create(
            model=settings.anthropic_model,
            max_tokens=max_tokens,
            system=system,
            messages=[{"role": "user", "content": prompt}],
        )
        return "".join(block.text for block in resp.content if block.type == "text")


class LocalTemplateProvider(NarrativeProvider):
    """
    Deterministic fallback: turns the structured facts already present in
    the prompt into a plain sentence, without calling out to any model.
    Good enough to prove the pipeline end-to-end in CI, and useful as a
    fixture for testing the agents' *plumbing* independently of LLM
    output variance.
    """

    def narrate(self, system: str, prompt: str, max_tokens: int = 500) -> str:
        lines = [ln.strip() for ln in prompt.splitlines() if ln.strip()]
        headline = lines[0] if lines else "No input provided."
        facts = lines[1:4]
        body = " ".join(facts)
        return f"[local-narrative-fallback] {headline} {body}".strip()


def get_narrative_provider() -> NarrativeProvider:
    if settings.anthropic_configured:
        try:
            return ClaudeProvider()
        except Exception:  # noqa: BLE001 - deliberate: any SDK/auth failure
            # should degrade the write-up, not take down the pipeline.
            return LocalTemplateProvider()
    return LocalTemplateProvider()
