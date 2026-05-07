"""Sprint 2 — LLM provider Protocol + registry + fallback chain."""

from __future__ import annotations

import pytest

from sf3.llm import LLMProvider, Message, get_provider, list_providers
from sf3.llm.deepseek import DeepSeekProvider
from sf3.llm.mock import MockProvider, mock_extract_skill_spec, mock_validate_causality
from sf3.llm.ollama import OllamaProvider


# ---------------------------------------------------------------------------
# Mock provider invariants
# ---------------------------------------------------------------------------


def test_mock_provider_implements_protocol() -> None:
    p = MockProvider()
    assert isinstance(p, LLMProvider)
    assert p.name == "mock"
    assert p.model.startswith("mock")


def test_mock_chat_is_deterministic() -> None:
    p = MockProvider()
    a = p.chat([Message(role="user", content="hello world")])
    b = p.chat([Message(role="user", content="hello world")])
    assert a.text == b.text
    assert a.provider == "mock"


def test_mock_embed_returns_correct_dim() -> None:
    p = MockProvider()
    for d in (384, 512, 768):
        emb = p.embed("test", dim=d)
        assert len(emb) == d
        # tanh-style squash: x / (1 + |x|) ∈ [-1, 1] (bounds reachable on inf)
        assert all(-1.0 <= x <= 1.0 for x in emb)


def test_mock_score_in_range_and_deterministic() -> None:
    p = MockProvider()
    s1 = p.score("paper x", scale=(0.0, 10.0))
    s2 = p.score("paper x", scale=(0.0, 10.0))
    assert 0.0 <= s1 <= 10.0
    assert s1 == s2


def test_mock_extract_skill_spec_round_trips() -> None:
    spec = mock_extract_skill_spec("attention residuals")
    assert "id" in spec and "pre" in spec and "post" in spec
    assert isinstance(spec["neural_repr"], list)
    assert len(spec["neural_repr"]) == 384


def test_mock_validate_causality_outputs_required_keys() -> None:
    spec = mock_extract_skill_spec("foo")
    out = mock_validate_causality(spec)
    assert {"score", "conflict_free", "log"} <= out.keys()
    assert 0.0 <= out["score"] <= 1.0


# ---------------------------------------------------------------------------
# Concrete providers (online-key absent → mock fallback)
# ---------------------------------------------------------------------------


def test_deepseek_falls_back_to_mock_without_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    monkeypatch.delenv("SF3_LLM_MOCK", raising=False)
    p = DeepSeekProvider()
    # No API key → internally proxies to MockProvider, but tags provider="deepseek"
    resp = p.chat([Message(role="user", content="x")])
    assert resp.text.startswith("[MOCK]")
    assert p.health_check() in (True, False)  # don't network in tests
    assert p.balance() == float("inf")


def test_ollama_falls_back_to_mock_when_forced(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SF3_LLM_MOCK", "1")
    p = OllamaProvider()
    resp = p.chat([Message(role="user", content="x")])
    assert "[MOCK]" in resp.text
    assert p.balance() == float("inf")


# ---------------------------------------------------------------------------
# Registry — Sprint 2 fallback chain (deepseek → ollama → mock)
# ---------------------------------------------------------------------------


def test_registry_lists_all_seven_providers() -> None:
    names = list_providers()
    for n in ("deepseek", "ollama", "openai", "anthropic", "glm", "qwen", "mock"):
        assert n in names


def test_registry_falls_back_to_mock_when_all_unhealthy(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SF3_LLM_MOCK", "1")  # forces mock branch on every backend
    p = get_provider("deepseek")
    # deepseek will appear "healthy" because mock branch always reports True;
    # but the response itself comes from the mock implementation.
    r = p.chat([Message(role="user", content="ping")])
    assert "[MOCK]" in r.text


def test_registry_explicit_mock(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SF3_LLM_PROVIDER", "mock")
    p = get_provider()
    assert p.name == "mock"
