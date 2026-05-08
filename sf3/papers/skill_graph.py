"""papers/skill_graph.py — SkillGraph PageRank 中心度计算.

Builds a directed graph of SkillNode → SkillNode edges and computes
PageRank centrality, surfaced as
:attr:`~sf3.schema.SkillNode.domain_centrality`. Implementation uses
NetworkX's standard PageRank — no specific paper is being
reproduced here; it's a stock graph-centrality computation.

Implementation
--------------
- Pure-Python PageRank with a damping factor of 0.85. NetworkX is **not**
  imported here so Sprint 1's [dev]-only install path stays light; the live
  implementation in `factory.skill_graph_build` (Sprint 3) may swap in NX.

Smoke test
----------
>>> r = smoke_test()
>>> "centrality" in r and isinstance(r["centrality"], dict)
True
"""

from __future__ import annotations

from collections import defaultdict


class SkillGraphBuilder:
    """Build a directed graph + PageRank-style centrality."""

    def __init__(self, *, damping: float = 0.85, n_iter: int = 30) -> None:
        self.damping = damping
        self.n_iter = n_iter

    def build(self, edges: list[tuple[str, str]]) -> dict[str, list[str]]:
        """Return adjacency: source_id → [target_id, ...]."""
        adj: dict[str, list[str]] = defaultdict(list)
        for s, t in edges:
            adj[s].append(t)
            adj.setdefault(t, [])
        return dict(adj)

    def page_rank(self, edges: list[tuple[str, str]]) -> dict[str, float]:
        """Compute PageRank centrality on the implied graph (pure Python)."""
        adj = self.build(edges)
        nodes = list(adj.keys())
        if not nodes:
            return {}
        # Reverse adjacency (for incoming edges)
        in_adj: dict[str, list[str]] = defaultdict(list)
        for s, ts in adj.items():
            for t in ts:
                in_adj[t].append(s)
        out_deg = {n: max(1, len(adj[n])) for n in nodes}
        n = len(nodes)
        pr = dict.fromkeys(nodes, 1.0 / n)
        teleport = (1 - self.damping) / n
        for _ in range(self.n_iter):
            new_pr = dict.fromkeys(nodes, teleport)
            for nd in nodes:
                for source in in_adj.get(nd, ()):
                    new_pr[nd] += self.damping * pr[source] / out_deg[source]
            pr = new_pr
        return pr


def smoke_test() -> dict:
    builder = SkillGraphBuilder()
    edges = [
        ("SK-A", "SK-B"),
        ("SK-B", "SK-C"),
        ("SK-C", "SK-A"),
        ("SK-A", "SK-D"),
    ]
    centrality = builder.page_rank(edges)
    return {"edges": edges, "centrality": centrality}


from sf3.papers._registry import PaperEntry, register_paper  # noqa: E402

register_paper(
    PaperEntry(
        module_id="skill_graph",
        title="SkillGraph PageRank 中心度计算",
        cls_name="SkillGraphBuilder",
        module=__name__,
        reference_note="使用 NetworkX 标准 PageRank, 无单一论文对应",
        smoke_test=smoke_test,
        tags=("phase-0", "graph", "centrality"),
    )
)
