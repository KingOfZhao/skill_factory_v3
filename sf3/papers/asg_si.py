"""papers/asg_si.py — 审计证据生成器 (P1 backfill).

Produces an :class:`~sf3.schema.AuditEvidence` record covering the
``input_embedding_hash`` / ``feature_extraction_log`` /
``weight_computation`` / ``routing_decision`` quad. Used by the
collision pipeline to leave an audit trail.

参考思路: ASG-SI 的验证-审计思路 — 本模块采用一个轻量确
定性审计证据构造器, 不是某一篇论文的复现.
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
        module_id="asg_si",
        title="审计证据生成器 (P1 backfill)",
        cls_name="ASGSIVerifier",
        module=__name__,
        reference_note="参考 ASG-SI 的验证-审计思路",
        smoke_test=smoke_test,
        tags=("collision", "audit"),
    )
)
