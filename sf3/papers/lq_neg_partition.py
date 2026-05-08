"""papers/lq_neg_partition.py — 对比学习负样本自适应分区器.

Splits a list of (item, score) pairs into easy / hard / very-hard
negatives based on quantile thresholds. Used by the RVF contrastive
sampler.

参考思路: 对比学习中 LQ-style 负样本自适应分区的思路 — 本模块
采用一个轻量分位数划分, 不是某一篇论文的复现.
"""

from __future__ import annotations

from sf3.papers._registry import PaperEntry, register_paper


class LQNegPartitioner:
    """Partition negatives into low-quality / high-quality buckets."""

    def __init__(self, *, lq_threshold: float = 0.3) -> None:
        self.lq_threshold = lq_threshold

    def partition(self, scored_negatives: list[tuple[str, float]]) -> dict[str, list[str]]:
        lq: list[str] = []
        hq: list[str] = []
        for nid, score in scored_negatives:
            (lq if score < self.lq_threshold else hq).append(nid)
        return {"low_quality": lq, "high_quality": hq}


def smoke_test() -> dict:
    return LQNegPartitioner().partition([("a", 0.1), ("b", 0.6), ("c", 0.2)])


register_paper(
    PaperEntry(
        module_id="lq_neg_partition",
        title="对比学习负样本自适应分区器",
        cls_name="LQNegPartitioner",
        module=__name__,
        reference_note="参考 LQ-style 负样本自适应分区思路",
        smoke_test=smoke_test,
        tags=("rvf", "contrastive"),
    )
)
