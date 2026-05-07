"""sf3.llm.openai — OpenAI provider stub (Sprint 2 placeholder).

For now this defers to MockProvider so the registry surface is complete and
``sf3 doctor --llm`` enumerates every backend. A full HTTPX client lands in
Sprint 8 if/when needed (DeepSeek covers the bulk of v3 production).
"""

from __future__ import annotations

import os

from sf3.llm.base import LLMResponse, Message
from sf3.llm.mock import MockProvider


class OpenAIProvider:
    """OpenAI provider — Sprint 2 mock-backed placeholder."""

    name = "openai"

    def __init__(self, *, model: str = "gpt-4o-mini") -> None:
        self.model = model
        self.api_key = os.environ.get("OPENAI_API_KEY", "")
        self._mock = MockProvider()

    def chat(self, messages: list[Message] | list[dict], **kw: object) -> LLMResponse:  # noqa: ANN001
        r = self._mock.chat(messages, **kw)  # type: ignore[arg-type]
        return r.model_copy(update={"provider": "mock", "model": f"{self.name}→mock"})

    def embed(self, text: str, *, dim: int = 384) -> list[float]:
        return self._mock.embed(text, dim=dim)

    def score(self, prompt: str, *, scale: tuple[float, float] = (0.0, 10.0)) -> float:
        return self._mock.score(prompt, scale=scale)

    def balance(self) -> float:
        return float("inf") if not self.api_key else 0.0

    def health_check(self) -> bool:
        return bool(self.api_key)  # we don't actually probe the network in Sprint 2
