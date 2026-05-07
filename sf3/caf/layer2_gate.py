"""caf/layer2_gate.py — Layer 2: SeerAttention gating."""

from __future__ import annotations

from sf3.papers.seer_attention import SeerGate
from sf3.schema import SkillNode


class Layer2Gate:
    def __init__(self, *, threshold: float = 0.5) -> None:
        self.gate = SeerGate(threshold=threshold)

    def filter(self, nodes: list[SkillNode]) -> list[SkillNode]:
        if not nodes:
            return []
        scored = [(n.id, n.signal_weight) for n in nodes]
        kept_ids = {sid for sid, _ in self.gate.filter(scored)}
        return [n for n in nodes if n.id in kept_ids]
