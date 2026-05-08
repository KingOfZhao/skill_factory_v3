"""papers/spc_net.py — 间隔课程回忆调度器.

Returns a curriculum-progress scalar in [0, 1] given a recall cycle
count + observation history. Used by :mod:`sf3.caf.weighted_filter`
(the merged CAF) to schedule which SkillNodes get re-attended
next round.

参考思路: SPCNet 的间隔重复课程思路 — 本模块采用一个简化的
与回忆周期成比例的调度公式.
"""

from __future__ import annotations

from sf3.papers._registry import PaperEntry, register_paper


class SPCNet:
    """Curriculum-aware recall cycle adjuster."""

    def __init__(self, *, recall_cycle: int = 100) -> None:
        self.recall_cycle = recall_cycle

    def curriculum_adjust(
        self,
        layer1_idx: list[int],
        layer2_kept: list[tuple[str, float]],
        layer3_routed: dict[int, list[str]],
        t: int,
    ) -> dict:
        """Combine the outputs of layers 1-3 into one curriculum record."""
        progress = (t % self.recall_cycle) / max(1, self.recall_cycle)
        return {
            "layer1_idx": layer1_idx,
            "layer2_kept": layer2_kept,
            "layer3_routed": layer3_routed,
            "step": t,
            "curriculum_progress": progress,
        }


def smoke_test() -> dict:
    return {"out": SPCNet().curriculum_adjust([0, 1], [("x", 0.7)], {0: ["a"]}, t=42)}


register_paper(
    PaperEntry(
        module_id="spc_net",
        title="间隔课程回忆调度器",
        cls_name="SPCNet",
        module=__name__,
        reference_note="参考 SPCNet 的间隔重复课程思路",
        smoke_test=smoke_test,
        tags=("caf", "curriculum", "layer4"),
    )
)
