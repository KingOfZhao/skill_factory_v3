"""papers/deepseek_mhc.py — DeepSeek mHC (Multi-Head Constrained 2025).

Doubly-stochastic constraint on attention heads — keeps both row and column
sums close to 1.0 so no head/skill dominates after enough iterations.
"""

from __future__ import annotations

from sf3.papers._registry import PaperEntry, register_paper


class MHCConstraint:
    """Iterative Sinkhorn-style normalization."""

    def __init__(self, *, n_iter: int = 8) -> None:
        self.n_iter = n_iter

    def normalize(self, matrix: list[list[float]]) -> list[list[float]]:
        m = [row[:] for row in matrix]
        n_rows = len(m)
        if n_rows == 0:
            return m
        n_cols = len(m[0])
        for _ in range(self.n_iter):
            # Row normalize
            for i in range(n_rows):
                s = sum(m[i]) or 1.0
                m[i] = [v / s for v in m[i]]
            # Col normalize
            for j in range(n_cols):
                s = sum(m[i][j] for i in range(n_rows)) or 1.0
                for i in range(n_rows):
                    m[i][j] = m[i][j] / s
        return m


def smoke_test() -> dict:
    out = MHCConstraint().normalize([[1.0, 2.0], [3.0, 4.0]])
    return {"normalized": out}


register_paper(
    PaperEntry(
        arxiv_id="2509.04321",
        title="DeepSeek mHC: Multi-Head Constraint",
        venue="arxiv 2025",
        module=__name__,
        cls_name="MHCConstraint",
        smoke_test=smoke_test,
        tags=("caf", "attention", "constraint"),
    )
)
