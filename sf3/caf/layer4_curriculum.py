"""caf/layer4_curriculum.py — Layer 4: SPCNet curriculum (serial post)."""

from __future__ import annotations

from sf3.papers.spc_net import SPCNet
from sf3.schema import SkillNode


class Layer4Curriculum:
    def __init__(self, *, recall_cycle: int = 100) -> None:
        self.net = SPCNet(recall_cycle=recall_cycle)

    def curriculum_adjust(
        self,
        layer1: list[SkillNode],
        layer2: list[SkillNode],
        layer3: dict[int, list[SkillNode]],
        t: int,
    ) -> list[SkillNode]:
        """Combine the three filtered/routed views into a final ordered list.

        The Sprint-4 deterministic strategy: keep any node that survived all
        three earlier layers, ordered by signal_weight descending.
        """
        l1_ids = {n.id for n in layer1}
        l2_ids = {n.id for n in layer2}
        l3_ids = {n.id for ch in layer3.values() for n in ch}
        keep_ids = l1_ids & l2_ids & l3_ids
        # Recover SkillNode references (any source has them)
        by_id: dict[str, SkillNode] = {}
        for n in layer1 + layer2:
            by_id[n.id] = n
        for ch_nodes in layer3.values():
            for n in ch_nodes:
                by_id.setdefault(n.id, n)
        survivors = [by_id[i] for i in keep_ids if i in by_id]
        survivors.sort(key=lambda n: -n.signal_weight)
        # Side-effect: bump SkillNode.recall_cycle to match this layer's setting.
        for n in survivors:
            n.recall_cycle = self.net.recall_cycle
        # Record curriculum metadata (returned to caller as well)
        self.net.curriculum_adjust(
            [l1.signal_weight for l1 in layer1] and [],  # placeholder
            [(n.id, n.signal_weight) for n in layer2],
            {ch: [n.id for n in lst] for ch, lst in layer3.items()},
            t,
        )
        return survivors
