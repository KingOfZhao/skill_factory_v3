"""attention/multiway.py — wrapper around papers/mudd_former."""

from __future__ import annotations

from sf3.papers.mudd_former import MUDDFormer


class MultiwayAttention:
    def __init__(self, *, channels: int = 4) -> None:
        self.engine = MUDDFormer(channels=channels)

    def distribute(self, signal: float) -> list[float]:
        return self.engine.route(signal)
