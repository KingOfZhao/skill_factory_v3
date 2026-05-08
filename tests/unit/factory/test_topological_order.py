"""Sprint 11.1 — pure-fn tests for resolve_topological_order.

The lifecycle integration is exercised in test_lifecycle_topo_order.py;
this file pins down the algorithm itself: linear chains, diamonds,
cycles, disconnected nodes, corpus-scoped edges, and the
signal_weight-DESC tie-break.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sf3.factory.topological_order import (
    ORDERING_SOURCE_FALLBACK_CYCLE,
    ORDERING_SOURCE_FALLBACK_NO_EDGES,
    resolve_topological_order,
)
from sf3.schema import SkillNode
from sf3.schema.network_edge import NetworkEdge
from tests.fixtures.mini_skill_nodes import minimal_p0


def _node(sid: str, *, signal: float = 0.5, **over: Any) -> SkillNode:
    """Build a SkillNode with overridable signal_weight and id."""
    p = minimal_p0()
    p.update(over)
    p["id"] = sid
    p["signal_weight"] = signal
    return SkillNode(**p)


def _depends_on(source: str, target: str, *, edge_id: str | None = None) -> NetworkEdge:
    return NetworkEdge(
        edge_id=edge_id or f"E-{source}-{target}",
        source_id=source,
        target_id=target,
        kind="depends_on",
        weight=1.0,
        attention_residual_weight=0.5,
        created_at=datetime(2026, 5, 8),
    )


def _ids(nodes: list[SkillNode]) -> list[str]:
    return [n.id for n in nodes]


# ---------------------------------------------------------------------------
# Empty / no-edges fallback
# ---------------------------------------------------------------------------


def test_no_edges_falls_back_to_signal_desc() -> None:
    nodes = [
        _node("SK-A", signal=0.3),
        _node("SK-B", signal=0.9),
        _node("SK-C", signal=0.6),
    ]
    ordered, src = resolve_topological_order(nodes, [], direction="asc")
    assert src == ORDERING_SOURCE_FALLBACK_NO_EDGES
    # signal_desc tie-break: 0.9, 0.6, 0.3.
    assert _ids(ordered) == ["SK-B", "SK-C", "SK-A"]


def test_empty_corpus_returns_empty_with_no_edges_fallback() -> None:
    """An empty corpus has no edges by definition; the fallback marker
    is correct and the call doesn't blow up."""
    ordered, src = resolve_topological_order([], [], direction="asc")
    assert ordered == []
    assert src == ORDERING_SOURCE_FALLBACK_NO_EDGES


# ---------------------------------------------------------------------------
# Linear chain
# ---------------------------------------------------------------------------


def test_linear_chain_topo_asc_puts_upstream_first() -> None:
    """A → B → C means A depends_on B depends_on C.
    Upstream is C (no-one depends on C transitively from outside),
    downstream is A. topo_asc must visit C → B → A."""
    nodes = [
        _node("SK-A", signal=0.7),
        _node("SK-B", signal=0.5),
        _node("SK-C", signal=0.3),
    ]
    edges = [_depends_on("SK-A", "SK-B"), _depends_on("SK-B", "SK-C")]
    ordered, src = resolve_topological_order(nodes, edges, direction="asc")
    assert src == "topo_asc"
    assert _ids(ordered) == ["SK-C", "SK-B", "SK-A"]


def test_linear_chain_topo_desc_puts_downstream_first() -> None:
    nodes = [
        _node("SK-A", signal=0.7),
        _node("SK-B", signal=0.5),
        _node("SK-C", signal=0.3),
    ]
    edges = [_depends_on("SK-A", "SK-B"), _depends_on("SK-B", "SK-C")]
    ordered, src = resolve_topological_order(nodes, edges, direction="desc")
    assert src == "topo_desc"
    assert _ids(ordered) == ["SK-A", "SK-B", "SK-C"]


# ---------------------------------------------------------------------------
# Diamond
# ---------------------------------------------------------------------------


def test_diamond_topo_asc_orders_root_first_then_branches_then_leaf() -> None:
    """    SK-D depends_on SK-B
    SK-D depends_on SK-C
    SK-B depends_on SK-A
    SK-C depends_on SK-A
    Upstream-first ⇒ A → {B,C} → D. Tie-break inside the {B,C}
    level must be signal_weight DESC (so B(0.6) before C(0.4)).
    """
    nodes = [
        _node("SK-A", signal=0.9),
        _node("SK-B", signal=0.6),
        _node("SK-C", signal=0.4),
        _node("SK-D", signal=0.7),
    ]
    edges = [
        _depends_on("SK-D", "SK-B"),
        _depends_on("SK-D", "SK-C"),
        _depends_on("SK-B", "SK-A"),
        _depends_on("SK-C", "SK-A"),
    ]
    ordered, src = resolve_topological_order(nodes, edges, direction="asc")
    assert src == "topo_asc"
    assert _ids(ordered) == ["SK-A", "SK-B", "SK-C", "SK-D"]


# ---------------------------------------------------------------------------
# Cycle fallback
# ---------------------------------------------------------------------------


def test_cycle_falls_back_to_signal_desc() -> None:
    """A → B → C → A (cycle). Kahn's can't pop every node; we must
    fall back to signal_desc and surface the marker."""
    nodes = [
        _node("SK-A", signal=0.3),
        _node("SK-B", signal=0.9),
        _node("SK-C", signal=0.6),
    ]
    edges = [
        _depends_on("SK-A", "SK-B"),
        _depends_on("SK-B", "SK-C"),
        _depends_on("SK-C", "SK-A"),
    ]
    ordered, src = resolve_topological_order(nodes, edges, direction="asc")
    assert src == ORDERING_SOURCE_FALLBACK_CYCLE
    assert _ids(ordered) == ["SK-B", "SK-C", "SK-A"]


# ---------------------------------------------------------------------------
# Disconnected nodes
# ---------------------------------------------------------------------------


def test_disconnected_nodes_appear_in_result_via_signal_tie_break() -> None:
    """A → B is connected; X is isolated. X must still appear in the
    output, ordered by its signal_weight against the other zero-indegree
    nodes (here: SK-B, signal 0.5, and SK-X, signal 0.9).
    """
    nodes = [
        _node("SK-A", signal=0.3),
        _node("SK-B", signal=0.5),
        _node("SK-X", signal=0.9),
    ]
    edges = [_depends_on("SK-A", "SK-B")]
    ordered, src = resolve_topological_order(nodes, edges, direction="asc")
    assert src == "topo_asc"
    # Zero in-degree initially: SK-B (target of the edge) and SK-X
    # (isolated). Tie-break signal_desc: SK-X (0.9) before SK-B (0.5).
    # SK-A has in-degree 0 in the reversed graph too, since asc reverses
    # edges. Wait — actually for asc we reverse to (B → A), so:
    #   A.in_degree (asc) = 1   (from B → A)
    #   B.in_degree (asc) = 0
    #   X.in_degree (asc) = 0
    # Heap order: X(0.9), B(0.5). After B, A unlocks. ⇒ X, B, A.
    assert _ids(ordered) == ["SK-X", "SK-B", "SK-A"]


# ---------------------------------------------------------------------------
# Corpus-scoped edges
# ---------------------------------------------------------------------------


def test_edges_outside_corpus_are_ignored() -> None:
    """Edge (SK-A → SK-NOPE) where SK-NOPE isn't in the corpus must be
    treated as if it didn't exist. Otherwise SK-A would forever wait
    for a node that never enters the topo queue."""
    nodes = [_node("SK-A", signal=0.5), _node("SK-B", signal=0.7)]
    edges = [
        _depends_on("SK-A", "SK-NOPE"),  # SK-NOPE not in corpus
        _depends_on("SK-A", "SK-B"),
    ]
    ordered, src = resolve_topological_order(nodes, edges, direction="asc")
    assert src == "topo_asc"
    # SK-NOPE edge is dropped. asc reverses (A→B → B→A); B is upstream.
    assert _ids(ordered) == ["SK-B", "SK-A"]


def test_only_non_depends_on_edges_falls_back_to_no_edges() -> None:
    """An ``extends`` or ``related_to`` edge must NOT influence the
    topological sort; only ``depends_on`` does. With no depends_on
    edges the resolver returns the no-edges fallback marker."""
    nodes = [_node("SK-A", signal=0.3), _node("SK-B", signal=0.9)]
    edges = [
        NetworkEdge(
            edge_id="E-EXT",
            source_id="SK-A",
            target_id="SK-B",
            kind="extends",  # NOT depends_on
            weight=1.0,
            attention_residual_weight=0.5,
            created_at=datetime(2026, 5, 8),
        ),
    ]
    ordered, src = resolve_topological_order(nodes, edges, direction="asc")
    assert src == ORDERING_SOURCE_FALLBACK_NO_EDGES
    assert _ids(ordered) == ["SK-B", "SK-A"]


# ---------------------------------------------------------------------------
# Tiebreak determinism
# ---------------------------------------------------------------------------


def test_tiebreak_is_signal_weight_desc_then_id() -> None:
    """Two nodes at the same in-degree level with the SAME signal_weight
    must tie-break on id (ascending lexicographically)."""
    nodes = [
        _node("SK-Z", signal=0.5),
        _node("SK-A", signal=0.5),
        _node("SK-M", signal=0.5),
    ]
    # No edges → the no-edges fallback also uses (-signal, id) → the
    # output order is alphabetic when signals are equal.
    ordered, src = resolve_topological_order(nodes, [], direction="asc")
    assert src == ORDERING_SOURCE_FALLBACK_NO_EDGES
    assert _ids(ordered) == ["SK-A", "SK-M", "SK-Z"]
