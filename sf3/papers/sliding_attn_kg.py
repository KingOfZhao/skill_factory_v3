"""papers/sliding_attn_kg.py — 短窗口注意力知识图索引.

A sliding-window attention scorer over a metaphor knowledge-graph
index. Used by the metaphor-RVF activation step (complements
:mod:`sf3.papers.memory_self_regen`).

参考思路: 短窗口注意力在 KG 上的常见应用 — 本模块采用
一个轻量实现, 无单一论文对应.
"""

from __future__ import annotations

from collections import deque

from sf3.papers._registry import PaperEntry, register_paper


class SlidingAttnKG:
    def __init__(self, *, window: int = 16) -> None:
        self.window = window
        self._buf: deque = deque(maxlen=window)

    def add(self, embedding: list[float]) -> None:
        self._buf.append(embedding)

    def attend(self, query: list[float]) -> list[float] | None:
        """Return the dot-most-similar embedding in the sliding window."""
        if not self._buf:
            return None
        best = max(self._buf, key=lambda e: sum(a * b for a, b in zip(e, query, strict=False)))
        return list(best)


def smoke_test() -> dict:
    skg = SlidingAttnKG(window=4)
    for v in ([1, 0, 0], [0, 1, 0], [0, 0, 1]):
        skg.add(list(v))
    return {"top": skg.attend([1, 0, 0])}


register_paper(
    PaperEntry(
        module_id="sliding_attn_kg",
        title="短窗口注意力知识图索引",
        cls_name="SlidingAttnKG",
        module=__name__,
        reference_note="参考短窗口注意力在 KG 上的应用",
        smoke_test=smoke_test,
        tags=("rvf", "metaphor", "kg"),
    )
)
