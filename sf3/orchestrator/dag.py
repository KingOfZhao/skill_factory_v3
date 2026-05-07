"""orchestrator/dag.py — minimal DAG (no networkx).

Sprint 8 ships the DAG nodes (vertices) and topological sort that the
pipeline uses to chain harvest → gen → caf → rvf → collide → metrics → NAS.
The plan suggests networkx, but pure-Python keeps the [dev] install path
small; networkx can be swapped in via the [compute] extra.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field


@dataclass
class DAGNode:
    name: str
    fn: Callable[[], Awaitable[dict]]
    depends_on: list[str] = field(default_factory=list)


def topological_sort(nodes: list[DAGNode]) -> list[DAGNode]:
    """Return ``nodes`` in dependency-respecting order (Kahn's algorithm)."""
    by_name = {n.name: n for n in nodes}
    in_deg = {n.name: len(n.depends_on) for n in nodes}
    ready = [name for name, d in in_deg.items() if d == 0]
    out: list[DAGNode] = []
    while ready:
        name = ready.pop(0)
        out.append(by_name[name])
        for n in nodes:
            if name in n.depends_on:
                in_deg[n.name] -= 1
                if in_deg[n.name] == 0:
                    ready.append(n.name)
    if len(out) != len(nodes):
        raise ValueError("cycle detected in DAG")
    return out


def build_default_dag(steps: dict[str, Callable[[], Awaitable[dict]]]) -> list[DAGNode]:
    """Plan §3 default DAG: harvest → gen → caf → rvf → collide → metrics → nas.

    ``steps`` maps each name to its async callable. Missing names are skipped.
    """
    chain = ["harvest", "gen", "caf", "rvf", "collide", "metrics", "nas"]
    nodes: list[DAGNode] = []
    prev: str | None = None
    for name in chain:
        if name not in steps:
            continue
        nodes.append(
            DAGNode(name=name, fn=steps[name], depends_on=[prev] if prev else [])
        )
        prev = name
    return nodes
