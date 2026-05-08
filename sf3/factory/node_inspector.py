"""Sprint 11.3 — `sf3 doctor --node SK-X` neighbourhood inspector.

Pulls a single SkillNode plus its in/out edges (sorted by ARW desc,
capped at top-K) into a structured report, plus a terminal renderer.
The CLI in :mod:`sf3.cli.doctor` only resolves flags + I/O; this
module is pure.

Conventions (locked with the user, 2026-05-08):

* **Upstream / downstream** uses graph-arrow direction, not the
  semantic direction of any specific edge kind. That is:

    in-edge  (``X -> SK-Y`` with target=SK-Y)  -> "upstream of SK-Y"
    out-edge (``SK-Y -> X`` with source=SK-Y)  -> "downstream of SK-Y"

  For ``kind=depends_on`` this means "upstream" lists the nodes that
  depend on SK-Y. We considered flipping the semantics per-kind but
  it would surprise readers who scan multiple node reports in one
  session. The terminal renderer lists the edge ``kind`` on every
  line so a reader can re-derive the semantic direction if needed.

* **Top-K cap** — both lists are clipped at ``top_k`` (default 10).
  The clipped count is surfaced as ``in_edges_more`` /
  ``out_edges_more`` so the renderer can append an
  ``and N more`` hint.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from sf3.schema import SkillNode
from sf3.schema.network_edge import NetworkEdge


@dataclass(frozen=True, slots=True)
class NodeInspection:
    """Frozen result returned by :func:`inspect_node`."""

    node: SkillNode
    in_edges_top: list[NetworkEdge]   # sorted ARW desc, capped at top_k
    in_edges_more: int                 # count beyond the cap (>= 0)
    out_edges_top: list[NetworkEdge]
    out_edges_more: int


def inspect_node(
    node_id: str,
    nodes: Iterable[SkillNode],
    edges: Iterable[NetworkEdge],
    *,
    top_k: int = 10,
) -> NodeInspection | None:
    """Build a :class:`NodeInspection` for ``node_id`` or ``None`` if
    the node is not in the corpus.

    Edges are filtered by source/target match against ``node_id`` and
    sorted by ``attention_residual_weight`` descending, with
    ``edge_id`` ascending as a deterministic tie-break.
    """
    nodes_by_id = {n.id: n for n in nodes}
    node = nodes_by_id.get(node_id)
    if node is None:
        return None

    edges_list = list(edges)

    def _key(e: NetworkEdge) -> tuple[float, str]:
        # ARW desc via negation, then edge_id asc for stable order.
        return (-e.attention_residual_weight, e.edge_id)

    in_all = sorted(
        (e for e in edges_list if e.target_id == node_id), key=_key
    )
    out_all = sorted(
        (e for e in edges_list if e.source_id == node_id), key=_key
    )

    return NodeInspection(
        node=node,
        in_edges_top=in_all[:top_k],
        in_edges_more=max(0, len(in_all) - top_k),
        out_edges_top=out_all[:top_k],
        out_edges_more=max(0, len(out_all) - top_k),
    )


def to_dict(inspection: NodeInspection) -> dict[str, Any]:
    """Serialise a :class:`NodeInspection` for ``--json`` output."""
    def _edge_row(e: NetworkEdge) -> dict[str, Any]:
        return {
            "edge_id": e.edge_id,
            "source_id": e.source_id,
            "target_id": e.target_id,
            "kind": e.kind,
            "attention_residual_weight": e.attention_residual_weight,
            "updated_at": e.updated_at.isoformat(),
        }

    n = inspection.node
    return {
        "node": {
            "id": n.id,
            "validation_score": n.validation_score,
            "signal_weight": n.signal_weight,
            "tags": list(n.tags),
        },
        "in_edges": {
            "top": [_edge_row(e) for e in inspection.in_edges_top],
            "more": inspection.in_edges_more,
        },
        "out_edges": {
            "top": [_edge_row(e) for e in inspection.out_edges_top],
            "more": inspection.out_edges_more,
        },
    }


# ---------------------------------------------------------------------------
# Terminal rendering
# ---------------------------------------------------------------------------


def _format_edge_row(e: NetworkEdge, *, direction: str) -> str:
    """One line per neighbour edge.

    ``direction`` is "in" or "out"; we always print the edge in
    canonical ``source -> target`` order, but the column padding is
    set so the focal node lines up between the two blocks.
    """
    return (
        f"    arw={e.attention_residual_weight:.4f}  {e.edge_id:<14s}  "
        f"{e.source_id} -> {e.target_id}  "
        f"({e.kind}, updated={e.updated_at.date().isoformat()})"
    )


def render_node_inspection(inspection: NodeInspection) -> str:
    """Render a :class:`NodeInspection` as plain text for printing."""
    n = inspection.node
    lines: list[str] = []

    lines.append(f"SkillNode {n.id}")
    lines.append(f"  validation_score : {n.validation_score:.3f}")
    lines.append(f"  signal_weight    : {n.signal_weight:.3f}")
    if n.tags:
        lines.append(f"  tags             : {', '.join(n.tags)}")
    else:
        lines.append("  tags             : (none)")
    lines.append("")

    lines.append(
        f"  Upstream (in-edges, top {len(inspection.in_edges_top)} "
        f"by ARW desc):"
    )
    if inspection.in_edges_top:
        for e in inspection.in_edges_top:
            lines.append(_format_edge_row(e, direction="in"))
    else:
        lines.append("    (none)")
    if inspection.in_edges_more:
        lines.append(f"    ... and {inspection.in_edges_more} more")
    lines.append("")

    lines.append(
        f"  Downstream (out-edges, top {len(inspection.out_edges_top)} "
        f"by ARW desc):"
    )
    if inspection.out_edges_top:
        for e in inspection.out_edges_top:
            lines.append(_format_edge_row(e, direction="out"))
    else:
        lines.append("    (none)")
    if inspection.out_edges_more:
        lines.append(f"    ... and {inspection.out_edges_more} more")

    return "\n".join(lines) + "\n"
