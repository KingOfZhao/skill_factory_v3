"""papers/ell.py — 终身学习 CAF 阈值调节器 (信号 EMA).

Keeps a moving-average of ``signal_weight`` and outputs a delta to
apply to the CAF threshold next epoch. Used as a long-horizon
hyper-parameter tuning signal.

参考思路: ELL (Evolved Lifelong Learning) 的 RL-style 长程超参调
优思路 — 本模块采用一个轻量 EMA 调节器, 不是论文复现.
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
        module_id="ell",
        title="终身学习 CAF 阈值调节器 (信号 EMA)",
        cls_name="ELLLog",
        module=__name__,
        reference_note="参考 ELL 的 RL-style 长程超参调优思路",
        smoke_test=smoke_test,
        tags=("lifelong", "rl"),
    )
)
