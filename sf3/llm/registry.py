"""sf3.llm.registry — provider factory + Sprint 2 auto-fallback chain.

Plan §6 Sprint 2 blocking-condition (integrated remediation):
    DeepSeek limits / quota dies → registry auto-falls-back to Ollama
    Ollama down                  → registry auto-falls-back to MockProvider
    User explicitly opts-in      → ``SF3_LLM_PROVIDER=openai|anthropic|glm|qwen``

Public API
----------
- :func:`get_provider`     — return the active provider, honouring env config.
- :func:`list_providers`   — list every registered provider name.
- :func:`register_provider`— let tests/scripts swap implementations.
"""

from __future__ import annotations

import os
from collections.abc import Callable

from sf3.llm.anthropic import AnthropicProvider
from sf3.llm.base import LLMProvider, ProviderName
from sf3.llm.deepseek import DeepSeekProvider
from sf3.llm.glm import GLMProvider
from sf3.llm.mock import MockProvider
from sf3.llm.ollama import OllamaProvider
from sf3.llm.openai import OpenAIProvider
from sf3.llm.qwen import QwenProvider

# ---------------------------------------------------------------------------
# Default factories — easy to monkeypatch in tests
# ---------------------------------------------------------------------------

ProviderFactory = Callable[[], LLMProvider]

_FACTORIES: dict[ProviderName, ProviderFactory] = {
    "deepseek": lambda: DeepSeekProvider(),
    "openai": lambda: OpenAIProvider(),
    "anthropic": lambda: AnthropicProvider(),
    "glm": lambda: GLMProvider(),
    "qwen": lambda: QwenProvider(),
    "ollama": lambda: OllamaProvider(),
    "mock": lambda: MockProvider(),
}

# Sprint 2 fallback chain (integrated remediation, plan §6).
_FALLBACK_CHAIN: tuple[ProviderName, ...] = ("deepseek", "ollama", "mock")


def list_providers() -> list[ProviderName]:
    """Return all registered provider names."""
    return list(_FACTORIES.keys())


def register_provider(name: ProviderName, factory: ProviderFactory) -> None:
    """Replace or add a provider factory (mainly for tests)."""
    _FACTORIES[name] = factory


def get_provider(name: ProviderName | None = None, *, allow_fallback: bool = True) -> LLMProvider:
    """Return an LLMProvider, honouring SF3_LLM_PROVIDER + auto-fallback.

    Resolution order
    ----------------
    1. ``name`` argument, if given.
    2. ``SF3_LLM_PROVIDER`` env var.
    3. The Sprint-2 fallback chain: deepseek → ollama → mock.

    When ``allow_fallback=True`` (default) and the chosen provider's
    ``health_check()`` reports unhealthy, the registry walks the fallback chain.
    Tests can pass ``allow_fallback=False`` to lock to one backend.
    """
    requested: ProviderName | None = name or _env_provider()

    if requested is not None:
        provider = _build(requested)
        if provider.health_check() or not allow_fallback:
            return provider
        # Fall through into the fallback chain.

    # Walk the Sprint 2 fallback chain (DeepSeek → Ollama → Mock).
    last_error: Exception | None = None
    for candidate in _FALLBACK_CHAIN:
        try:
            provider = _build(candidate)
            if provider.health_check():
                return provider
        except Exception as exc:  # pragma: no cover — defensive
            last_error = exc
    # In the worst case, the mock provider is always available.
    if last_error is not None:
        # We never let this raise; mock should always succeed.
        pass
    return _build("mock")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _env_provider() -> ProviderName | None:
    """Read SF3_LLM_PROVIDER from env, validating against the registry."""
    raw = os.environ.get("SF3_LLM_PROVIDER", "").strip().lower()
    if not raw:
        return None
    if raw not in _FACTORIES:
        return None
    return raw  # type: ignore[return-value]


def _build(name: ProviderName) -> LLMProvider:
    factory = _FACTORIES.get(name)
    if factory is None:
        raise KeyError(f"unknown LLM provider: {name!r}")
    return factory()
