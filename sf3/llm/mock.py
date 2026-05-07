"""sf3.llm.mock — deterministic offline LLM provider.

Used as the final fallback when DeepSeek and Ollama are both unreachable
(plan §6 Sprint 2 blocking-condition table). Tests also use this branch so
the full pipeline runs offline + reproducibly.

All outputs are derived from `hashlib.sha256(prompt)` so the same input
always yields the same output. This is the same trick used by Sprint 1's
`_derive_neural_repr` placeholder in `sf3/cli/skill.py`.
"""

from __future__ import annotations

import hashlib
import json
import struct
import time
from collections.abc import Iterable

from sf3.llm.base import LLMResponse, Message


class MockProvider:
    """Deterministic, network-free LLM provider."""

    name = "mock"
    model = "mock-deterministic"

    def __init__(self, *, simulate_latency_ms: float = 0.5) -> None:
        self._latency = simulate_latency_ms

    # ── Internals ───────────────────────────────────────────────

    @staticmethod
    def _digest(text: str) -> bytes:
        """SHA-256 of input text."""
        return hashlib.sha256(text.encode("utf-8")).digest()

    @staticmethod
    def _normalize(messages: list[Message] | list[dict]) -> str:
        """Concatenate message contents in order to form a single prompt."""
        chunks: list[str] = []
        for m in messages:
            if isinstance(m, Message):
                chunks.append(f"[{m.role}] {m.content}")
            else:
                chunks.append(f"[{m.get('role', 'user')}] {m.get('content', '')}")
        return "\n".join(chunks)

    # ── Public LLMProvider surface ──────────────────────────────

    def chat(
        self,
        messages: list[Message] | list[dict],
        *,
        temperature: float = 0.7,  # noqa: ARG002
        max_tokens: int = 2048,    # noqa: ARG002
        **kwargs: object,           # noqa: ARG002
    ) -> LLMResponse:
        start = time.perf_counter()
        prompt = self._normalize(messages)
        digest = self._digest(prompt)
        # Build a short, deterministic mock answer
        answer = (
            f"[MOCK] derived={digest.hex()[:16]} "
            f"len_in={len(prompt)} "
            f"summary='{prompt[:80].strip()}...'"
        )
        latency = (time.perf_counter() - start) * 1000.0 + self._latency
        return LLMResponse(
            text=answer,
            provider=self.name,
            model=self.model,
            finish_reason="mock",
            prompt_tokens=len(prompt) // 4,
            completion_tokens=len(answer) // 4,
            total_tokens=(len(prompt) + len(answer)) // 4,
            latency_ms=latency,
            cached=False,
        )

    def embed(self, text: str, *, dim: int = 384) -> list[float]:
        """Reproduce Sprint 1's tanh-squash float derivation."""
        if dim < 1:
            raise ValueError("dim must be >= 1")
        needed_bytes = dim * 4
        chunks: list[bytes] = []
        counter = 0
        seed = text.encode("utf-8")
        while sum(len(c) for c in chunks) < needed_bytes:
            chunks.append(hashlib.sha256(seed + counter.to_bytes(4, "little")).digest())
            counter += 1
        blob = b"".join(chunks)[:needed_bytes]
        out: list[float] = []
        for i in range(dim):
            (raw,) = struct.unpack_from("<f", blob, i * 4)
            if raw != raw or raw in (float("inf"), float("-inf")):
                raw = 0.0
            out.append(raw / (1.0 + abs(raw)))
        return out

    def score(
        self,
        prompt: str,
        *,
        scale: tuple[float, float] = (0.0, 10.0),
    ) -> float:
        """Map SHA-256 prefix into [low..high] deterministically."""
        low, high = scale
        if high <= low:
            raise ValueError("scale[1] must be > scale[0]")
        digest = self._digest(prompt)
        n = int.from_bytes(digest[:8], "big")
        frac = (n & 0xFFFFFFFF) / float(0xFFFFFFFF)
        return low + frac * (high - low)

    def balance(self) -> float:
        return float("inf")  # mock has unlimited fake quota

    def health_check(self) -> bool:
        return True


# ---------------------------------------------------------------------------
# Convenience
# ---------------------------------------------------------------------------


def mock_extract_skill_spec(prompt: str) -> dict:
    """Mock backend for `factory.neuro_symbolic_gen` (Sprint 3).

    Returns a dict with the same shape as the DeepSeek prompt would, fully
    derived from `prompt` so tests are deterministic.
    """
    digest = hashlib.sha256(prompt.encode("utf-8")).hexdigest()
    skill_id = digest[:8].upper()
    return {
        "id": skill_id,
        "content": f"Skill derived from '{prompt[:60]}'",
        "neural_repr": MockProvider().embed(prompt, dim=384),
        "pre": {"input": prompt[:32]},
        "post": {"derived_skill_id": skill_id, "topic": prompt[:32]},
    }


def mock_validate_causality(spec: dict) -> dict:
    """Mock backend for the neuro-symbolic verifier (Sprint 3).

    Score = ratio of digit chars in the SHA-256 of the spec, clamped to [0, 1].
    """
    serialized = json.dumps(spec, sort_keys=True, default=str)
    digest = hashlib.sha256(serialized.encode("utf-8")).hexdigest()
    digit_count = sum(1 for c in digest if c.isdigit())
    score = min(1.0, digit_count / max(1, len(digest)) * 1.6)  # bias upward
    return {
        "score": score,
        "conflict_free": score > 0.4,
        "log": f"mock-causality-check digest={digest[:16]} score={score:.3f}",
    }


def chunked_join(items: Iterable[str], *, sep: str = "\n") -> str:
    """Tiny utility used by harvester tests."""
    return sep.join(items)
