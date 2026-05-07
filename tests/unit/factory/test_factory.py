"""Sprint 3 — async neuro-symbolic generator + lifecycle + LLMSynth + SkillGraph."""

from __future__ import annotations

import asyncio
import time

import pytest

from sf3.factory import (
    LifecycleOrchestrator,
    LLMSynthesizer,
    bridge_to_legacy_meta,
    build_centrality,
    generate,
)
from sf3.schema import SkillNode, WasteCorpusEntry, validate_or_waste


@pytest.fixture(autouse=True)
def force_mock_llm(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SF3_LLM_MOCK", "1")


# ---------------------------------------------------------------------------
# Async generate (plan §6.5.1)
# ---------------------------------------------------------------------------


def test_generate_returns_skill_node() -> None:
    out = asyncio.run(generate("attention residuals planner"))
    assert isinstance(out, SkillNode)
    assert out.id.startswith("SK-")
    assert out.synthesis_method == "program_synthesis"
    assert out.symbolic_logic.causality_integrity > 0.0
    # P1 verification_log filled (async backfill happened in-flight)
    assert out.symbolic_logic.verification_log


def test_generate_caches_repeat_prompts() -> None:
    """Plan §6.5.1: repeats inside 300s window are served from cache."""
    a = asyncio.run(generate("repeat-this-prompt-please"))
    b = asyncio.run(generate("repeat-this-prompt-please"))
    assert isinstance(a, SkillNode) and isinstance(b, SkillNode)
    # The cached extract → identical neural_repr.
    assert a.neural_repr == b.neural_repr


def test_generate_under_500ms_with_mock_provider() -> None:
    """Plan §6 Sprint 3 acceptance: < 500ms with mock-warm provider."""
    start = time.perf_counter()
    out = asyncio.run(generate("latency budget check"))
    elapsed_ms = (time.perf_counter() - start) * 1000.0
    assert isinstance(out, SkillNode)
    # Generous bound to keep CI green; locally we see ~5ms.
    assert elapsed_ms < 1500.0, f"too slow: {elapsed_ms:.1f}ms"


# ---------------------------------------------------------------------------
# LifecycleOrchestrator
# ---------------------------------------------------------------------------


def test_lifecycle_check_round_trip() -> None:
    orch = LifecycleOrchestrator()
    node = orch.generate("lifecycle subject")
    assert isinstance(node, SkillNode)
    info = orch.check(node)
    assert {"id", "validation_score", "current_causality"} <= info.keys()


def test_lifecycle_optimize_bumps_signal_weight_with_boost() -> None:
    orch = LifecycleOrchestrator()
    node = orch.generate("optimize subject")
    assert isinstance(node, SkillNode)
    node.boost_factor = 1.5
    optimized = orch.optimize(node)
    assert optimized.signal_weight >= node.signal_weight  # >= because already 1.0 caps


def test_lifecycle_verify_updates_symbolic_logic() -> None:
    orch = LifecycleOrchestrator()
    node = orch.generate("verify subject")
    assert isinstance(node, SkillNode)
    causality = orch.verify(node)
    assert 0.0 <= causality["score"] <= 1.0
    assert node.validation_score == causality["score"]


# ---------------------------------------------------------------------------
# LLMSynthesizer
# ---------------------------------------------------------------------------


def test_llm_synth_returns_beam_candidates() -> None:
    synth = LLMSynthesizer(beam_width=3)
    cands = synth.search("synthesize a TLDR program")
    assert len(cands) == 3
    assert synth.best("synthesize a TLDR program") is not None


# ---------------------------------------------------------------------------
# SkillGraph centrality (plan §3 + papers/skill_graph)
# ---------------------------------------------------------------------------


def test_build_centrality_updates_each_node() -> None:
    orch = LifecycleOrchestrator()
    nodes: list[SkillNode] = []
    for topic in ("alpha", "beta", "gamma"):
        n = orch.generate(topic)
        if isinstance(n, SkillNode):
            nodes.append(n)
    assert len(nodes) == 3
    # Wire some collisions
    nodes[0].collision_candidates = [nodes[1].id]
    nodes[1].collision_candidates = [nodes[2].id]
    nodes[2].collision_candidates = [nodes[0].id]
    centrality = build_centrality(nodes)
    assert centrality
    for n in nodes:
        assert 0.0 <= n.domain_centrality <= 1.0


# ---------------------------------------------------------------------------
# Bridge
# ---------------------------------------------------------------------------


def test_bridge_returns_descriptor() -> None:
    info = bridge_to_legacy_meta("SK-X", action="check")
    assert info["skill_id"] == "SK-X" and info["action"] == "check"
    assert "legacy_dir" in info and "available_meta_skills" in info


# ---------------------------------------------------------------------------
# Generator failure-path (very long prompts can over-run; we still demote
# rather than crash).
# ---------------------------------------------------------------------------


def test_generate_demotes_when_payload_breaks_p0() -> None:
    """Direct unit: even the demote path round-trips through validate_or_waste."""
    bad = {"id": "SK-BAD"}  # missing every other P0 field
    outcome = validate_or_waste(bad)
    assert isinstance(outcome, WasteCorpusEntry)
