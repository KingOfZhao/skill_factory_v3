"""papers/mosa.py — Top-k 稀疏路由器.

Given a list of expert / skill scores, returns the indices of the
top-K. Used by :mod:`sf3.caf.weighted_filter` (the merged CAF) to gate which experts get
to vote on each SkillNode.

参考思路: MoSA (Mixture of Sparse Attention) — 混合稀疏专家的思路
启发了本模块, 实现上是一个轻量 top-K 选择器.
"""

from __future__ import annotations

from sf3.papers._registry import PaperEntry, register_paper


class MoSARouter:
    """Top-k sparse expert router."""

    def __init__(self, *, k_values: dict[str, int] | None = None) -> None:
        self.k_values = k_values or {"top_k": 8}

    def select(self, scores: list[float]) -> list[int]:
        """Return indices of the top-k scoring experts (descending)."""
        k = max(1, int(self.k_values.get("top_k", 8)))
        ranked = sorted(range(len(scores)), key=lambda i: -scores[i])
        return ranked[:k]


def smoke_test() -> dict:
    idx = MoSARouter(k_values={"top_k": 3}).select([0.1, 0.9, 0.5, 0.3, 0.7])
    return {"selected": idx}


register_paper(
    PaperEntry(
        module_id="mosa",
        title="Top-k 稀疏路由器",
        cls_name="MoSARouter",
        module=__name__,
        reference_note="参考 MoSA 的混合稀疏专家思路",
        smoke_test=smoke_test,
        tags=("caf", "sparse", "layer1"),
    )
)
