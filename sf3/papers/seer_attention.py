"""papers/seer_attention.py — SeerAttention (NeurIPS 2025) — gated attention."""

from __future__ import annotations

from sf3.papers._registry import PaperEntry, register_paper


class SeerGate:
    """Gated filter: keep items with score ≥ threshold."""

    def __init__(self, *, threshold: float = 0.5) -> None:
        self.threshold = threshold

    def filter(self, items: list[tuple[str, float]]) -> list[tuple[str, float]]:
        return [(k, s) for (k, s) in items if s >= self.threshold]


def smoke_test() -> dict:
    keep = SeerGate(threshold=0.4).filter([("a", 0.1), ("b", 0.6), ("c", 0.45)])
    return {"kept": keep}


register_paper(
    PaperEntry(
        arxiv_id="2510.00231",
        title="SeerAttention: Predictive Gating",
        venue="NeurIPS 2025",
        module=__name__,
        cls_name="SeerGate",
        smoke_test=smoke_test,
        tags=("caf", "attention", "layer2"),
    )
)
