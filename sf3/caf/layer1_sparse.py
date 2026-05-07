"""caf/layer1_sparse.py — Layer 1: MoSA top-k selection."""

from __future__ import annotations

from sf3.papers.mosa import MoSARouter
from sf3.schema import SkillNode


class Layer1Sparse:
    def __init__(self, *, top_k: int = 8) -> None:
        self.router = MoSARouter(k_values={"top_k": top_k})

    def select(self, nodes: list[SkillNode]) -> list[SkillNode]:
        if not nodes:
            return []
        scores = [n.signal_weight for n in nodes]
        idx = self.router.select(scores)
        return [nodes[i] for i in idx]
