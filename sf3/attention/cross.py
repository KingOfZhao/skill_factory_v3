"""attention/cross.py — wrapper around papers/dca."""

from __future__ import annotations

from sf3.papers.dca import DeepCrossAttention


class CrossAttention:
    def __init__(self, *, ratio: float = 0.8) -> None:
        self.engine = DeepCrossAttention(ratio=ratio)

    def attend(self, signals: list[float]) -> list[float]:
        return self.engine.attend(signals)
