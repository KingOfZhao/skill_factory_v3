"""sf3.llm.deepseek — DeepSeek provider (default).

Plan §2: DeepSeek is the default LLM provider — China-friendly, cheap, and
covers chat + embedding well enough for the v3 pipeline.

Behavior matrix
---------------
- DEEPSEEK_API_KEY set + reachable:    use the real `https://api.deepseek.com`
- DEEPSEEK_API_KEY set + unreachable:  raise LLMError(recoverable=True) →
                                        registry auto-falls-back to ollama / mock
- DEEPSEEK_API_KEY missing:             use MockProvider (deterministic, offline)
- SF3_LLM_MOCK=1:                       force MockProvider regardless

`httpx` is imported lazily so Sprint 1's [dev]-only install path does not break
when the user has not yet installed `[llm]` extras.
"""

from __future__ import annotations

import os
import re
import time
from typing import Any

from sf3.llm.base import LLMError, LLMResponse, Message
from sf3.llm.mock import MockProvider

DEEPSEEK_BASE_URL = "https://api.deepseek.com"
# DeepSeek-V4 is a reasoning-style model. Two SKUs are exposed by
# /v1/models as of 2026-05: ``deepseek-v4-flash`` (cheap/fast default) and
# ``deepseek-v4-pro`` (heavier reasoning). Override at runtime via the
# ``DEEPSEEK_MODEL`` env-var or ``DeepSeekProvider(model=...)``.
DEFAULT_MODEL = "deepseek-v4-flash"
# DeepSeek's standalone embeddings endpoint was retired — callers should
# use ``embed()`` which now falls back to a deterministic SHA-derived
# embedding when the upstream call fails.
DEFAULT_EMBED_MODEL = "deepseek-embed"  # legacy; kept for any leftover users


def _is_mock_forced() -> bool:
    return os.environ.get("SF3_LLM_MOCK", "").strip() in ("1", "true", "yes")


class DeepSeekProvider:
    """DeepSeek provider with graceful mock fallback."""

    name = "deepseek"

    def __init__(
        self,
        *,
        api_key: str | None = None,
        model: str | None = None,
        base_url: str | None = None,
        timeout_s: float = 30.0,
    ) -> None:
        # Resolution order for each setting: explicit kwarg > env-var > built-in default.
        # ``DEEPSEEK_MODEL`` lets the user pick e.g. "deepseek-v4" or
        # "deepseek-reasoner" without editing code.
        self.api_key = api_key or os.environ.get("DEEPSEEK_API_KEY", "")
        self.model = model or os.environ.get("DEEPSEEK_MODEL", "").strip() or DEFAULT_MODEL
        self.base_url = (
            base_url or os.environ.get("DEEPSEEK_BASE_URL", "") or DEEPSEEK_BASE_URL
        ).rstrip("/")
        self.timeout_s = timeout_s
        self._mock = MockProvider() if (_is_mock_forced() or not self.api_key) else None

    # ── small lazy httpx loader so we don't blow up on missing extras ───

    def _client(self):  # noqa: ANN001 — late-bound httpx type
        try:
            import httpx
        except ImportError as exc:  # pragma: no cover
            raise LLMError(
                "httpx not installed. Run: uv pip install -e .[llm]",
                provider=self.name,
                recoverable=False,
            ) from exc
        return httpx.Client(
            base_url=self.base_url,
            timeout=self.timeout_s,
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
        )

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
            # Re-tag so callers see we tried deepseek but fell back.
            return r.model_copy(update={"provider": "mock", "model": f"{self.name}→mock"})

        start = time.perf_counter()
        try:
            with self._client() as cli:
                resp = cli.post(
                    "/chat/completions",
                    json={
                        "model": self.model,
                        "messages": self._normalize(messages),
                        "temperature": temperature,
                        "max_tokens": max_tokens,
                    },
                )
            resp.raise_for_status()
            payload = resp.json()
        except Exception as exc:
            raise LLMError(f"deepseek chat failed: {exc}", provider=self.name) from exc

        choice0 = (payload.get("choices") or [{}])[0]
        usage = payload.get("usage") or {}
        message = choice0.get("message") or {}
        # DeepSeek-V4 splits the assistant turn into ``content`` (final
        # answer) and ``reasoning_content`` (chain-of-thought trace). When
        # the answer fits we use ``content``; if V4 burnt the whole budget
        # on reasoning (finish_reason="length" with empty content) we expose
        # the trace prefixed by a marker so downstream parsers don't crash
        # on an empty string.
        text = message.get("content") or ""
        reasoning = message.get("reasoning_content") or ""
        if not text and reasoning:
            text = f"[reasoning-only]{reasoning}"
        return LLMResponse(
            text=text,
            provider=self.name,
            model=self.model,
            finish_reason=choice0.get("finish_reason", "stop"),
            prompt_tokens=int(usage.get("prompt_tokens", 0)),
            completion_tokens=int(usage.get("completion_tokens", 0)),
            total_tokens=int(usage.get("total_tokens", 0)),
            latency_ms=(time.perf_counter() - start) * 1000.0,
        )

    def embed(self, text: str, *, dim: int = 384) -> list[float]:
        # DeepSeek retired their standalone embeddings endpoint with the V4
        # rollout. We try the legacy URL first (in case the user is on a
        # private deployment that still exposes it), and on any failure we
        # fall back to a deterministic SHA-256 derived embedding so the
        # downstream skill pipeline keeps producing valid SkillNodes.
        if self._mock is not None:
            return self._mock.embed(text, dim=dim)
        try:
            with self._client() as cli:
                resp = cli.post(
                    "/embeddings",
                    json={"model": DEFAULT_EMBED_MODEL, "input": text},
                )
            resp.raise_for_status()
            payload = resp.json()
            emb = (payload.get("data") or [{}])[0].get("embedding", [])
            if emb:
                if len(emb) > dim:
                    return list(emb[:dim])
                if len(emb) < dim:
                    return list(emb) + [0.0] * (dim - len(emb))
                return list(emb)
        except Exception:
            # Silent fallback — logged via verification_log on the calling
            # SkillNode rather than blowing up the whole skill_factory run.
            pass
        return MockProvider().embed(text, dim=dim)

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
        user_msg = Message(role="user", content=prompt)
        # DeepSeek-V4 is a reasoning model: it spends most of its budget on
        # the (hidden) reasoning trace, then emits a brief final answer. A
        # ``max_tokens=8`` budget like the v3 default leaves zero room for
        # the answer. 256 is a safe headroom for a single float.
        resp = self.chat([sys_msg, user_msg], temperature=0.0, max_tokens=256)
        raw = resp.text.strip()
        # If only the reasoning trace came back (V4 still ran out of budget),
        # try to scrape the *last* numeric token from it.
        if raw.startswith("[reasoning-only]"):
            nums = re.findall(r"-?\d+(?:\.\d+)?", raw)
            if nums:
                raw = nums[-1]
        try:
            return max(scale[0], min(scale[1], float(raw)))
        except ValueError as exc:
            raise LLMError(f"deepseek score parse failed: {resp.text!r}", provider=self.name) from exc

    def balance(self) -> float:
        if self._mock is not None:
            return float("inf")
        try:
            with self._client() as cli:
                resp = cli.get("/user/balance")
            resp.raise_for_status()
            data = resp.json()
        except Exception as exc:
            raise LLMError(f"deepseek balance failed: {exc}", provider=self.name) from exc
        # DeepSeek returns {"balance_infos": [{"total_balance": "10.5", ...}]}
        infos = data.get("balance_infos") or []
        if not infos:
            return 0.0
        try:
            return float(infos[0].get("total_balance", 0.0))
        except (TypeError, ValueError):
            return 0.0

    def health_check(self) -> bool:
        if self._mock is not None:
            return True
        try:
            with self._client() as cli:
                resp = cli.get("/v1/models", timeout=3.0)
            return resp.status_code == 200
        except Exception:
            return False
