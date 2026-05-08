"""Sprint 3 — phase-0 papers smoke + registry."""

from __future__ import annotations

import pytest

# Import each phase-0 module so the registry hooks fire.
from sf3.papers import (  # noqa: F401  (side-effect imports)
    PAPER_REGISTRY,
    list_papers,
    llm_program_synth,
    neuro_symbolic,
    skill_graph,
    subgraph_collision,
)
from sf3.papers.llm_program_synth import LLMProgramSynthesizer
from sf3.papers.llm_program_synth import smoke_test as lps_smoke
from sf3.papers.neuro_symbolic import (
    NeuroSymbolicVerifier,
    validate_causality,
)
from sf3.papers.neuro_symbolic import (
    smoke_test as ns_smoke,
)
from sf3.papers.skill_graph import SkillGraphBuilder
from sf3.papers.skill_graph import smoke_test as sg_smoke
from sf3.papers.subgraph_collision import (
    SubgraphCollisionDetector,
    jaccard,
)
from sf3.papers.subgraph_collision import (
    smoke_test as sc_smoke,
)

# ---------------------------------------------------------------------------
# Registry — every phase-0 paper registered itself with the right tags
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "module_id, cls_name",
    [
        ("neuro_symbolic", "NeuroSymbolicVerifier"),
        ("llm_program_synth", "LLMProgramSynthesizer"),
        ("skill_graph", "SkillGraphBuilder"),
        ("subgraph_collision", "SubgraphCollisionDetector"),
    ],
)
def test_phase0_paper_registered(module_id: str, cls_name: str) -> None:
    entry = PAPER_REGISTRY.get(module_id)
    assert entry is not None, f"missing module_id {module_id}"
    assert entry.cls_name == cls_name
    assert "phase-0" in entry.tags
    # Phase-0 modules are inspired-by, not 1:1 — no real arxiv claim.
    assert entry.arxiv_id is None


def test_list_papers_includes_all_phase0() -> None:
    module_ids = {p.module_id for p in list_papers()}
    for needed in (
        "neuro_symbolic",
        "llm_program_synth",
        "skill_graph",
        "subgraph_collision",
    ):
        assert needed in module_ids


# ---------------------------------------------------------------------------
# NeuroSymbolicVerifier
# ---------------------------------------------------------------------------


def test_neuro_symbolic_verify_no_conflict() -> None:
    v = NeuroSymbolicVerifier()
    out = v.verify(pre={"a": 1}, post={"b": 2})
    assert out["conflict_free"] is True
    assert 0.0 <= out["score"] <= 1.0


def test_neuro_symbolic_verify_detects_conflict() -> None:
    v = NeuroSymbolicVerifier()
    out = v.verify(pre={"x": 1}, post={"x": 2})  # same key, diff value
    assert out["conflict_free"] is False
    assert out["score"] < 0.85  # base bumped down


def test_neuro_symbolic_smoke_returns_score() -> None:
    out = ns_smoke()
    assert "score" in out and 0 <= out["score"] <= 1


def test_validate_causality_handles_empty_input() -> None:
    out = validate_causality({})
    assert "score" in out


# ---------------------------------------------------------------------------
# LLMProgramSynthesizer
# ---------------------------------------------------------------------------


def test_lps_search_returns_beam_size_candidates() -> None:
    s = LLMProgramSynthesizer(beam_width=5)
    cands = s.search("hello")
    assert len(cands) == 5
    assert all(c["program_id"].startswith("P-") for c in cands)


def test_lps_smoke_returns_best() -> None:
    out = lps_smoke()
    assert "best" in out


def test_lps_verify_passes_for_valid_candidate() -> None:
    s = LLMProgramSynthesizer()
    cand = s.search("x")[0]
    assert s.verify(cand)


# ---------------------------------------------------------------------------
# SkillGraphBuilder
# ---------------------------------------------------------------------------


def test_skill_graph_pagerank_sums_to_one_ish() -> None:
    b = SkillGraphBuilder()
    pr = b.page_rank([("A", "B"), ("B", "C"), ("C", "A")])
    total = sum(pr.values())
    assert 0.95 <= total <= 1.05  # PR sum ≈ 1


def test_skill_graph_empty_returns_empty() -> None:
    b = SkillGraphBuilder()
    assert b.page_rank([]) == {}


def test_skill_graph_smoke_returns_centrality() -> None:
    out = sg_smoke()
    assert out["centrality"]


# ---------------------------------------------------------------------------
# SubgraphCollisionDetector — every branch of the decision policy
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "ov, cf, expected",
    [
        (0.7, 0.4, "rewrite"),
        (0.7, 0.2, "merge"),
        (0.5, 0.6, "split"),
        (0.2, 0.9, "reject"),
        (0.0, 0.0, "reject"),
    ],
)
def test_subgraph_decision_policy(ov: float, cf: float, expected: str) -> None:
    d = SubgraphCollisionDetector()
    assert d.decide(overlap=ov, conflict=cf) == expected


def test_jaccard_simple() -> None:
    assert jaccard(["a", "b"], ["b", "c"]) == pytest.approx(1 / 3)
    assert jaccard([], []) == 0.0


def test_subgraph_smoke_action_in_set() -> None:
    out = sc_smoke()
    assert out["action"] in {"merge", "split", "rewrite", "reject"}
