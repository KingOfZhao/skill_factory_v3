"""papers/asg_si.py — ASG-SI verifier-auditor (2025).

arxiv: 2509.07654
purpose: produce the AuditEvidence P1 backfill (input_embedding_hash,
         feature_extraction_log, weight_computation, routing_decision).
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable
from datetime import datetime

from sf3.papers._registry import PaperEntry, register_paper
from sf3.schema import AuditEvidence


class ASGSIVerifier:
    def audit(
        self,
        *,
        input_text: str,
        feature_log: str,
        weight: float,
        decision: str,
    ) -> AuditEvidence:
        return AuditEvidence(
            timestamp=datetime.utcnow(),
            input_embedding_hash=hashlib.sha256(input_text.encode("utf-8")).hexdigest()[:16],
            feature_extraction_log=feature_log[:300],
            weight_computation=float(max(0.0, weight)),
            routing_decision=decision,
        )

    def chain(self, events: Iterable[AuditEvidence]) -> list[dict]:
        return [e.model_dump() for e in events]


def smoke_test() -> dict:
    ae = ASGSIVerifier().audit(
        input_text="x", feature_log="trace", weight=0.7, decision="merge"
    )
    return {"timestamp": ae.timestamp.isoformat(), "decision": ae.routing_decision}


register_paper(
    PaperEntry(
        arxiv_id="2509.07654",
        title="ASG-SI Verifier-Auditor",
        venue="arxiv 2025",
        module=__name__,
        cls_name="ASGSIVerifier",
        smoke_test=smoke_test,
        tags=("collision", "audit"),
    )
)
