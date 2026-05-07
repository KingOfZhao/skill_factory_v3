"""Sprint 9 Step 2 — LLM rewriter (R9) sanitisation + env gate + safety net.

These tests do NOT call any real LLM. The provider call is monkeypatched to
return canned strings, so the sanitisation paths are all exercised offline.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from sf3.factory.content_optimizer import (
    ContentOptimizer,
    rule_llm_rewrite_content,
    rule_llm_rewrite_pre_post,
)
from sf3.factory.llm_rewriter import (
    ENV_FLAG,
    MAX_CONTENT_LEN,
    MIN_CONTENT_LEN,
    is_enabled,
    propose_content_rewrite,
    propose_pre_post_rewrite,
)
from sf3.schema import SkillNode
from tests.fixtures.mini_skill_nodes import minimal_p0


def _node(**over: Any) -> SkillNode:
    p = minimal_p0()
    p.update(over)
    return SkillNode(**p)


class _StubResponse:
    """Mimics the LLMResponse shape that propose_* helpers consume."""

    def __init__(self, text: str) -> None:
        self.text = text


class _StubProvider:
    """Returns whatever ``text`` was queued; raises on demand."""

    def __init__(self, *, text: str = "", raise_on_chat: bool = False) -> None:
        self._text = text
        self._raise = raise_on_chat
        self.calls = 0

    def chat(self, _messages, **_kw):  # noqa: ANN001
        self.calls += 1
        if self._raise:
            raise RuntimeError("boom")
        return _StubResponse(self._text)


def _patch_provider(monkeypatch: pytest.MonkeyPatch, provider: _StubProvider) -> None:
    monkeypatch.setattr(
        "sf3.factory.llm_rewriter.get_provider",
        lambda: provider,
    )


# ---------------------------------------------------------------------------
# is_enabled / env gate
# ---------------------------------------------------------------------------


def test_is_enabled_false_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(ENV_FLAG, raising=False)
    assert is_enabled() is False


def test_is_enabled_via_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(ENV_FLAG, "1")
    assert is_enabled() is True


def test_is_enabled_explicit_overrides_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(ENV_FLAG, "1")
    assert is_enabled(enable=False) is False
    monkeypatch.delenv(ENV_FLAG, raising=False)
    assert is_enabled(enable=True) is True


# ---------------------------------------------------------------------------
# propose_content_rewrite — sanitisation paths
# ---------------------------------------------------------------------------


def test_propose_content_returns_none_when_disabled(monkeypatch) -> None:
    monkeypatch.delenv(ENV_FLAG, raising=False)
    n = _node(content="original short body")
    # No env, no explicit enable → no provider call, immediate None.
    assert propose_content_rewrite(n) is None


def test_propose_content_returns_rewrite_on_clean_json(monkeypatch) -> None:
    monkeypatch.setenv(ENV_FLAG, "1")
    rewritten = "Rewritten body that clearly explains the workflow." + " padding" * 5
    _patch_provider(
        monkeypatch,
        _StubProvider(text=json.dumps({"content": rewritten})),
    )
    n = _node(content="original tiny body — too underdeveloped")
    out = propose_content_rewrite(n)
    assert out == rewritten


def test_propose_content_handles_code_fence_wrapper(monkeypatch) -> None:
    monkeypatch.setenv(ENV_FLAG, "1")
    body = "Wrapped fenced rewrite that survives the strip" + " filler" * 8
    fenced = f"```json\n{json.dumps({'content': body})}\n```"
    _patch_provider(monkeypatch, _StubProvider(text=fenced))
    n = _node(content="seed body")
    assert propose_content_rewrite(n) == body


def test_propose_content_rejects_non_json(monkeypatch) -> None:
    monkeypatch.setenv(ENV_FLAG, "1")
    _patch_provider(monkeypatch, _StubProvider(text="this is not json at all"))
    assert propose_content_rewrite(_node()) is None


def test_propose_content_rejects_missing_key(monkeypatch) -> None:
    monkeypatch.setenv(ENV_FLAG, "1")
    _patch_provider(monkeypatch, _StubProvider(text='{"summary": "wrong key"}'))
    assert propose_content_rewrite(_node()) is None


def test_propose_content_rejects_empty_string(monkeypatch) -> None:
    monkeypatch.setenv(ENV_FLAG, "1")
    _patch_provider(monkeypatch, _StubProvider(text='{"content": ""}'))
    assert propose_content_rewrite(_node()) is None


def test_propose_content_rejects_too_short(monkeypatch) -> None:
    monkeypatch.setenv(ENV_FLAG, "1")
    short_body = "x" * (MIN_CONTENT_LEN - 1)
    _patch_provider(monkeypatch, _StubProvider(text=f'{{"content": "{short_body}"}}'))
    assert propose_content_rewrite(_node()) is None


def test_propose_content_rejects_too_long(monkeypatch) -> None:
    monkeypatch.setenv(ENV_FLAG, "1")
    long_body = "y" * (MAX_CONTENT_LEN + 1)
    _patch_provider(monkeypatch, _StubProvider(text=f'{{"content": "{long_body}"}}'))
    assert propose_content_rewrite(_node()) is None


def test_propose_content_rejects_no_op(monkeypatch) -> None:
    monkeypatch.setenv(ENV_FLAG, "1")
    body = "Identical body of acceptable length, padded with words." + " w" * 10
    _patch_provider(monkeypatch, _StubProvider(text=json.dumps({"content": body})))
    n = _node(content=body)
    assert propose_content_rewrite(n) is None  # no-op rewrite


def test_propose_content_swallows_provider_exception(monkeypatch) -> None:
    monkeypatch.setenv(ENV_FLAG, "1")
    _patch_provider(monkeypatch, _StubProvider(raise_on_chat=True))
    # Must not propagate — the optimizer keeps going.
    assert propose_content_rewrite(_node()) is None


# ---------------------------------------------------------------------------
# propose_pre_post_rewrite — sanitisation paths
# ---------------------------------------------------------------------------


def test_propose_pre_post_round_trip(monkeypatch) -> None:
    monkeypatch.setenv(ENV_FLAG, "1")
    # Strictly additive rewrite: keep `foo`/`bar` and add aliases.
    payload = json.dumps(
        {
            "pre":  {"foo": 1, "alpha": 1},
            "post": {"bar": 2, "beta": 2},
        }
    )
    _patch_provider(monkeypatch, _StubProvider(text=payload))
    n = _node()  # default pre={"foo":1}, post={"bar":2}
    out = propose_pre_post_rewrite(n)
    assert out == ({"foo": 1, "alpha": 1}, {"bar": 2, "beta": 2})


def test_propose_pre_post_rejects_empty_dicts(monkeypatch) -> None:
    monkeypatch.setenv(ENV_FLAG, "1")
    _patch_provider(monkeypatch, _StubProvider(text='{"pre": {}, "post": {"b": 2}}'))
    assert propose_pre_post_rewrite(_node()) is None


def test_propose_pre_post_rejects_non_dict(monkeypatch) -> None:
    monkeypatch.setenv(ENV_FLAG, "1")
    _patch_provider(monkeypatch, _StubProvider(text='{"pre": "string", "post": {"b": 2}}'))
    assert propose_pre_post_rewrite(_node()) is None


def test_propose_pre_post_rejects_no_op(monkeypatch) -> None:
    monkeypatch.setenv(ENV_FLAG, "1")
    same = '{"pre": {"foo": 1}, "post": {"bar": 2}}'  # matches default fixture
    _patch_provider(monkeypatch, _StubProvider(text=same))
    assert propose_pre_post_rewrite(_node()) is None


# ---------------------------------------------------------------------------
# HARD GATE: keys may only grow, never shrink (Step 2 follow-up).
# ---------------------------------------------------------------------------


def test_propose_pre_post_rejects_dropped_pre_key(monkeypatch) -> None:
    """LLM tried to drop the only original `pre` key — rejected even if it
    added a "better" alias on the way."""
    monkeypatch.setenv(ENV_FLAG, "1")
    payload = json.dumps(
        {
            "pre": {"alpha": True},  # dropped original "foo"
            "post": {"bar": 2, "extra": "ok"},
        }
    )
    _patch_provider(monkeypatch, _StubProvider(text=payload))
    assert propose_pre_post_rewrite(_node()) is None


def test_propose_pre_post_rejects_dropped_post_key(monkeypatch) -> None:
    """Same gate, but firing on the post dict (mirrors the Figma MONO/ASSET
    case where `screenshot_2x_png` got silently severed)."""
    monkeypatch.setenv(ENV_FLAG, "1")
    payload = json.dumps(
        {
            "pre": {"foo": 1, "extra": "ok"},
            "post": {"renamed_bar": 2},  # dropped original "bar"
        }
    )
    _patch_provider(monkeypatch, _StubProvider(text=payload))
    assert propose_pre_post_rewrite(_node()) is None


def test_propose_pre_post_accepts_strictly_additive_rewrite(monkeypatch) -> None:
    """The well-behaved case: keep every original key, add new ones, also
    free to rewrite values."""
    monkeypatch.setenv(ENV_FLAG, "1")
    payload = json.dumps(
        {
            "pre": {"foo": 99, "added_pre": True},   # value changed + new key
            "post": {"bar": 2, "added_post": "ok"},  # original kept + new key
        }
    )
    _patch_provider(monkeypatch, _StubProvider(text=payload))
    out = propose_pre_post_rewrite(_node())
    assert out is not None
    new_pre, new_post = out
    assert new_pre == {"foo": 99, "added_pre": True}
    assert new_post == {"bar": 2, "added_post": "ok"}


# ---------------------------------------------------------------------------
# R9 rule wrappers — produce / suppress PatchProposals
# ---------------------------------------------------------------------------


def test_r9_content_rule_no_patch_when_disabled(monkeypatch) -> None:
    monkeypatch.delenv(ENV_FLAG, raising=False)
    assert rule_llm_rewrite_content(_node()) == []


def test_r9_content_rule_emits_patch_when_enabled(monkeypatch) -> None:
    monkeypatch.setenv(ENV_FLAG, "1")
    rewritten = "Properly rewritten content that is long enough" + " text" * 8
    _patch_provider(
        monkeypatch, _StubProvider(text=json.dumps({"content": rewritten}))
    )
    patches = rule_llm_rewrite_content(_node(content="seed"))
    assert len(patches) == 1
    p = patches[0]
    assert p.rule == "R9_llm_rewrite_content"
    assert p.field == "content"
    assert p.after == rewritten


def test_r9_pre_post_rule_emits_patch_when_enabled(monkeypatch) -> None:
    monkeypatch.setenv(ENV_FLAG, "1")
    payload = json.dumps(
        {
            "pre":  {"foo": 1, "alpha": 1},
            "post": {"bar": 2, "beta": 2},
        }
    )
    _patch_provider(monkeypatch, _StubProvider(text=payload))
    patches = rule_llm_rewrite_pre_post(_node())
    assert len(patches) == 1
    p = patches[0]
    assert p.rule == "R9_llm_rewrite_pre_post"
    assert p.field == "symbolic_logic"
    assert p.after == {
        "pre":  {"foo": 1, "alpha": 1},
        "post": {"bar": 2, "beta": 2},
    }


# ---------------------------------------------------------------------------
# End-to-end through the ContentOptimizer hill-climb (rollback safety net)
# ---------------------------------------------------------------------------


def test_r9_patch_rolled_back_when_score_regresses(monkeypatch) -> None:
    """R9 only emits patches; the outer hill-climb must reject regressions.

    We register a fake `_score` that drops sharply when content changes —
    so the LLM rewrite raises a regression and the optimizer rolls it back
    to the original body. End state: node.content is unchanged.
    """
    monkeypatch.setenv(ENV_FLAG, "1")
    rewritten = "Definitely-different rewrite that the scorer hates." + " w" * 10
    _patch_provider(
        monkeypatch, _StubProvider(text=json.dumps({"content": rewritten}))
    )

    n = _node(content="original body that is the only acceptable form")
    original_content = n.content

    opt = ContentOptimizer(rules=(rule_llm_rewrite_content,))

    # Score 1.0 for the original body, 0.1 for anything else → R9 must roll
    # back to the original.
    def _faux_score(self, node: SkillNode) -> float:  # noqa: ARG001
        return 1.0 if node.content == original_content else 0.1

    monkeypatch.setattr(ContentOptimizer, "_score", _faux_score)

    report = opt.optimize(n)
    # Hill-climb rolled the bad patch back → content unchanged.
    assert n.content == original_content
    # And the regression patch is NOT in proposals_applied (we either count
    # zero applied or the optimizer logs it under proposals_skipped — we
    # only need the end state to be safe).
    applied_rules = [p.rule for p in report.proposals_applied]
    assert "R9_llm_rewrite_content" not in applied_rules


def test_r9_patch_kept_when_score_does_not_regress(monkeypatch) -> None:
    """If the scorer is happy with the rewrite, the loop accepts it."""
    monkeypatch.setenv(ENV_FLAG, "1")
    rewritten = "Acceptable rewrite that scores at parity or better." + " w" * 10
    _patch_provider(
        monkeypatch, _StubProvider(text=json.dumps({"content": rewritten}))
    )

    n = _node(content="seed body that must be replaced")
    opt = ContentOptimizer(rules=(rule_llm_rewrite_content,))

    monkeypatch.setattr(ContentOptimizer, "_score", lambda self, node: 0.5)  # noqa: ARG005

    report = opt.optimize(n)
    assert n.content == rewritten
    assert any(
        p.rule == "R9_llm_rewrite_content" for p in report.proposals_applied
    )


# ---------------------------------------------------------------------------
# ONCE-PER-OPTIMIZE: R9 must call the LLM at most once per optimize() call,
# regardless of how many hill-climb iterations the optimizer runs.
# ---------------------------------------------------------------------------


def test_r9_content_rule_invoked_at_most_once_per_optimize(monkeypatch) -> None:
    """Sprint 9 Step 2 follow-up: the dry-run wasted ~4\u00d7 the LLM HTTP traffic
    because R9 was re-asked on every hill-climb iteration. Pin the new
    contract: each R9 rule must hit the provider at most once per
    ContentOptimizer.optimize(node) regardless of max_iterations.
    """
    monkeypatch.setenv(ENV_FLAG, "1")
    rewritten = "Stable accepted rewrite that the scorer is happy with." + " w" * 10

    call_count = {"n": 0}

    class _CountingProvider:
        @staticmethod
        def chat(_messages, **_kw):  # noqa: ANN001
            call_count["n"] += 1
            return _StubResponse(json.dumps({"content": rewritten}))

    _patch_provider(monkeypatch, _CountingProvider())

    n = _node(content="initial body that R9 will rewrite once")
    # Force max_iterations >> 1 so the gate is the only thing keeping the
    # invariant true.
    opt = ContentOptimizer(rules=(rule_llm_rewrite_content,), max_iterations=8)
    monkeypatch.setattr(ContentOptimizer, "_score", lambda self, node: 0.5)  # noqa: ARG005

    opt.optimize(n)
    assert call_count["n"] == 1, (
        f"R9 content rewrite must call the LLM exactly once per optimize(), "
        f"got {call_count['n']}"
    )


def test_r9_pre_post_rule_invoked_at_most_once_per_optimize(monkeypatch) -> None:
    """Same once-per-optimize gate, but on the pre/post rule \u2014 the dry-run
    showed both R9 rules suffered the same multi-call problem."""
    monkeypatch.setenv(ENV_FLAG, "1")
    payload = json.dumps(
        {
            "pre":  {"foo": 1, "added_pre": True},
            "post": {"bar": 2, "added_post": "ok"},
        }
    )

    call_count = {"n": 0}

    class _CountingProvider:
        @staticmethod
        def chat(_messages, **_kw):  # noqa: ANN001
            call_count["n"] += 1
            return _StubResponse(payload)

    _patch_provider(monkeypatch, _CountingProvider())

    n = _node()
    opt = ContentOptimizer(rules=(rule_llm_rewrite_pre_post,), max_iterations=8)
    monkeypatch.setattr(ContentOptimizer, "_score", lambda self, node: 0.5)  # noqa: ARG005

    opt.optimize(n)
    assert call_count["n"] == 1, (
        f"R9 pre/post rewrite must call the LLM exactly once per optimize(), "
        f"got {call_count['n']}"
    )
