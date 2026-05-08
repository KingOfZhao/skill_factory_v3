"""papers/condns.py — 难度感知对比课程分层器.

Stratifies a stream of difficulty scores into N bands using a
logarithmic schedule, so the trainer can graduate through easy→hard
negatives.

参考思路: ConDNS 的难度感知负采样思路 — 本模块采用一个简化
的对数分层公式, 不是论文复现.
"""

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
        module_id="condns",
        title="难度感知对比课程分层器",
        cls_name="ConDNSDifficulty",
        module=__name__,
        reference_note="参考 ConDNS 的难度感知负采样思路",
        smoke_test=smoke_test,
        tags=("rvf", "contrastive", "curriculum"),
    )
)
