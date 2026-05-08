"""Sprint 4 + Step-12.5 — merged CAF (WeightedFilter + pipeline + weight formula).

Step 12.5 collapsed the four layer files + ``pipeline.py`` + ``weight_formula.py``
into :mod:`sf3.caf.weighted_filter`. These tests exercise the merged surface:

* :class:`WeightedFilter` per-stage behaviour via ``_compute_weights``
  (replaces the old ``Layer1/2/3/4`` unit tests — same assertions, new
  probing site).
* :func:`process_batch` / :func:`process_pipeline` — the public async
  wrappers.
* :func:`compute_signal_weight` — plan §3 weight formula.
"""

from __future__ import annotations

import asyncio
import time

from sf3.caf import (
    WeightedFilter,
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
# WeightedFilter._compute_weights — per-stage behaviour
# ---------------------------------------------------------------------------


def test_weighted_filter_layer1_top_k() -> None:
    """Stage 1 (MoSA) keeps the top-``top_k`` nodes by signal_weight."""
    nodes = _make_nodes(10)
    stages = WeightedFilter(top_k=3, threshold=0.0, channels=4)._compute_weights(nodes)
    # All 10 nodes have signal_weight > 0; threshold=0 keeps everything,
    # so stage 1's size is the sole gate.
    assert len(stages.l1_mosa) == 3
    # MoSA selects the top by signal_weight (descending).
    min_kept = min(n.signal_weight for n in stages.l1_mosa)
    max_dropped = max(
        (n.signal_weight for n in nodes if n.id not in {k.id for k in stages.l1_mosa}),
        default=0.0,
    )
    assert min_kept >= max_dropped


def test_weighted_filter_layer2_threshold_filters() -> None:
    """Stage 2 (SeerGate) drops nodes below the threshold from stage 1's output."""
    nodes = _make_nodes(10)
    stages = WeightedFilter(top_k=10, threshold=0.5, channels=4)._compute_weights(nodes)
    # Every surviving stage-2 node must have signal_weight >= threshold.
    assert all(n.signal_weight >= 0.5 for n in stages.l2_seer)


def test_weighted_filter_layer3_routes_across_channels() -> None:
    """Stage 3 (Sparge) partitions stage-2 survivors across ``channels`` channels."""
    nodes = _make_nodes(8)
    stages = WeightedFilter(top_k=8, threshold=0.0, channels=4)._compute_weights(nodes)
    # Every stage-2 node ended up in exactly one channel.
    flat_ids = [n.id for lst in stages.l3_routed.values() for n in lst]
    assert set(flat_ids) == {n.id for n in stages.l2_seer}
    assert len(flat_ids) == len(stages.l2_seer)  # no duplicates


def test_weighted_filter_layer4_sorts_survivors_by_signal_desc() -> None:
    """Stage 4 (SPCNet) returns survivors sorted by signal_weight descending."""
    nodes = _make_nodes(6)
    stages = WeightedFilter(
        top_k=4, threshold=0.0, channels=2, recall_cycle=250
    )._compute_weights(nodes)
    # Stage-1 cap was 4, so at most 4 survivors.
    assert len(stages.survivors) <= 4
    # Survivors are sorted by signal_weight descending.
    assert stages.survivors == sorted(
        stages.survivors, key=lambda n: -n.signal_weight
    )
    # The SPCNet side-effect applied `recall_cycle` to every survivor.
    for n in stages.survivors:
        assert n.recall_cycle == 250


def test_weighted_filter_empty_input_returns_empty_stages() -> None:
    """Zero-node corpus produces an empty CascadeStages — no index errors."""
    stages = WeightedFilter()._compute_weights([])
    assert stages.survivors == []
    assert stages.l1_mosa == []
    assert stages.l2_seer == []
    assert stages.l3_routed == {}


# ---------------------------------------------------------------------------
# process_batch / process_pipeline — public async wrappers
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
# compute_signal_weight — plan §3 weight formula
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
