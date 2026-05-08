"""papers/dca.py — 动态权重筛选器 (参考 DCA 的可学习权重思路).

A learnable-weight signal filter: takes a list of raw signals,
softmax-normalises them, and zeroes out the bottom ``1 - ratio``
fraction by rank. The ``ratio`` field surfaces on
:class:`~sf3.schema.SkillNode` as ``layer_rank_ratio`` (P1).

参考思路: DeepCrossAttention (DCA), ICML 2025, arxiv:2502.06785.
We use the ranked-weight gating idea but do NOT replicate the full
cross-layer attention machinery — only the ``layer_rank_ratio``
threshold is borrowed.

Smoke test
----------
>>> r = smoke_test()
>>> "weights" in r
True
"""

from __future__ import annotations

import math

from sf3.papers._registry import PaperEntry, register_paper


class DeepCrossAttention:
    """Ranked-weight signal filter with a configurable keep-ratio."""

    def __init__(self, *, ratio: float = 0.8) -> None:
        self.ratio = ratio  # P1 on SkillNode.layer_rank_ratio (default 0.8)

    def attend(self, signals: list[float]) -> list[float]:
        if not signals:
            return []
        m = max(signals)
        # softmax + ratio mask
        exps = [math.exp(s - m) for s in signals]
        total = sum(exps) or 1.0
        weights = [e / total for e in exps]
        # rank threshold: zero-out the bottom (1 - ratio) fraction
        sorted_w = sorted(enumerate(weights), key=lambda kv: -kv[1])
        keep = max(1, int(len(weights) * self.ratio))
        keep_idx = {i for i, _ in sorted_w[:keep]}
        return [w if i in keep_idx else 0.0 for i, w in enumerate(weights)]


def smoke_test() -> dict:
    return {"weights": DeepCrossAttention(ratio=0.5).attend([1.0, 2.0, 0.5, 3.0])}


register_paper(
    PaperEntry(
        module_id="dca",
        title="动态权重筛选器 (rank-ratio gated softmax)",
        cls_name="DeepCrossAttention",
        module=__name__,
        arxiv_id="2502.06785",
        venue="ICML 2025",
        reference_note="参考 DeepCrossAttention 的可学习权重思路",
        smoke_test=smoke_test,
        tags=("caf", "attention"),
    )
)
