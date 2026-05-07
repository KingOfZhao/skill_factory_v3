"""collision/dean_expire.py — DEAN-driven lifecycle expiry.

Plan §11 metric #8: ≥ 60% / quarter waste-expiration rate. This module is
called by the Sprint 8 cron (`scripts/cron_metrics.sh`) once per day; it
walks every SkillNode + waste and updates `forgetting_state` / `auto_expire_at`.
"""

from __future__ import annotations

from datetime import datetime

from sf3.papers.dean import DEANExpiry
from sf3.schema import SkillNode


class DeanExpirer:
    def __init__(self, *, quarter_days: int = 90) -> None:
        self.engine = DEANExpiry(quarter_days=quarter_days)

    def expire(self, node: SkillNode, *, now: datetime | None = None) -> bool:
        """Return True if the node was just transitioned to 'expired'."""
        if node.forgetting_state == "expired":
            return False
        if self.engine.should_expire(
            last_signal_reinforcement=node.last_signal_reinforcement,
            signal_weight=node.signal_weight,
            now=now,
        ):
            node.forgetting_state = "expired"
            node.auto_expire_at = now or datetime.utcnow()
            return True
        node.auto_expire_at = self.engine.auto_expire_at(node.last_signal_reinforcement)
        return False
