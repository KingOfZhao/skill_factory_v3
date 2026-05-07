"""sf3.llm — LLM provider abstraction (L2).

Plan §2 / §6 Sprint 2: a single Protocol (`LLMProvider`) covers all 6 backends:
DeepSeek (default, China-friendly + cheap), OpenAI, Anthropic, GLM, Qwen, and
Ollama (local fallback for offline / rate-limit / quota-exhausted scenarios).

Plan §6 Sprint 2 acceptance: ``sf3 doctor --llm`` should be able to probe each
provider for reachability + balance, and ``factory.neuro_symbolic_gen`` (Sprint
3) should auto-fallback DeepSeek → Ollama → Mock when DeepSeek is unavailable.
"""

from sf3.llm.base import (
    LLMError,
    LLMProvider,
    LLMResponse,
    Message,
    ProviderName,
    Role,
)
from sf3.llm.registry import get_provider, list_providers, register_provider

__all__ = [
    "LLMError",
    "LLMProvider",
    "LLMResponse",
    "Message",
    "ProviderName",
    "Role",
    "get_provider",
    "list_providers",
    "register_provider",
]
