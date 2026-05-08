"""Sprint 11.3 — pure tests for `sf3 doctor --node SK-X`.

Covers:
* unknown node returns None
* in/out edges are split by source vs target match
* sort: ARW desc, edge_id asc as tie-break
* top-K cap with `more` count
* corpus with no edges still produces a clean report
* render: validation_score / signal_weight / tags / "and N more" badge
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sf3.factory.node_inspector import (
    NodeInspection,
    inspect_node,
    render_node_inspection,
    to_dict,
)
from sf3.schema import SkillNode
from sf3.schema.network_edge import NetworkEdge
from tests.fixtures.mini_skill_nodes import minimal_p0


def _node(*, id: str = "SK-CENTER", **over: Any) -> SkillNode:
    p = minimal_p0()
    p["id"] = id
    p.update(over)
    return SkillNode(**p)


def _edge(
    *,
    edge_id: str,
    source_id: str,
    target_id: str,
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
# inspect_node behaviour
# ---------------------------------------------------------------------------


def test_inspect_unknown_node_returns_none() -> None:
    nodes = [_node(id="SK-A")]
    out = inspect_node("SK-MISSING", nodes, [], top_k=10)
    assert out is None


def test_inspect_separates_in_and_out_edges() -> None:
    n = _node(id="SK-CTR")
    in_edge = _edge(edge_id="E-IN", source_id="SK-X", target_id="SK-CTR")
    out_edge = _edge(edge_id="E-OUT", source_id="SK-CTR", target_id="SK-Y")
    unrelated = _edge(edge_id="E-MISS", source_id="SK-A", target_id="SK-B")

    insp = inspect_node("SK-CTR", [n], [in_edge, out_edge, unrelated], top_k=10)

    assert insp is not None
    assert [e.edge_id for e in insp.in_edges_top] == ["E-IN"]
    assert [e.edge_id for e in insp.out_edges_top] == ["E-OUT"]
    assert insp.in_edges_more == 0
    assert insp.out_edges_more == 0


def test_inspect_sorts_by_arw_desc_then_edge_id_asc() -> None:
    n = _node(id="SK-CTR")
    edges = [
        _edge(edge_id="E-LOW", source_id="SK-A", target_id="SK-CTR", arw=0.1),
        _edge(edge_id="E-MID-B", source_id="SK-A", target_id="SK-CTR", arw=0.5),
        _edge(edge_id="E-MID-A", source_id="SK-A", target_id="SK-CTR", arw=0.5),
        _edge(edge_id="E-HIGH", source_id="SK-A", target_id="SK-CTR", arw=0.9),
    ]
    insp = inspect_node("SK-CTR", [n], edges, top_k=10)
    assert insp is not None
    # ARW desc primary; edge_id asc breaks the tie between E-MID-A and E-MID-B.
    assert [e.edge_id for e in insp.in_edges_top] == [
        "E-HIGH",
        "E-MID-A",
        "E-MID-B",
        "E-LOW",
    ]


def test_inspect_top_k_caps_lists_and_reports_more() -> None:
    n = _node(id="SK-CTR")
    edges = [
        _edge(
            edge_id=f"E-{i:03d}",
            source_id="SK-A",
            target_id="SK-CTR",
            arw=0.5 - (i * 0.001),  # all distinct, decreasing
        )
        for i in range(15)
    ]
    insp = inspect_node("SK-CTR", [n], edges, top_k=10)
    assert insp is not None
    assert len(insp.in_edges_top) == 10
    assert insp.in_edges_more == 5
    # Top-10 must be the 10 highest ARW (E-000 .. E-009).
    assert [e.edge_id for e in insp.in_edges_top] == [
        f"E-{i:03d}" for i in range(10)
    ]


def test_inspect_node_with_no_edges_returns_empty_lists() -> None:
    n = _node(id="SK-LONE")
    insp = inspect_node("SK-LONE", [n], [], top_k=10)
    assert insp is not None
    assert insp.in_edges_top == []
    assert insp.out_edges_top == []
    assert insp.in_edges_more == 0
    assert insp.out_edges_more == 0


def test_inspect_handles_only_in_or_only_out_edges() -> None:
    n = _node(id="SK-IN-ONLY")
    edges = [
        _edge(
            edge_id=f"E-IN{i}",
            source_id=f"SK-SRC{i}",
            target_id="SK-IN-ONLY",
            arw=0.5,
        )
        for i in range(3)
    ]
    insp = inspect_node("SK-IN-ONLY", [n], edges, top_k=10)
    assert insp is not None
    assert len(insp.in_edges_top) == 3
    assert insp.out_edges_top == []


# ---------------------------------------------------------------------------
# to_dict
# ---------------------------------------------------------------------------


def test_to_dict_serialises_inspection_for_json() -> None:
    n = _node(id="SK-CTR", validation_score=0.91, signal_weight=0.85)
    in_edge = _edge(edge_id="E-IN", source_id="SK-X", target_id="SK-CTR")
    insp = inspect_node("SK-CTR", [n], [in_edge], top_k=10)
    assert insp is not None
    d = to_dict(insp)
    assert d["node"]["id"] == "SK-CTR"
    assert d["node"]["validation_score"] == 0.91
    assert d["node"]["signal_weight"] == 0.85
    assert d["in_edges"]["top"][0]["edge_id"] == "E-IN"
    assert d["in_edges"]["more"] == 0
    assert d["out_edges"]["top"] == []


# ---------------------------------------------------------------------------
# render_node_inspection
# ---------------------------------------------------------------------------


def test_render_includes_score_signal_and_tags() -> None:
    n = _node(
        id="SK-CTR",
        validation_score=0.876,
        signal_weight=0.654,
        tags=["lock:content"],
    )
    insp = inspect_node("SK-CTR", [n], [], top_k=10)
    assert insp is not None
    out = render_node_inspection(insp)
    assert "SK-CTR" in out
    assert "0.876" in out
    assert "0.654" in out
    assert "lock:content" in out


def test_render_node_with_no_tags_shows_none() -> None:
    n = _node(id="SK-CTR", tags=[])
    insp = inspect_node("SK-CTR", [n], [], top_k=10)
    assert insp is not None
    out = render_node_inspection(insp)
    assert "tags" in out
    assert "(none)" in out


def test_render_includes_more_count_when_truncated() -> None:
    n = _node(id="SK-CTR")
    edges = [
        _edge(
            edge_id=f"E-{i:03d}",
            source_id="SK-A",
            target_id="SK-CTR",
            arw=0.5 - (i * 0.001),
        )
        for i in range(15)
    ]
    insp = inspect_node("SK-CTR", [n], edges, top_k=10)
    assert insp is not None
    out = render_node_inspection(insp)
    assert "5 more" in out


def test_render_no_edges_shows_none_blocks() -> None:
    # Set tags=[<non-empty>] so the only "(none)" tokens come from
    # the two empty edge blocks, not the tags line.
    n = _node(id="SK-LONE", tags=["some_tag"])
    insp = inspect_node("SK-LONE", [n], [], top_k=10)
    assert insp is not None
    out = render_node_inspection(insp)
    assert out.count("(none)") == 2


def test_render_emits_each_edge_row_in_order() -> None:
    n = _node(id="SK-CTR")
    edges = [
        _edge(
            edge_id="E-HIGH", source_id="SK-A", target_id="SK-CTR", arw=0.9
        ),
        _edge(
            edge_id="E-LOW", source_id="SK-B", target_id="SK-CTR", arw=0.1
        ),
    ]
    insp = inspect_node("SK-CTR", [n], edges, top_k=10)
    assert insp is not None
    out = render_node_inspection(insp)
    # E-HIGH must appear before E-LOW because ARW is sorted desc.
    assert out.index("E-HIGH") < out.index("E-LOW")


def test_inspection_dataclass_is_immutable() -> None:
    n = _node(id="SK-CTR")
    insp = inspect_node("SK-CTR", [n], [], top_k=10)
    assert isinstance(insp, NodeInspection)
    # frozen=True means setattr raises FrozenInstanceError on dataclass.
    import dataclasses
    try:
        insp.in_edges_more = 99  # type: ignore[misc]
    except dataclasses.FrozenInstanceError:
        return
    raise AssertionError("NodeInspection should be frozen")
