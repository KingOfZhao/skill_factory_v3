"""sf3.llm.base — LLMProvider Protocol + shared types.

Plan §2: every provider implements the same surface:
  - chat(messages, **kw) → LLMResponse
  - embed(text)          → list[float]   (NEURAL_REPR dims)
  - score(prompt)        → float in [0..10]   (DeepSeek-style relevance score)
  - balance()            → float (used by `sf3 doctor --llm`)
  - health_check()       → bool

The mock branch: when ``SF3_LLM_MOCK=1`` or no API key is configured, the
provider returns deterministic responses derived from SHA-256 of the input.
This keeps Sprint 2+ tests fully offline.
"""

from __future__ import annotations

from typing import Literal, Protocol, runtime_checkable

from pydantic import BaseModel, Field

# ---------------------------------------------------------------------------
# Public types
# ---------------------------------------------------------------------------

Role = Literal["system", "user", "assistant", "tool"]

ProviderName = Literal[
    "deepseek",   # default, plan §2
    "openai",
    "anthropic",
    "glm",
    "qwen",
    "ollama",     # local fallback (qwen:14b pre-pulled, plan §6 Sprint 2)
    "mock",       # deterministic offline placeholder
]


class Message(BaseModel):
    """A single chat-format message."""

    role: Role
    content: str


class LLMResponse(BaseModel):
    """A normalized provider response."""

    text: str = Field(..., description="The generated text.")
    provider: ProviderName = Field(..., description="Which provider produced it.")
    model: str = Field(default="", description="Which model name (e.g. deepseek-chat).")
    finish_reason: str = Field(default="stop", description="stop | length | error | mock.")
    prompt_tokens: int = Field(default=0, ge=0)
    completion_tokens: int = Field(default=0, ge=0)
    total_tokens: int = Field(default=0, ge=0)
    latency_ms: float = Field(default=0.0, ge=0.0)
    cached: bool = Field(default=False, description="True if served from local cache.")

    model_config = {"extra": "forbid"}


class LLMError(Exception):
    """Base exception raised by any provider on failure."""

    def __init__(
        self,
        message: str,
        *,
        provider: ProviderName | None = None,
        recoverable: bool = True,
    ) -> None:
        super().__init__(message)
        self.provider = provider
        self.recoverable = recoverable


# ---------------------------------------------------------------------------
# The Protocol every provider implements
# ---------------------------------------------------------------------------


@runtime_checkable
class LLMProvider(Protocol):
    """Uniform LLM-provider surface (plan §2).

    Implementations live in `sf3/llm/{deepseek,openai,anthropic,glm,qwen,ollama,mock}.py`.
    The factory (`sf3.llm.registry.get_provider`) handles env-based selection
    and Sprint-2 auto-fallback (DeepSeek → Ollama → Mock).
    """

    name: ProviderName
    model: str

    def chat(
        self,
        messages: list[Message] | list[dict],
        *,
        temperature: float = 0.7,
        max_tokens: int = 2048,
        **kwargs: object,
    ) -> LLMResponse:
        ...  # pragma: no cover

    def embed(self, text: str, *, dim: int = 384) -> list[float]:
        ...  # pragma: no cover

    def score(
        self,
        prompt: str,
        *,
        scale: tuple[float, float] = (0.0, 10.0),
    ) -> float:
        ...  # pragma: no cover

    def balance(self) -> float:
        """Remaining balance / quota in provider-specific units (CNY for DeepSeek)."""
        ...  # pragma: no cover

    def health_check(self) -> bool:
        """True iff a small probe round-trip succeeds within ~3s."""
        ...  # pragma: no cover
