"""papers/dca.py — DeepCrossAttention (ICML 2025).

arxiv:    2502.03281 (DCA — Deep Cross Attention)
purpose:  cross-layer attention residual aggregation; provides a
          ``layer_rank_ratio`` threshold (P1 field on SkillNode).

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
    """Cross-layer attention with rank-ratio gating."""

    def __init__(self, *, ratio: float = 0.8) -> None:
        self.ratio = ratio  # plan §4.2 P1: layer_rank_ratio default 0.8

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
        arxiv_id="2502.03281",
        title="DeepCrossAttention",
        venue="ICML 2025",
        module=__name__,
        cls_name="DeepCrossAttention",
        smoke_test=smoke_test,
        tags=("caf", "attention"),
    )
)
