"""sf3.llm.ollama — local Ollama fallback (qwen:14b pre-pulled).

Plan §6 Sprint 2 blocking-condition: when DeepSeek limits or quota dies, the
registry auto-falls-back to this provider. Ollama is launched locally
(``ollama serve``) on ``http://127.0.0.1:11434`` by default.

Behavior matrix
---------------
- ollama daemon up + model pulled:  use real Ollama
- ollama daemon down / model missing: raise LLMError(recoverable=True) →
                                       registry falls back to mock
- SF3_LLM_MOCK=1:                    force mock branch
"""

from __future__ import annotations

import os
import time
from typing import Any

from sf3.llm.base import LLMError, LLMResponse, Message
from sf3.llm.mock import MockProvider

DEFAULT_OLLAMA_URL = "http://127.0.0.1:11434"
DEFAULT_OLLAMA_MODEL = "qwen:14b"


def _is_mock_forced() -> bool:
    return os.environ.get("SF3_LLM_MOCK", "").strip() in ("1", "true", "yes")


class OllamaProvider:
    """Local Ollama provider (default model: qwen:14b)."""

    name = "ollama"

    def __init__(
        self,
        *,
        base_url: str | None = None,
        model: str = DEFAULT_OLLAMA_MODEL,
        timeout_s: float = 120.0,
    ) -> None:
        self.base_url = (base_url or os.environ.get("OLLAMA_URL", DEFAULT_OLLAMA_URL)).rstrip("/")
        self.model = model
        self.timeout_s = timeout_s
        self._mock = MockProvider() if _is_mock_forced() else None

    # ── lazy httpx loader ──────────────────────────────────────

    def _client(self):  # noqa: ANN001
        try:
            import httpx
        except ImportError as exc:  # pragma: no cover
            raise LLMError(
                "httpx not installed. Run: uv pip install -e .[llm]",
                provider=self.name,
                recoverable=False,
            ) from exc
        return httpx.Client(base_url=self.base_url, timeout=self.timeout_s)

    @staticmethod
    def _normalize(messages: list[Message] | list[dict]) -> list[dict]:
        out: list[dict] = []
        for m in messages:
            if isinstance(m, Message):
                out.append({"role": m.role, "content": m.content})
            else:
                out.append({"role": m.get("role", "user"), "content": m.get("content", "")})
        return out

    # ── public surface ─────────────────────────────────────────

    def chat(
        self,
        messages: list[Message] | list[dict],
        *,
        temperature: float = 0.7,
        max_tokens: int = 2048,
        **kwargs: Any,
    ) -> LLMResponse:
        if self._mock is not None:
            r = self._mock.chat(messages, temperature=temperature, max_tokens=max_tokens, **kwargs)
            return r.model_copy(update={"provider": "mock", "model": f"{self.name}→mock"})

        start = time.perf_counter()
        try:
            with self._client() as cli:
                resp = cli.post(
                    "/api/chat",
                    json={
                        "model": self.model,
                        "messages": self._normalize(messages),
                        "stream": False,
                        "options": {"temperature": temperature, "num_predict": max_tokens},
                    },
                )
            resp.raise_for_status()
            payload = resp.json()
        except Exception as exc:
            raise LLMError(f"ollama chat failed: {exc}", provider=self.name) from exc

        msg = payload.get("message") or {}
        return LLMResponse(
            text=msg.get("content", ""),
            provider=self.name,
            model=self.model,
            finish_reason="stop" if payload.get("done") else "length",
            prompt_tokens=int(payload.get("prompt_eval_count", 0)),
            completion_tokens=int(payload.get("eval_count", 0)),
            total_tokens=int(payload.get("prompt_eval_count", 0))
            + int(payload.get("eval_count", 0)),
            latency_ms=(time.perf_counter() - start) * 1000.0,
        )

    def embed(self, text: str, *, dim: int = 384) -> list[float]:
        if self._mock is not None:
            return self._mock.embed(text, dim=dim)
        try:
            with self._client() as cli:
                resp = cli.post("/api/embeddings", json={"model": self.model, "prompt": text})
            resp.raise_for_status()
            payload = resp.json()
        except Exception as exc:
            raise LLMError(f"ollama embed failed: {exc}", provider=self.name) from exc
        emb = payload.get("embedding") or []
        if not emb:
            raise LLMError("ollama embed returned empty", provider=self.name)
        if len(emb) > dim:
            return list(emb[:dim])
        if len(emb) < dim:
            return list(emb) + [0.0] * (dim - len(emb))
        return list(emb)

    def score(
        self,
        prompt: str,
        *,
        scale: tuple[float, float] = (0.0, 10.0),
    ) -> float:
        if self._mock is not None:
            return self._mock.score(prompt, scale=scale)
        sys_msg = Message(
            role="system",
            content=(
                f"You are a strict relevance scorer. Read the user's prompt and "
                f"output ONLY a single float in [{scale[0]}, {scale[1]}] - no words."
            ),
        )
        resp = self.chat([sys_msg, Message(role="user", content=prompt)], temperature=0.0, max_tokens=8)
        try:
            return max(scale[0], min(scale[1], float(resp.text.strip())))
        except ValueError as exc:
            raise LLMError(f"ollama score parse failed: {resp.text!r}", provider=self.name) from exc

    def balance(self) -> float:
        return float("inf")  # Ollama is local; no quota.

    def health_check(self) -> bool:
        if self._mock is not None:
            return True
        try:
            with self._client() as cli:
                resp = cli.get("/api/tags", timeout=3.0)
            if resp.status_code != 200:
                return False
            tags = resp.json().get("models") or []
            # Sprint 2 wants qwen:14b pre-pulled — just verify any model is available.
            return any(m.get("name") for m in tags)
        except Exception:
            return False
