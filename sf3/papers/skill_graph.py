"""papers/skill_graph.py — SkillGraph Construction (ICML 2025 candidate).

arxiv:    2511.02468  (plan §7.4 fixture)
fallback: NetworkX standard PageRank (no paper needed; used when the candidate
          arxiv_id can't be verified by ``scripts/verify_paper.py``).
purpose:  build a directed graph of SkillNode → SkillNode edges and compute
          PageRank centrality (`SkillNode.domain_centrality`).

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
        arxiv_id="2511.02468",
        title="SkillGraph Construction from Procedural Text",
        venue="ICML 2025",
        module=__name__,
        cls_name="SkillGraphBuilder",
        smoke_test=smoke_test,
        tags=("phase-0", "graph", "centrality"),
    )
)
