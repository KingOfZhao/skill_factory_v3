"""Sprint 10.3 — `sf3 doctor --edges` rendering helpers.

Splits the DOT generator and the top-K-by-ARW table off from the CLI so
both can be unit-tested without firing up Typer. The CLI in
:mod:`sf3.cli.doctor` only:

  1. resolves paths + flags (``--top-k`` / ``--min-arw`` / ``--dot``);
  2. loads the SkillNodes and edges from SQLite;
  3. delegates to :func:`render_edges_dot` and :func:`top_k_arw_table`.

Conventions (locked with the user, 2026-05-08):

* **Node label** —
  ``"SK-ID-ABBREV\\nscore=0.91\\nlock:content"``
  (lock line is omitted when no lock tag is present).
* **Edge label** —
  ``"arw=0.83\\nupdated=2026-05-07"``
  (date only, no time component).
* **No PNG render** — `sf3` writes DOT only; users run `dot -Tpng`
  themselves. We do not pull `graphviz` into the dependency closure.
"""

from __future__ import annotations

from collections.abc import Iterable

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
