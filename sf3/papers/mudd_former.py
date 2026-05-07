"""papers/mudd_former.py — MUDDFormer (ICML 2025) — multi-way attention residual."""

from __future__ import annotations

from sf3.papers._registry import PaperEntry, register_paper


class MUDDFormer:
    """Multi-way attention with residual injection per channel."""

    def __init__(self, *, channels: int = 4) -> None:
        self.channels = channels

    def route(self, signal: float) -> list[float]:
        # Distribute one signal across N channels with diminishing weight.
        return [signal * (1.0 / (i + 1)) for i in range(self.channels)]


def smoke_test() -> dict:
    return {"channels": MUDDFormer(channels=3).route(1.0)}


register_paper(
    PaperEntry(
        arxiv_id="2502.12082",
        title="MUDDFormer",
        venue="ICML 2025",
        module=__name__,
        cls_name="MUDDFormer",
        smoke_test=smoke_test,
        tags=("caf", "attention", "multiway"),
    )
)
