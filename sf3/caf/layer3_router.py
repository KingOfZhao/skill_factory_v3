"""caf/layer3_router.py — Layer 3: SpargeAttn channel routing."""

from __future__ import annotations

from sf3.papers.sparge_attn import SparseRouter
from sf3.schema import SkillNode


class Layer3Router:
    def __init__(self, *, channels: int = 4) -> None:
        self.router = SparseRouter(channels=channels)

    def route(self, nodes: list[SkillNode]) -> dict[int, list[SkillNode]]:
        if not nodes:
            return {}
        ids = [n.id for n in nodes]
        routed = self.router.route(ids)
        by_id = {n.id: n for n in nodes}
        return {ch: [by_id[i] for i in lst] for ch, lst in routed.items()}
