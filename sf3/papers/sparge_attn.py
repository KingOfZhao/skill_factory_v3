"""papers/sparge_attn.py — 通道轮询稀疏路由器.

Distributes a list of items round-robin into N channels. Used by
:mod:`sf3.caf.weighted_filter` (the merged CAF) to fan out SkillNodes
across attention channels.

参考思路: SpargeAttn 的通道级稀疏路由思路 — 本模块采用
轮询路由这一简化变体.
"""

from __future__ import annotations

from sf3.papers._registry import PaperEntry, register_paper


class SparseRouter:
    """Round-robin sparse routing across N channels."""

    def __init__(self, *, channels: int = 4) -> None:
        self.channels = channels

    def route(self, items: list[str]) -> dict[int, list[str]]:
        out: dict[int, list[str]] = {i: [] for i in range(self.channels)}
        for i, it in enumerate(items):
            out[i % self.channels].append(it)
        return out


def smoke_test() -> dict:
    return {"routed": SparseRouter(channels=2).route(["a", "b", "c", "d"])}


register_paper(
    PaperEntry(
        module_id="sparge_attn",
        title="通道轮询稀疏路由器",
        cls_name="SparseRouter",
        module=__name__,
        reference_note="参考 SpargeAttn 的通道级稀疏路由思路",
        smoke_test=smoke_test,
        tags=("caf", "sparse", "layer3"),
    )
)
