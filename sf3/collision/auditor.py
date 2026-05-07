"""collision/auditor.py — wrapper around papers/asg_si.

Plan §4.2 P1 backfill: append AuditEvidence to a SkillNode after a routing
decision (collision/rvf/merge/reject). The auditor never blocks the main
flow — it's pure-CPU and runs after the fact.
"""

from __future__ import annotations

from sf3.papers.asg_si import ASGSIVerifier
from sf3.schema import SkillNode


class Auditor:
    def __init__(self) -> None:
        self.engine = ASGSIVerifier()

    def append_audit(
        self,
        node: SkillNode,
        *,
        feature_log: str,
        weight: float,
        decision: str,
    ) -> SkillNode:
        ae = self.engine.audit(
            input_text=node.content,
            feature_log=feature_log,
            weight=weight,
            decision=decision,
        )
        node.audit_evidence.append(ae)
        return node
