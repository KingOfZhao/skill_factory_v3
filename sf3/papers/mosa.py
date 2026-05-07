"""papers/mosa.py — MoSA (Mixture of Sparse Attention, ICML 2025).

Top-k sparse routing across attention experts: ``k_values`` controls how
many experts get a vote for each token / SkillNode. Used by
``caf/layer1_sparse.py`` (Sprint 4).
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
        arxiv_id="2503.00078",
        title="MoSA: Mixture of Sparse Attention",
        venue="ICML 2025",
        module=__name__,
        cls_name="MoSARouter",
        smoke_test=smoke_test,
        tags=("caf", "sparse", "layer1"),
    )
)
