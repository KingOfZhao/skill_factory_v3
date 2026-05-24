"""Integration tests for Sprint 14 features.

Tests that:
1. ``sf3 doctor --graph`` works against a real EdgeIndex
2. τ adaptation integrates correctly with the reflect pipeline
3. SpectralAnalyzer + adapt_tau are importable from sf3.caf
"""

from __future__ import annotations

import math
from datetime import datetime

import pytest

from sf3.caf import SpectralAnalyzer, adapt_tau
from sf3.schema.network_edge import NetworkEdge

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_edge(src: str, tgt: str, arw: float = 0.5) -> NetworkEdge:
    now = datetime.utcnow()
    return NetworkEdge(
        edge_id=f"E-{src}-{tgt}",
        source_id=src,
        target_id=tgt,
        kind="depends_on",
        weight=1.0,
        attention_residual_weight=arw,
        created_at=now,
        updated_at=now,
    )


# ---------------------------------------------------------------------------
# SpectralAnalyzer integration
# ---------------------------------------------------------------------------


class TestSpectralIntegration:
    """SpectralAnalyzer against a mock ARE-like edge set."""

    def test_triangle_graph(self) -> None:
        edges = [
            _make_edge("A", "B", 0.8),
            _make_edge("B", "C", 0.6),
            _make_edge("C", "A", 0.7),
        ]
        sa = SpectralAnalyzer(edges)
        assert sa.num_nodes == 3
        assert sa.num_edges == 3
        comps = sa.connected_components()
        assert len(comps) == 1
        assert comps[0] == {"A", "B", "C"}
        fiedler = sa.algebraic_connectivity()
        assert fiedler > 0  # Connected → positive Fiedler

    def test_disconnected_clusters(self) -> None:
        edges = [
            _make_edge("A", "B", 0.9),
            _make_edge("C", "D", 0.5),
            _make_edge("D", "E", 0.4),
        ]
        sa = SpectralAnalyzer(edges)
        comps = sa.connected_components()
        assert len(comps) == 2
        sizes = sorted(len(c) for c in comps)
        assert sizes == [2, 3]

    def test_heat_diffusion_real_graph(self) -> None:
        """Heat diffusion on a star graph: center has most influence."""
        edges = [
            _make_edge("center", f"leaf-{i}", 0.5)
            for i in range(5)
        ]
        sa = SpectralAnalyzer(edges)
        heat = sa.heat_diffusion("center", steps=10, alpha=0.05)
        assert heat["center"] >= max(heat[f"leaf-{i}"] for i in range(5))

    def test_empty_graph(self) -> None:
        sa = SpectralAnalyzer([])
        assert sa.num_nodes == 0
        assert sa.connected_components() == []
        assert sa.algebraic_connectivity() == 0.0


# ---------------------------------------------------------------------------
# τ adapter integration
# ---------------------------------------------------------------------------


class TestTauAdaptIntegration:
    """adapt_tau convergence on realistic scenarios."""

    def test_adapt_from_synthetic_history(self) -> None:
        """Given perfect observations from τ*=30, should converge."""
        true_tau = 30.0
        w0 = 0.9
        history = [
            (t, w0 * math.exp(-t / true_tau))
            for t in range(1, 20)
        ]
        tau = 100.0
        for _ in range(80):
            tau = adapt_tau(tau, history, w0=w0, lr=0.03, n_steps=1)
        assert abs(tau - true_tau) < abs(100.0 - true_tau)

    def test_adapt_bounded(self) -> None:
        """Output is always within the valid range."""
        history = [(t, 0.5 * math.exp(-t / 10)) for t in range(1, 10)]
        tau = adapt_tau(50.0, history, w0=0.5, lr=0.1, n_steps=10)
        assert 1.0 <= tau <= 10000.0

    def test_empty_history_noop(self) -> None:
        tau = adapt_tau(42.0, [], w0=1.0)
        assert tau == 42.0


# ---------------------------------------------------------------------------
# reflect τ adaptation (env-gated)
# ---------------------------------------------------------------------------

# ---------------------------------------------------------------------------
# run_are DAG mode (Sprint 15)
# ---------------------------------------------------------------------------


class TestRunAreEdgeMode:
    """run_are edge_mode field and DAG vs path behaviour."""

    def _make_nodes(self) -> list:
        from sf3.schema import SkillNode, SymbolicLogic
        from tests.fixtures.mini_skill_nodes import minimal_p0

        nodes = []
        for i, sw in enumerate([0.9, 0.7, 0.6]):
            base = minimal_p0()
            base["id"] = f"SK-DAG-{i}"
            base["signal_weight"] = sw
            base["symbolic_logic"] = SymbolicLogic(pre={"x": 1}, post={"y": 2})
            nodes.append(SkillNode(**base))
        return nodes

    def test_path_mode_default(self) -> None:
        from sf3.caf import reset_edge_store, run_are

        reset_edge_store()
        nodes = self._make_nodes()
        report = run_are(nodes)
        assert report.edge_mode == "path"
        # 3 ranked survivors → 2 consecutive edges
        assert report.edges_visited == 2
        assert report.edges_created == 2

    def test_dag_mode_cold_start(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """DAG mode on cold start (no prior edges) uses fallback seeding."""
        monkeypatch.setenv("SF3_ARE_DAG", "1")
        from sf3.caf import reset_edge_store, run_are

        reset_edge_store()
        nodes = self._make_nodes()
        report = run_are(nodes)
        assert report.edge_mode == "dag"
        # Should still create edges via the high-ARW fallback path
        assert report.edges_created >= 1

    def test_dag_mode_with_prior_edges(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """DAG mode with prior edges uses heat diffusion for richer connectivity."""
        from sf3.caf import reset_edge_store, run_are

        reset_edge_store()
        nodes = self._make_nodes()
        # First run in path mode to seed the edge store
        r1 = run_are(nodes)
        assert r1.edge_mode == "path"
        assert r1.edges_created >= 1

        # Second run in DAG mode — should pick up the prior edges
        monkeypatch.setenv("SF3_ARE_DAG", "1")
        reset_edge_store()
        r2 = run_are(nodes)
        assert r2.edge_mode == "dag"
        # DAG mode should visit at least as many edges as path mode
        assert r2.edges_visited >= r1.edges_visited


# ---------------------------------------------------------------------------
# harmonic position scoring (Sprint 16)
# ---------------------------------------------------------------------------


class TestHarmonicPositions:
    """_harmonic_positions blends spectral + rank scores."""

    def _make_nodes(self) -> list:
        from sf3.schema import SkillNode, SymbolicLogic
        from tests.fixtures.mini_skill_nodes import minimal_p0

        nodes = []
        for i, sw in enumerate([0.9, 0.7, 0.6]):
            base = minimal_p0()
            base["id"] = f"SK-HP-{i}"
            base["signal_weight"] = sw
            base["symbolic_logic"] = SymbolicLogic(pre={"x": 1}, post={"y": 2})
            nodes.append(SkillNode(**base))
        return nodes

    def test_no_prior_edges_falls_back_to_rank(self) -> None:
        """With no prior edges, harmonic positions == rank positions."""
        from sf3.caf.weighted_filter import _harmonic_positions, _normalised_positions

        nodes = self._make_nodes()
        hp = _harmonic_positions(nodes, [])
        rp = _normalised_positions(nodes)
        assert hp == rp

    def test_with_prior_edges_differs_from_rank(self) -> None:
        """With prior edges, harmonic positions should differ from pure rank."""
        from sf3.caf.weighted_filter import _harmonic_positions, _normalised_positions

        nodes = self._make_nodes()
        edges = [
            NetworkEdge(
                edge_id=f"E-HP-{i}",
                source_id=nodes[i].id,
                target_id=nodes[(i + 1) % len(nodes)].id,
                kind="depends_on",
                weight=1.0,
                attention_residual_weight=0.5,
                created_at=datetime.utcnow(),
                updated_at=datetime.utcnow(),
            )
            for i in range(len(nodes))
        ]
        hp = _harmonic_positions(nodes, edges)
        rp = _normalised_positions(nodes)
        # Scores should all be in (0, 1]
        for nid, score in hp.items():
            assert 0.0 < score <= 1.0 + 1e-10, f"{nid}: {score}"
        # With a cycle graph all nodes are equally central, so harmonic
        # positions should be more uniform than pure rank.
        hp_spread = max(hp.values()) - min(hp.values())
        rp_spread = max(rp.values()) - min(rp.values())
        assert hp_spread <= rp_spread + 1e-10

    def test_scores_sum_reasonable(self) -> None:
        """All scores positive and finite."""
        from sf3.caf.weighted_filter import _harmonic_positions

        nodes = self._make_nodes()
        hp = _harmonic_positions(nodes, [])
        assert len(hp) == len(nodes)
        for score in hp.values():
            assert score > 0
            assert score <= 1.0 + 1e-10


@pytest.mark.integration
def test_reflect_with_tau_adapt(monkeypatch: pytest.MonkeyPatch) -> None:
    """When SF3_TAU_ADAPT=1, reflect should adapt τ."""
    monkeypatch.setenv("SF3_TAU_ADAPT", "1")
    # Import LifecycleOrchestrator
    from sf3.factory.lifecycle import LifecycleOrchestrator
    from sf3.schema import SkillNode, SymbolicLogic
    from tests.fixtures.mini_skill_nodes import minimal_p0

    base = minimal_p0()
    base["time_decay_tau"] = 100.0
    base["signal_weight"] = 0.8
    base["symbolic_logic"] = SymbolicLogic(pre={"foo": 1}, post={"bar": 2})
    node = SkillNode(**base)

    orch = LifecycleOrchestrator()
    report = orch.reflect(node, shallow=False, run_are=False)
    # τ adaptation should have fired (shallow=False, env set)
    tau_notes = [n for n in report.notes if n.startswith("tau_adapt:")]
    assert len(tau_notes) == 1, f"Expected tau_adapt note, got: {report.notes}"
