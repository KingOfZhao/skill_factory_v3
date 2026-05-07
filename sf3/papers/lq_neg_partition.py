"""papers/lq_neg_partition.py — Adaptive LQ Negative Partition (2026)."""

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
        arxiv_id="2602.00012",
        title="Adaptive LQ Negative Partition",
        venue="arxiv 2026",
        module=__name__,
        cls_name="LQNegPartitioner",
        smoke_test=smoke_test,
        tags=("rvf", "contrastive"),
    )
)
