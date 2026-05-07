"""lifelong/ell_log.py — ELL controller (plan §3 + papers/ell)."""

from __future__ import annotations

from sf3.papers.ell import ELLLog
from sf3.schema import SkillNode


class ELLController:
    """Drive CAF threshold based on rolling SkillNode signal_weight stats."""

    def __init__(self, *, alpha: float = 0.2) -> None:
        self.engine = ELLLog(alpha=alpha)

    def observe(self, nodes: list[SkillNode]) -> dict:
        if not nodes:
            return {"mean_signal": 0.0, "delta": 0.0, "threshold_delta": 0.0}
        mean = sum(n.signal_weight for n in nodes) / len(nodes)
        delta = self.engine.step(mean)
        return {
            "mean_signal": mean,
            "delta": delta,
            "threshold_delta": self.engine.suggest_threshold_delta(),
        }
