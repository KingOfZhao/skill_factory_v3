"""papers/sliding_attn_kg.py — Sliding-Attention Knowledge Graph (2025).

arxiv: 2510.04321
purpose: short-window attention over a metaphor knowledge-graph index for
         metaphor-RVF activation (paper: memory_self_regen complementary).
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
        arxiv_id="2510.04321",
        title="Sliding-Attention Knowledge Graph",
        venue="arxiv 2025",
        module=__name__,
        cls_name="SlidingAttnKG",
        smoke_test=smoke_test,
        tags=("rvf", "metaphor", "kg"),
    )
)
