"""papers/seer_attention.py — 阈值过滤门控.

A simple score-threshold filter that drops items whose score is below
the gate. Used by :mod:`sf3.caf.weighted_filter` (the merged CAF).

参考思路: SeerAttention 的预测式门控思路 — 本模块只取其“阈值
以下丟弃”的一个简化干骨.
"""

from __future__ import annotations

from sf3.papers._registry import PaperEntry, register_paper


class SeerGate:
    """Gated filter: keep items with score ≥ threshold."""

    def __init__(self, *, threshold: float = 0.5) -> None:
        self.threshold = threshold

    def filter(self, items: list[tuple[str, float]]) -> list[tuple[str, float]]:
        return [(k, s) for (k, s) in items if s >= self.threshold]


def smoke_test() -> dict:
    keep = SeerGate(threshold=0.4).filter([("a", 0.1), ("b", 0.6), ("c", 0.45)])
    return {"kept": keep}


register_paper(
    PaperEntry(
        module_id="seer_attention",
        title="阈值过滤门控",
        cls_name="SeerGate",
        module=__name__,
        reference_note="参考 SeerAttention 的预测式门控思路",
        smoke_test=smoke_test,
        tags=("caf", "attention", "layer2"),
    )
)
