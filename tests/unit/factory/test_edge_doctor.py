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
    diff_edges,
    find_latest_snapshot,
    load_snapshot,
    render_diff_terminal,
    render_edge_label,
    render_edges_dot,
    render_node_label,
    snapshot_to_dict,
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


# ---------------------------------------------------------------------------
# Sprint 11.3 — snapshot
# ---------------------------------------------------------------------------


def test_snapshot_to_dict_round_trip(tmp_path: Any) -> None:
    e1 = _edge(edge_id="E-Z", arw=0.4)
    e2 = _edge(edge_id="E-A", arw=0.6)
    when = datetime(2026, 5, 8, 12, 0, 0)
    snap = snapshot_to_dict([e1, e2], snapshot_at=when)

    # Edges sort by edge_id ascending so output is stable.
    assert snap["snapshot_at"] == "2026-05-08T12:00:00"
    assert snap["edge_count"] == 2
    assert [r["edge_id"] for r in snap["edges"]] == ["E-A", "E-Z"]
    assert snap["edges"][0]["attention_residual_weight"] == 0.6

    # Round-trip through disk should preserve the dict.
    p = tmp_path / "snap.json"
    import json
    p.write_text(json.dumps(snap), encoding="utf-8")
    loaded = load_snapshot(p)
    assert loaded == snap


def test_find_latest_snapshot_returns_none_for_missing_dir(
    tmp_path: Any,
) -> None:
    nonexistent = tmp_path / "nope"
    assert find_latest_snapshot(nonexistent) is None


def test_find_latest_snapshot_returns_none_when_empty(tmp_path: Any) -> None:
    assert find_latest_snapshot(tmp_path) is None


def test_find_latest_snapshot_picks_lexicographically_last(
    tmp_path: Any,
) -> None:
    (tmp_path / "edges-20260507T100000.json").write_text("{}")
    (tmp_path / "edges-20260508T235959.json").write_text("{}")
    (tmp_path / "edges-20260508T010000.json").write_text("{}")
    latest = find_latest_snapshot(tmp_path)
    assert latest is not None
    assert latest.name == "edges-20260508T235959.json"


def test_find_latest_snapshot_excludes_self(tmp_path: Any) -> None:
    p1 = tmp_path / "edges-20260507T100000.json"
    p2 = tmp_path / "edges-20260508T235959.json"
    p1.write_text("{}")
    p2.write_text("{}")
    latest = find_latest_snapshot(tmp_path, exclude=p2)
    assert latest is not None
    assert latest.name == p1.name


# ---------------------------------------------------------------------------
# Sprint 11.3 — diff classification
# ---------------------------------------------------------------------------


def _snap(edges: list[NetworkEdge]) -> dict:
    return snapshot_to_dict(edges, snapshot_at=datetime(2026, 5, 8, 0, 0, 0))


def test_diff_edges_no_prior_marks_everything_added() -> None:
    e1 = _edge(edge_id="E-1", arw=0.5)
    e2 = _edge(edge_id="E-2", arw=0.7)
    rows = diff_edges(None, [e1, e2])
    assert [(r["edge_id"], r["diff_kind"]) for r in rows] == [
        ("E-1", "added"),
        ("E-2", "added"),
    ]
    # arw_before is None, arw_after carries the live value.
    assert rows[0]["arw_before"] is None
    assert rows[0]["arw_after"] == 0.5


def test_diff_edges_added_and_removed() -> None:
    prev = _snap([_edge(edge_id="E-A", arw=0.4)])
    curr = [_edge(edge_id="E-B", arw=0.6)]
    rows = diff_edges(prev, curr)
    kinds = {r["edge_id"]: r["diff_kind"] for r in rows}
    assert kinds == {"E-B": "added", "E-A": "removed"}


def test_diff_edges_weight_up_and_down() -> None:
    prev = _snap(
        [
            _edge(edge_id="E-UP", arw=0.30),
            _edge(edge_id="E-DOWN", arw=0.80),
        ]
    )
    curr = [
        _edge(edge_id="E-UP", arw=0.50),
        _edge(edge_id="E-DOWN", arw=0.20),
    ]
    rows = diff_edges(prev, curr)
    by_id = {r["edge_id"]: r for r in rows}
    assert by_id["E-UP"]["diff_kind"] == "weight_up"
    assert by_id["E-UP"]["arw_before"] == 0.30
    assert by_id["E-UP"]["arw_after"] == 0.50
    assert by_id["E-DOWN"]["diff_kind"] == "weight_down"


def test_diff_edges_unchanged_when_arw_equal() -> None:
    prev = _snap([_edge(edge_id="E-EQ", arw=0.42)])
    curr = [_edge(edge_id="E-EQ", arw=0.42)]
    rows = diff_edges(prev, curr)
    assert rows[0]["diff_kind"] == "unchanged"


def test_diff_edges_sort_order_groups_then_id() -> None:
    prev = _snap(
        [
            _edge(edge_id="E-OLD", arw=0.50),  # will be removed
            _edge(edge_id="E-DROP", arw=0.80), # will go down to 0.30
            _edge(edge_id="E-KEEP", arw=0.40), # will stay
            _edge(edge_id="E-RAISE", arw=0.20), # will go up to 0.60
        ]
    )
    curr = [
        _edge(edge_id="E-NEW", arw=0.55),     # added
        _edge(edge_id="E-DROP", arw=0.30),
        _edge(edge_id="E-KEEP", arw=0.40),
        _edge(edge_id="E-RAISE", arw=0.60),
    ]
    rows = diff_edges(prev, curr)
    # Groups: added (0), removed (1), weight_up (2), weight_down (3),
    # unchanged (4); within each group, edge_id ascending.
    assert [(r["diff_kind"], r["edge_id"]) for r in rows] == [
        ("added", "E-NEW"),
        ("removed", "E-OLD"),
        ("weight_up", "E-RAISE"),
        ("weight_down", "E-DROP"),
        ("unchanged", "E-KEEP"),
    ]


# ---------------------------------------------------------------------------
# Sprint 11.3 — terminal renderer
# ---------------------------------------------------------------------------


def _diff_fixture() -> list[dict]:
    prev = _snap(
        [
            _edge(edge_id="E-UNCH", arw=0.40),
            _edge(edge_id="E-UP", arw=0.30),
            _edge(edge_id="E-OLD", arw=0.50),
        ]
    )
    curr = [
        _edge(edge_id="E-NEW", arw=0.70),
        _edge(edge_id="E-UNCH", arw=0.40),
        _edge(edge_id="E-UP", arw=0.55),
    ]
    return diff_edges(prev, curr)


def test_render_diff_terminal_no_color_uses_plus_minus_sigils() -> None:
    rows = _diff_fixture()
    out = render_diff_terminal(rows, color=False)
    # Each visible diff line starts with a sigil; we hide unchanged
    # by default but show the summary line.
    visible_lines = [line for line in out.splitlines() if line.strip()]
    sigils = [line[0] for line in visible_lines]
    assert sigils.count("+") >= 2  # added + weight_up
    assert sigils.count("-") >= 1  # removed (weight_down absent)
    # No ANSI escapes when colour is off.
    assert "\033[" not in out


def test_render_diff_terminal_color_emits_ansi_escapes() -> None:
    rows = _diff_fixture()
    out = render_diff_terminal(rows, color=True)
    assert "\033[32m" in out  # green for added / weight_up
    assert "\033[31m" in out  # red for removed
    assert "\033[0m" in out   # reset


def test_render_diff_terminal_summarises_unchanged_by_default() -> None:
    rows = _diff_fixture()
    out = render_diff_terminal(rows, color=False)
    # Unchanged row not listed individually...
    assert "E-UNCH" not in out
    # ... but a summary line is present.
    assert "1 unchanged" in out


def test_render_diff_terminal_show_unchanged_lists_them() -> None:
    rows = _diff_fixture()
    out = render_diff_terminal(rows, color=False, show_unchanged=True)
    assert "E-UNCH" in out


def test_render_diff_terminal_empty_returns_no_edges_to_compare() -> None:
    out = render_diff_terminal([], color=False)
    assert "no edges to compare" in out


def test_render_diff_terminal_arrow_format_includes_delta() -> None:
    """weight_up / weight_down rows should show 'before -> after  (+/-delta)'."""
    rows = _diff_fixture()
    out = render_diff_terminal(rows, color=False)
    # E-UP went 0.30 -> 0.55, +0.25
    assert "0.3000 -> 0.5500" in out
    assert "(+0.2500)" in out
