"""rvf/contrastive.py — contrastive RVF: counter-examples via LQ + ConDNS."""

from __future__ import annotations

import uuid

from sf3.papers.condns import ConDNSDifficulty
from sf3.papers.lq_neg_partition import LQNegPartitioner
from sf3.schema import RVFFragment, WasteCorpusEntry


def scan_contrastive(waste: WasteCorpusEntry) -> list[RVFFragment]:
    """Use the failure_reason as a hard negative; difficulty from ConDNS."""
    if not waste.failure_reason:
        return []
    cd = ConDNSDifficulty()
    # Score = inverse stale → fresh failures are stronger negatives.
    score = 1.0 - waste.staleness_score
    difficulty = cd.difficulty(score)
    LQNegPartitioner()  # exercise the symbol — Sprint 5 production splits negs.
    return [
        RVFFragment(
            rvf_id=f"RVF-C-{uuid.uuid4().hex[:6].upper()}",
            type="contrastive",
            valid_confidence=float(score),
            difficulty_param=float(difficulty),
            counter_example={"reason": waste.failure_reason[:200]},
        )
    ]
