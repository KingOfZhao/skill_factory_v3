"""sf3.llm.glm — Zhipu GLM provider stub (Sprint 2)."""

from __future__ import annotations

import os

from sf3.llm.base import LLMResponse, Message
from sf3.llm.mock import MockProvider


class GLMProvider:
    name = "glm"

    def __init__(self, *, model: str = "glm-4-flash") -> None:
        self.model = model
        self.api_key = os.environ.get("GLM_API_KEY", "")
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
        return bool(self.api_key)
