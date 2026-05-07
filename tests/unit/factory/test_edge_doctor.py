"""Sprint 10.3 — pure-function tests for edge_doctor.

Covers:
* DOT escaping (special chars in ids / labels)
* node label format (id / score / optional lock summary)
* edge label format (arw + updated date, no time)
* render_edges_dot honours min_arw
* top_k_arw_table descending, capped at K, honours min_arw
* lock summary covers all three lock kinds
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sf3.factory.edge_doctor import (
    _dot_escape,
    render_edge_label,
    render_edges_dot,
    render_node_label,
    top_k_arw_table,
)
from sf3.schema import SkillNode
from sf3.schema.network_edge import NetworkEdge
from tests.fixtures.mini_skill_nodes import minimal_p0


def _node(**over: Any) -> SkillNode:
    p = minimal_p0()
    p.update(over)
    return SkillNode(**p)


def _edge(
    *,
    edge_id: str = "E-T1",
    source_id: str = "SK-A",
    target_id: str = "SK-B",
    arw: float = 0.5,
    updated_at: datetime | None = None,
) -> NetworkEdge:
    ca = datetime(2026, 5, 8, 12, 0, 0)
    return NetworkEdge(
        edge_id=edge_id,
        source_id=source_id,
        target_id=target_id,
        kind="depends_on",
        weight=1.0,
        attention_residual_weight=arw,
        created_at=ca,
        updated_at=updated_at or ca,
    )


# ---------------------------------------------------------------------------
# DOT escape
# ---------------------------------------------------------------------------


def test_dot_escape_handles_quotes_backslashes_newlines() -> None:
    assert _dot_escape('a"b') == 'a\\"b'
    assert _dot_escape("a\\b") == "a\\\\b"
    assert _dot_escape("a\nb") == "a\\nb"


# ---------------------------------------------------------------------------
# Node + edge labels
# ---------------------------------------------------------------------------


def test_render_node_label_basic() -> None:
    n = _node(id="SK-LABEL-1", validation_score=0.91, tags=[])
    label = render_node_label(n)
    # Two lines: id, score; no lock line.
    assert label == "SK-LABEL-1\\nscore=0.91"


def test_render_node_label_with_lock_content() -> None:
    n = _node(
        id="SK-LOCKED",
        validation_score=0.91,
        tags=["lock:content", "domain:meta/self"],
    )
    label = render_node_label(n)
    assert label == "SK-LOCKED\\nscore=0.91\\nlock:content"


def test_render_node_label_with_multiple_locks_priority_order() -> None:
    """All three lock tags appear in priority order: content, pre, post."""
    n = _node(
        id="SK-MULTI",
        validation_score=0.85,
        tags=["lock:post", "lock:content", "lock:pre", "extra"],
    )
    label = render_node_label(n)
    assert label == "SK-MULTI\\nscore=0.85\\nlock:content, lock:pre, lock:post"


def test_render_edge_label_uses_date_only_no_time() -> None:
    e = NetworkEdge(
        edge_id="E-DATE",
        source_id="SK-A",
        target_id="SK-B",
        kind="depends_on",
        weight=1.0,
        attention_residual_weight=0.8333,
        created_at=datetime(2026, 5, 7, 0, 0, 0),
        updated_at=datetime(2026, 5, 7, 23, 20, 2, 30612),
    )
    assert render_edge_label(e) == "arw=0.83\\nupdated=2026-05-07"


# ---------------------------------------------------------------------------
# render_edges_dot — graph-level rendering
# ---------------------------------------------------------------------------


def test_render_edges_dot_emits_digraph_with_helvetica_defaults() -> None:
    nodes = [_node(id="SK-A"), _node(id="SK-B")]
    edges = [_edge(edge_id="E-X", source_id="SK-A", target_id="SK-B")]
    dot = render_edges_dot(edges, nodes)

    assert dot.startswith("digraph SkillNetwork {\n")
    assert dot.endswith("}\n")
    assert 'rankdir=LR;' in dot
    assert 'node [shape=box, fontname="Helvetica"];' in dot
    assert 'edge [fontname="Helvetica", fontsize=10];' in dot


def test_render_edges_dot_includes_node_and_edge_with_labels() -> None:
    nodes = [
        _node(id="SK-A", validation_score=0.9),
        _node(id="SK-B", validation_score=0.7),
    ]
    e = _edge(
        edge_id="E-AB",
        source_id="SK-A",
        target_id="SK-B",
        arw=0.5,
        updated_at=datetime(2026, 5, 8, 1, 2, 3),
    )
    dot = render_edges_dot([e], nodes)
    # Two node lines + 1 edge line.
    assert '"SK-A" [label="SK-A\\nscore=0.90"];' in dot
    assert '"SK-B" [label="SK-B\\nscore=0.70"];' in dot
    assert '"SK-A" -> "SK-B"' in dot
    assert "arw=0.50" in dot
    assert "updated=2026-05-08" in dot


def test_render_edges_dot_filters_below_min_arw() -> None:
    nodes = [_node(id="SK-A"), _node(id="SK-B"), _node(id="SK-C")]
    edges = [
        _edge(edge_id="E-AB", source_id="SK-A", target_id="SK-B", arw=0.3),
        _edge(edge_id="E-BC", source_id="SK-B", target_id="SK-C", arw=0.8),
    ]
    dot = render_edges_dot(edges, nodes, min_arw=0.5)
    # Filtered edge must not appear.
    assert "E-AB" not in dot
    assert '"SK-A"' not in dot, "orphan node from filtered edge must not appear"
    assert "E-BC" not in dot, "edge_id is internal — only labels are rendered"
    # The surviving edge brings SK-B and SK-C into scope.
    assert '"SK-B"' in dot
    assert '"SK-C"' in dot


def test_render_edges_dot_unknown_node_falls_back_to_id_label() -> None:
    """An edge can reference a SkillNode that wasn't passed in (e.g. it
    was deleted from SQLite after ARE last touched the edge). The DOT
    output must still emit a node entry, falling back to the id."""
    edges = [_edge(source_id="SK-X", target_id="SK-Y", arw=0.7)]
    dot = render_edges_dot(edges, nodes=[])
    assert '"SK-X" [label="SK-X"];' in dot
    assert '"SK-Y" [label="SK-Y"];' in dot


# ---------------------------------------------------------------------------
# top_k_arw_table
# ---------------------------------------------------------------------------


def test_top_k_arw_table_sorts_descending_and_caps_at_k() -> None:
    edges = [
        _edge(edge_id=f"E-{i}", source_id=f"SK-{i}", target_id=f"SK-{i + 1}", arw=arw)
        for i, arw in enumerate([0.1, 0.9, 0.5, 0.7, 0.3])
    ]
    table = top_k_arw_table(edges, top_k=3)
    assert [row["arw"] for row in table] == [0.9, 0.7, 0.5]


def test_top_k_arw_table_honours_min_arw_filter() -> None:
    edges = [
        _edge(edge_id="E-LO", arw=0.1),
        _edge(edge_id="E-HI", arw=0.9),
    ]
    table = top_k_arw_table(edges, top_k=10, min_arw=0.5)
    assert len(table) == 1
    assert table[0]["edge_id"] == "E-HI"


def test_top_k_arw_table_row_shape() -> None:
    e = _edge(
        edge_id="E-ROW",
        source_id="SK-A",
        target_id="SK-B",
        arw=0.6789,
        updated_at=datetime(2026, 5, 8, 9, 30, 0),
    )
    table = top_k_arw_table([e], top_k=10)
    assert table == [
        {
            "edge_id": "E-ROW",
            "source": "SK-A",
            "target": "SK-B",
            "kind": "depends_on",
            "arw": 0.6789,
            "updated_at": "2026-05-08",
        }
    ]
