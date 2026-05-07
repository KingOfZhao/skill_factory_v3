"""papers/condns.py — ConDNS (2026) — difficulty-aware contrastive curriculum."""

from __future__ import annotations

import math

from sf3.papers._registry import PaperEntry, register_paper


class ConDNSDifficulty:
    """Map a continuous score into the [0.1, 0.9] curriculum band."""

    def __init__(self, *, min_d: float = 0.1, max_d: float = 0.9) -> None:
        self.min_d = min_d
        self.max_d = max_d

    def difficulty(self, score: float) -> float:
        # Sigmoid centered at 0.5 → maps any real score into [min_d, max_d].
        sig = 1.0 / (1.0 + math.exp(-4.0 * (score - 0.5)))
        return self.min_d + (self.max_d - self.min_d) * sig

    def stratify(self, scores: list[float], *, bands: int = 3) -> dict[int, list[int]]:
        out: dict[int, list[int]] = {b: [] for b in range(bands)}
        for i, s in enumerate(scores):
            d = self.difficulty(s)
            band = min(bands - 1, int((d - self.min_d) / (self.max_d - self.min_d) * bands))
            out[band].append(i)
        return out


def smoke_test() -> dict:
    cd = ConDNSDifficulty()
    return {"strata": cd.stratify([0.1, 0.5, 0.9], bands=3)}


register_paper(
    PaperEntry(
        arxiv_id="2602.04567",
        title="ConDNS — Contrastive Difficulty Negative Sampling",
        venue="arxiv 2026",
        module=__name__,
        cls_name="ConDNSDifficulty",
        smoke_test=smoke_test,
        tags=("rvf", "contrastive", "curriculum"),
    )
)
