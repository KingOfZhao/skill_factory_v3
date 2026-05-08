"""Sprint 10.3 / 11.3 — `sf3 doctor --edges` rendering helpers.

Splits the DOT generator, top-K-by-ARW table, and now the diff
machinery off from the CLI so all of them can be unit-tested without
firing up Typer. The CLI in :mod:`sf3.cli.doctor` only:

  1. resolves paths + flags (``--top-k`` / ``--min-arw`` / ``--dot`` /
     ``--diff`` / ``--show-unchanged``);
  2. loads the SkillNodes and edges from SQLite;
  3. delegates to the helpers in this module.

Conventions (locked with the user, 2026-05-08):

* **Node label** —
  ``"SK-ID-ABBREV\\nscore=0.91\\nlock:content"``
  (lock line is omitted when no lock tag is present).
* **Edge label** —
  ``"arw=0.83\\nupdated=2026-05-07"``
  (date only, no time component).
* **No PNG render** — `sf3` writes DOT only; users run `dot -Tpng`
  themselves. We do not pull `graphviz` into the dependency closure.

* **Snapshots (Sprint 11.3)** — every ``--edges`` invocation writes
  both a ``edges-<ISO>.dot`` and a sibling ``edges-<ISO>.json``. The
  JSON is the structured equivalent of the DOT, used by ``--diff`` to
  compare against the most recent prior snapshot. We never parse the
  DOT to recover state.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

from sf3.schema import SkillNode
from sf3.schema.network_edge import NetworkEdge

# ---------------------------------------------------------------------------
# DOT escaping
# ---------------------------------------------------------------------------


def _dot_escape(value: str) -> str:
    """Escape a string for use inside a DOT double-quoted label.

    DOT's label syntax treats ``\\n`` as a literal newline and ``"`` /
    ``\\`` as syntactic, so we have to escape them. Anything else is
    safe to ship verbatim.
    """
    return (
        value.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("\n", "\\n")
    )


# ---------------------------------------------------------------------------
# Node + edge label rendering
# ---------------------------------------------------------------------------


_LOCK_TAGS_IN_PRIORITY_ORDER: tuple[str, ...] = (
    "lock:content",
    "lock:pre",
    "lock:post",
)


def _node_lock_summary(node: SkillNode) -> str | None:
    """Return a comma-joined string of every ``lock:*`` tag on the node,
    or None if the node carries none. Sprint 10.1 introduced the
    convention; this is its first read-side consumer."""
    locks = [t for t in node.tags if t in _LOCK_TAGS_IN_PRIORITY_ORDER]
    locks.sort(
        key=lambda t: _LOCK_TAGS_IN_PRIORITY_ORDER.index(t)
    )
    return ", ".join(locks) if locks else None


def render_node_label(node: SkillNode) -> str:
    """Build the multi-line DOT label for a SkillNode."""
    parts = [node.id, f"score={node.validation_score:.2f}"]
    locks = _node_lock_summary(node)
    if locks:
        parts.append(locks)
    return _dot_escape("\n".join(parts))


def render_edge_label(edge: NetworkEdge) -> str:
    """Build the multi-line DOT label for a NetworkEdge."""
    return _dot_escape(
        f"arw={edge.attention_residual_weight:.2f}\n"
        f"updated={edge.updated_at.date().isoformat()}"
    )


# ---------------------------------------------------------------------------
# DOT renderer
# ---------------------------------------------------------------------------


def render_edges_dot(
    edges: Iterable[NetworkEdge],
    nodes: Iterable[SkillNode],
    *,
    min_arw: float = 0.0,
) -> str:
    """Render a directed Graphviz graph from `(edges, nodes)`.

    Edges with ARW below ``min_arw`` are excluded entirely; the only
    nodes emitted are the union of source/target ids on the
    surviving edges, plus any node whose id appears in ``nodes`` AND
    is referenced by an emitted edge.
    """
    edges_list = sorted(
        (e for e in edges if e.attention_residual_weight >= min_arw),
        key=lambda e: e.edge_id,
    )
    referenced_ids: set[str] = set()
    for e in edges_list:
        referenced_ids.add(e.source_id)
        referenced_ids.add(e.target_id)

    nodes_by_id = {n.id: n for n in nodes}
    node_lines: list[str] = []
    for sid in sorted(referenced_ids):
        n = nodes_by_id.get(sid)
        if n is None:
            label = _dot_escape(sid)  # orphan / unknown node
        else:
            label = render_node_label(n)
        node_lines.append(f'  "{sid}" [label="{label}"];')

    edge_lines: list[str] = []
    for e in edges_list:
        edge_lines.append(
            f'  "{e.source_id}" -> "{e.target_id}" '
            f'[label="{render_edge_label(e)}"];'
        )

    body = "\n".join(node_lines + edge_lines) if (node_lines or edge_lines) else ""
    return (
        "digraph SkillNetwork {\n"
        '  rankdir=LR;\n'
        '  node [shape=box, fontname="Helvetica"];\n'
        '  edge [fontname="Helvetica", fontsize=10];\n'
        f"{body}\n"
        "}\n"
    )


# ---------------------------------------------------------------------------
# Top-K table for terminal output
# ---------------------------------------------------------------------------


def top_k_arw_table(
    edges: Iterable[NetworkEdge],
    *,
    top_k: int = 10,
    min_arw: float = 0.0,
) -> list[dict]:
    """Return the top-K edges by ARW (descending), each as a dict
    ready for rich.print or json dump.
    """
    filtered = [e for e in edges if e.attention_residual_weight >= min_arw]
    filtered.sort(key=lambda e: e.attention_residual_weight, reverse=True)
    out: list[dict] = []
    for e in filtered[:top_k]:
        out.append(
            {
                "edge_id": e.edge_id,
                "source": e.source_id,
                "target": e.target_id,
                "kind": e.kind,
                "arw": round(e.attention_residual_weight, 4),
                "updated_at": e.updated_at.date().isoformat(),
            }
        )
    return out


# ---------------------------------------------------------------------------
# Sprint 11.3 — snapshot + diff
# ---------------------------------------------------------------------------


# Diff classes keyed by edge_id. We expose them as plain strings so the
# JSON / terminal renderers don't have to import an enum.
DiffKind = Literal["added", "removed", "weight_up", "weight_down", "unchanged"]


def snapshot_to_dict(
    edges: Iterable[NetworkEdge],
    *,
    snapshot_at: datetime | None = None,
) -> dict[str, Any]:
    """Serialise an edge list into the JSON shape we persist next to
    every ``edges-<ISO>.dot`` file.

    The schema is stable: ``--diff`` reads back this exact dict with
    :func:`load_snapshot`. We deliberately keep the timestamp +
    edges-as-list shape so a human can `jq .edges[]` over it.
    """
    when = snapshot_at or datetime.utcnow()
    out_edges: list[dict[str, Any]] = []
    for e in sorted(edges, key=lambda x: x.edge_id):
        out_edges.append(
            {
                "edge_id": e.edge_id,
                "source_id": e.source_id,
                "target_id": e.target_id,
                "kind": e.kind,
                "attention_residual_weight": e.attention_residual_weight,
                "updated_at": e.updated_at.isoformat(),
            }
        )
    return {
        "snapshot_at": when.isoformat(),
        "edge_count": len(out_edges),
        "edges": out_edges,
    }


def load_snapshot(path: Path) -> dict[str, Any]:
    """Read back a JSON snapshot written by :func:`snapshot_to_dict`."""
    return json.loads(path.read_text(encoding="utf-8"))


def find_latest_snapshot(
    directory: Path,
    *,
    exclude: Path | None = None,
) -> Path | None:
    """Return the most recent ``edges-*.json`` snapshot under ``directory``,
    or ``None`` if none exist.

    The ``edges-YYYYmmddTHHMMSS.json`` filename pattern sorts
    chronologically as a string, so we just take ``max``. Pass
    ``exclude`` when the caller has just written a fresh snapshot and
    wants the previous one.
    """
    if not directory.exists():
        return None
    candidates = sorted(directory.glob("edges-*.json"))
    if exclude is not None:
        # Resolve once so the equality check survives ``..`` etc.
        excl = exclude.resolve()
        candidates = [p for p in candidates if p.resolve() != excl]
    return candidates[-1] if candidates else None


def diff_edges(
    prev_snapshot: dict[str, Any] | None,
    curr_edges: Iterable[NetworkEdge],
) -> list[dict[str, Any]]:
    """Classify ``curr_edges`` against a previously persisted snapshot.

    Returns a deterministic list of diff rows, each shaped::

        {
            "diff_kind": "added" | "removed" | "weight_up"
                        | "weight_down" | "unchanged",
            "edge_id":   str,
            "source_id": str,
            "target_id": str,
            "edge_kind": str,            # depends_on / extends / ...
            "arw_before": float | None,  # None when added
            "arw_after":  float | None,  # None when removed
        }

    Sort order: by ``diff_kind`` group (added, removed, weight_up,
    weight_down, unchanged) then ``edge_id`` ascending. This keeps
    output stable across runs and makes the most actionable changes
    appear first.
    """
    prev_by_id: dict[str, dict[str, Any]] = {}
    if prev_snapshot is not None:
        for row in prev_snapshot.get("edges", []):
            prev_by_id[row["edge_id"]] = row

    curr_list = list(curr_edges)
    curr_by_id = {e.edge_id: e for e in curr_list}

    rows: list[dict[str, Any]] = []
    for eid, e in curr_by_id.items():
        prev = prev_by_id.get(eid)
        if prev is None:
            rows.append(
                {
                    "diff_kind": "added",
                    "edge_id": e.edge_id,
                    "source_id": e.source_id,
                    "target_id": e.target_id,
                    "edge_kind": e.kind,
                    "arw_before": None,
                    "arw_after": e.attention_residual_weight,
                }
            )
            continue
        before = float(prev["attention_residual_weight"])
        after = float(e.attention_residual_weight)
        if after == before:
            kind: DiffKind = "unchanged"
        elif after > before:
            kind = "weight_up"
        else:
            kind = "weight_down"
        rows.append(
            {
                "diff_kind": kind,
                "edge_id": e.edge_id,
                "source_id": e.source_id,
                "target_id": e.target_id,
                "edge_kind": e.kind,
                "arw_before": before,
                "arw_after": after,
            }
        )
    for eid, prev in prev_by_id.items():
        if eid in curr_by_id:
            continue
        rows.append(
            {
                "diff_kind": "removed",
                "edge_id": eid,
                "source_id": prev["source_id"],
                "target_id": prev["target_id"],
                "edge_kind": prev["kind"],
                "arw_before": float(prev["attention_residual_weight"]),
                "arw_after": None,
            }
        )

    _GROUP_ORDER: dict[str, int] = {
        "added": 0,
        "removed": 1,
        "weight_up": 2,
        "weight_down": 3,
        "unchanged": 4,
    }
    rows.sort(key=lambda r: (_GROUP_ORDER[r["diff_kind"]], r["edge_id"]))
    return rows


# ANSI colour codes. Empty strings when colour is disabled so the
# renderer's f-strings stay readable.
_ANSI_RESET = "\033[0m"
_ANSI_GREEN = "\033[32m"
_ANSI_RED = "\033[31m"
_ANSI_DIM = "\033[2m"


def _colour_for(diff_kind: str, *, color: bool) -> tuple[str, str]:
    """Return the ANSI prefix/suffix for a diff_kind, or ``("", "")``
    when colour is off."""
    if not color:
        return "", ""
    if diff_kind in ("added", "weight_up"):
        return _ANSI_GREEN, _ANSI_RESET
    if diff_kind in ("removed", "weight_down"):
        return _ANSI_RED, _ANSI_RESET
    return _ANSI_DIM, _ANSI_RESET


def _sigil_for(diff_kind: str) -> str:
    """Two-char sigil used at the start of every diff line.

    Mirrors the convention the user locked: ``+`` for any positive
    change (added or weight_up), ``-`` for any negative change
    (removed or weight_down), space for unchanged. The ASCII fallback
    is identical to the colour mode's prefix so a no-colour reader
    still gets the gist."""
    if diff_kind in ("added", "weight_up"):
        return "+"
    if diff_kind in ("removed", "weight_down"):
        return "-"
    return " "


def _format_arw_field(row: dict[str, Any]) -> str:
    """Render the ARW column for one diff row."""
    kind = row["diff_kind"]
    after = row["arw_after"]
    before = row["arw_before"]
    if kind == "added":
        return f"arw={after:.4f}"
    if kind == "removed":
        return f"arw={before:.4f}"
    if kind == "unchanged":
        return f"arw={after:.4f}"
    delta = after - before
    sign = "+" if delta >= 0 else ""
    return f"arw={before:.4f} -> {after:.4f}  ({sign}{delta:.4f})"


def render_diff_terminal(
    rows: Iterable[dict[str, Any]],
    *,
    color: bool,
    show_unchanged: bool = False,
) -> str:
    """Render a diff_edges() result for printing to a terminal.

    ``color`` should be set to True only when the output stream is a
    TTY and ``NO_COLOR`` is not set (the CLI handles that decision).
    ``show_unchanged`` defaults to False because the unchanged rows
    are usually noise; pass ``--show-unchanged`` to see them.
    """
    rows_list = list(rows)
    if not rows_list:
        return "(no edges to compare)\n"

    lines: list[str] = []
    unchanged_count = 0
    for row in rows_list:
        kind = row["diff_kind"]
        if kind == "unchanged":
            unchanged_count += 1
            if not show_unchanged:
                continue
        sigil = _sigil_for(kind)
        prefix, suffix = _colour_for(kind, color=color)
        arw_field = _format_arw_field(row)
        line = (
            f"{prefix}{sigil} {row['edge_id']:<14s}  {arw_field:<32s}  "
            f"{row['source_id']} -> {row['target_id']}  "
            f"({row['edge_kind']}, {kind}){suffix}"
        )
        lines.append(line)

    if unchanged_count and not show_unchanged:
        tail_prefix, tail_suffix = _colour_for("unchanged", color=color)
        lines.append(
            f"{tail_prefix}  ({unchanged_count} unchanged, "
            f"--show-unchanged to expand){tail_suffix}"
        )

    return "\n".join(lines) + "\n"
