"""factory/skill_graph_build.py — SkillGraph centrality builder (Sprint 3).

Wraps :class:`papers.skill_graph.SkillGraphBuilder` and exposes a
high-level helper that mutates a list of SkillNodes' ``domain_centrality``
field in place using PageRank.
"""

from __future__ import annotations

from sf3.papers.skill_graph import SkillGraphBuilder
from sf3.schema import SkillNode


def build_centrality(
    nodes: list[SkillNode],
    *,
    damping: float = 0.85,
    n_iter: int = 30,
) -> dict[str, float]:
    """Compute PageRank centrality and update each SkillNode in place.

    Returns the centrality dict for inspection. Edges are derived from
    ``collision_candidates``: every (node.id → cand) pair contributes one
    directed edge.
    """
    builder = SkillGraphBuilder(damping=damping, n_iter=n_iter)
    edges: list[tuple[str, str]] = []
    for n in nodes:
        for cand in n.collision_candidates:
            edges.append((n.id, cand))
    centrality = builder.page_rank(edges)
    # Normalize to [0, 1] across the population
    if centrality:
        max_pr = max(centrality.values()) or 1.0
        for n in nodes:
            score = centrality.get(n.id, 0.0)
            n.domain_centrality = float(min(1.0, score / max_pr))
    return centrality
