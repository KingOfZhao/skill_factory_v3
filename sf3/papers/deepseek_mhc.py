"""papers/deepseek_mhc.py — Sinkhorn 双随机归一化器.

Iterates row + column normalisation on a 2D weight matrix until the
row sums and column sums are both close to 1.0. Used in the CAF to
keep no single attention head / skill from dominating after enough
rounds.

参考思路: DeepSeek 多头约束 — 其 multi-head constraint 的双随机
思路启发了本模块, 实现上是标准 Sinkhorn 迭代.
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
        module_id="deepseek_mhc",
        title="Sinkhorn 双随机归一化器",
        cls_name="MHCConstraint",
        module=__name__,
        reference_note="参考 DeepSeek 多头约束的双随机思路",
        smoke_test=smoke_test,
        tags=("caf", "attention", "constraint"),
    )
)
