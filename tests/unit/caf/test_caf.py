"""Sprint 4 — CAF 4-layer async pipeline + weight formula."""

from __future__ import annotations

import asyncio
import time

import pytest

from sf3.caf import (
    Layer1Sparse,
    Layer2Gate,
    Layer3Router,
    Layer4Curriculum,
    compute_signal_weight,
    process_batch,
    process_pipeline,
)
from sf3.schema import SkillNode
from tests.fixtures.mini_skill_nodes import minimal_p0


def _make_nodes(n: int) -> list[SkillNode]:
    out: list[SkillNode] = []
    for i in range(n):
        p = minimal_p0()
        p["id"] = f"SK-CAF{i:04d}"
        p["signal_weight"] = (i + 1) / max(1, n)
        out.append(SkillNode(**p))
    return out


# ---------------------------------------------------------------------------
# Layer-level
# ---------------------------------------------------------------------------


def test_layer1_top_k() -> None:
    nodes = _make_nodes(10)
    selected = Layer1Sparse(top_k=3).select(nodes)
    assert len(selected) == 3
    # Selected by signal_weight descending
    assert all(s.signal_weight >= nodes[0].signal_weight for s in selected)


def test_layer2_threshold_filters() -> None:
    nodes = _make_nodes(10)
    kept = Layer2Gate(threshold=0.5).filter(nodes)
    assert all(n.signal_weight >= 0.5 for n in kept)


def test_layer3_round_robin_routing() -> None:
    nodes = _make_nodes(8)
    routed = Layer3Router(channels=4).route(nodes)
    assert set(routed.keys()) == {0, 1, 2, 3}
    assert sum(len(v) for v in routed.values()) == 8


def test_layer4_intersect_three_layers() -> None:
    nodes = _make_nodes(6)
    l1 = Layer1Sparse(top_k=4).select(nodes)
    l2 = Layer2Gate(threshold=0.0).filter(nodes)  # accept all
    l3 = Layer3Router(channels=2).route(nodes)
    out = Layer4Curriculum().curriculum_adjust(l1, l2, l3, t=10)
    # Survivors are the intersection (== top-4 here)
    assert {n.id for n in out} == {n.id for n in l1}
    # Sorted by signal_weight desc
    assert out == sorted(out, key=lambda n: -n.signal_weight)


# ---------------------------------------------------------------------------
# pipeline.process_batch (plan §6.5.2 — fixed gather bug)
# ---------------------------------------------------------------------------


def test_process_batch_returns_subset() -> None:
    nodes = _make_nodes(20)
    out = asyncio.run(process_batch(nodes, top_k=5, threshold=0.5, channels=3))
    assert len(out) <= 5
    assert all(isinstance(n, SkillNode) for n in out)


def test_process_batch_handles_empty_input() -> None:
    out = asyncio.run(process_batch([]))
    assert out == []


def test_process_pipeline_100_nodes_under_2s() -> None:
    """Plan §6 Sprint 4 acceptance: 100 SkillNodes < 2s parallel."""
    nodes = _make_nodes(100)
    start = time.perf_counter()
    out = asyncio.run(process_pipeline(nodes, batch_size=25))
    elapsed = time.perf_counter() - start
    assert isinstance(out, list)
    assert elapsed < 2.0, f"too slow: {elapsed:.3f}s for 100 nodes"


# ---------------------------------------------------------------------------
# weight_formula
# ---------------------------------------------------------------------------


def test_weight_formula_decays_with_t() -> None:
    nodes = _make_nodes(1)
    n = nodes[0]
    n.signal_weight = 1.0
    n.time_decay_tau = 10
    n.boost_factor = 1.0
    w0 = compute_signal_weight(n, t=0)
    w_late = compute_signal_weight(n, t=100)
    assert w0 > w_late


def test_weight_formula_clamps_to_unit_interval() -> None:
    nodes = _make_nodes(1)
    n = nodes[0]
    n.signal_weight = 0.9
    n.boost_factor = 5.0  # would push past 1.0
    w = compute_signal_weight(n, t=0)
    assert 0.0 <= w <= 1.0
