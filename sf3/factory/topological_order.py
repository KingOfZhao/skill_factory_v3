"""Sprint 11.1 — DAG-aware ordering for ``sf3 skill reflect --all``.

Pure helpers that consume ``(SkillNode list, NetworkEdge list)`` and
emit a reflect-ordered list. Kept out of ``lifecycle.py`` so the
algorithm is unit-testable without spinning up the orchestrator.

Semantics
---------

The edge kind ``depends_on`` encodes ``source depends_on target``, i.e.
``target`` is the **upstream** node and ``source`` is the **downstream**
consumer. Consequently:

* ``direction="asc"`` — **upstream-first** order. ``target`` runs
  before ``source``. This is the usual choice for ``reflect --all``:
  reflecting the upstream first lets a later reflect on the
  downstream pick up the upstream's R9 / ARE deltas. (Note: inside
  a single batch the ARE corpus snapshot is frozen, so the
  propagation actually lands one batch later — but the reflect /
  optimize stages still see the upstream's updates on the
  downstream's turn.)

* ``direction="desc"`` — **downstream-first** order. ``source`` runs
  before ``target``. Less common; useful when the caller wants to
  "flush leaves first" — e.g. re-verify every concrete feature
  before touching the foundations underneath.

Determinism + fallback
----------------------

Within the same in-degree level we tie-break by ``signal_weight``
descending, then ``id`` ascending — identical to the non-topo orders
so the two codepaths behave the same on a corpus with no edges
(matching the ``FALLBACK_NO_EDGES`` resolved source).

Error shapes are returned, never raised, so ``reflect_batch`` can
always recover to a non-topo order with a clear breadcrumb:

* ``"topo_asc"`` / ``"topo_desc"``                — success
* ``"signal_desc_fallback_cycle"``                — cycle detected
* ``"signal_desc_fallback_no_edges"``             — no depends_on edges
                                                    intersected the corpus
"""

from __future__ import annotations

import heapq
from collections.abc import Iterable
from typing import Literal

from sf3.schema import SkillNode
from sf3.schema.network_edge import NetworkEdge

Direction = Literal["asc", "desc"]

ORDERING_SOURCE_FALLBACK_CYCLE = "signal_desc_fallback_cycle"
ORDERING_SOURCE_FALLBACK_NO_EDGES = "signal_desc_fallback_no_edges"


def _signal_desc_ordered(nodes: Iterable[SkillNode]) -> list[SkillNode]:
    """The same tie-break ``reflect_batch`` uses for non-topo orders.

    Centralised here so the fallback path is guaranteed byte-identical
    to what the caller would have got with ``order="signal_desc"``.
    """
    return sorted(nodes, key=lambda n: (-n.signal_weight, n.id))


def resolve_topological_order(
    nodes: Iterable[SkillNode],
    edges: Iterable[NetworkEdge],
    *,
    direction: Direction,
) -> tuple[list[SkillNode], str]:
    """Return ``(ordered_nodes, ordering_source)``.

    ``ordering_source`` is always a string matching the ``--order``
    lexicon (plus the two fallback markers above). The caller should
    persist it on ``summary["ordering_source"]`` so the summary.md
    reader can tell what actually happened.
    """
    nodes_list = list(nodes)
    node_by_id = {n.id: n for n in nodes_list}
    corpus_ids = set(node_by_id.keys())

    # Scope edges to the corpus: an edge outside the corpus can't
    # influence the order because one of its endpoints isn't being
    # reflected in this batch.
    dep_edges: list[tuple[str, str]] = [
        (e.source_id, e.target_id)
        for e in edges
        if e.kind == "depends_on"
        and e.source_id in corpus_ids
        and e.target_id in corpus_ids
    ]
    if not dep_edges:
        return _signal_desc_ordered(nodes_list), ORDERING_SOURCE_FALLBACK_NO_EDGES

    # For "asc" (upstream-first) we want `target` before `source`, i.e.
    # reverse of the depends_on direction. Kahn's gives us "u before v"
    # for every edge u → v, so we flip edges when asc is requested.
    if direction == "asc":
        kahn_edges: list[tuple[str, str]] = [(t, s) for (s, t) in dep_edges]
    else:  # "desc" — downstream-first (source before target)
        kahn_edges = list(dep_edges)

    # Adjacency + in-degree, seeded from the full corpus so isolated
    # nodes still enter the topological sort.
    in_degree: dict[str, int] = dict.fromkeys(corpus_ids, 0)
    adj: dict[str, list[str]] = {nid: [] for nid in corpus_ids}
    for u, v in kahn_edges:
        adj[u].append(v)
        in_degree[v] += 1

    # Kahn's algorithm with a priority queue: among all in-degree-0
    # candidates we pop the highest-signal one first, tie-breaking by
    # id. ``heapq`` is a min-heap so we negate signal_weight.
    heap: list[tuple[float, str]] = []
    for nid in corpus_ids:
        if in_degree[nid] == 0:
            heapq.heappush(heap, (-node_by_id[nid].signal_weight, nid))

    ordered: list[SkillNode] = []
    while heap:
        _, u = heapq.heappop(heap)
        ordered.append(node_by_id[u])
        for v in adj[u]:
            in_degree[v] -= 1
            if in_degree[v] == 0:
                heapq.heappush(heap, (-node_by_id[v].signal_weight, v))

    # If we didn't pop every node, at least one node still has incoming
    # edges — that's a cycle in the scoped subgraph. Fall back cleanly.
    if len(ordered) != len(nodes_list):
        return _signal_desc_ordered(nodes_list), ORDERING_SOURCE_FALLBACK_CYCLE

    return ordered, f"topo_{direction}"
