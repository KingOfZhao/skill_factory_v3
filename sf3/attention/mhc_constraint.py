"""attention/mhc_constraint.py — wrapper around papers/deepseek_mhc."""

from __future__ import annotations

from sf3.papers.deepseek_mhc import MHCConstraint


class MHCConstrainer:
    def __init__(self, *, n_iter: int = 8) -> None:
        self.engine = MHCConstraint(n_iter=n_iter)

    def constrain(self, matrix: list[list[float]]) -> list[list[float]]:
        return self.engine.normalize(matrix)
