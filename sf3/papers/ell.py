"""papers/ell.py — ELL 2025 (Evolved Lifelong Learning).

arxiv: 2511.07700
purpose: RL-style hyper-param tuning of CAF over long horizons; this stub
         keeps a moving-average of `signal_weight` and outputs a delta to
         apply to the CAF threshold next epoch.
"""

from __future__ import annotations

from sf3.papers._registry import PaperEntry, register_paper


class ELLLog:
    def __init__(self, *, alpha: float = 0.2) -> None:
        self.alpha = alpha
        self.ema: float | None = None

    def step(self, mean_signal: float) -> float:
        if self.ema is None:
            self.ema = mean_signal
            return 0.0
        delta = self.alpha * (mean_signal - self.ema)
        self.ema += delta
        return delta

    def suggest_threshold_delta(self) -> float:
        return 0.0 if self.ema is None else (0.5 - self.ema) * 0.1


def smoke_test() -> dict:
    ell = ELLLog()
    return {"deltas": [ell.step(s) for s in (0.4, 0.55, 0.7, 0.65)]}


register_paper(
    PaperEntry(
        arxiv_id="2511.07700",
        title="Evolved Lifelong Learning (ELL)",
        venue="arxiv 2025",
        module=__name__,
        cls_name="ELLLog",
        smoke_test=smoke_test,
        tags=("lifelong", "rl"),
    )
)
