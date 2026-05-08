"""papers/dean.py — 节点时效评分模块.

Decides whether a node should expire based on its age and current
``signal_weight``. Surfaces ``auto_expire_at`` on
:class:`~sf3.schema.SkillNode`.

参考思路: DEAN (Dynamic Expiration of Aging Nodes) — the
"time-decay + signal-floor" rule comes from this idea, but the
implementation here is a deterministic threshold check, not a 1:1
re-implementation of any specific paper.

Plan §11 metric #8: ≥ 60% / quarter waste-expiry rate.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from sf3.papers._registry import PaperEntry, register_paper

QUARTER_DAYS = 90  # plan §11 #8 — quarter-cycle metric.


class DEANExpiry:
    """Decide whether a node should expire based on age + signal."""

    def __init__(self, *, quarter_days: int = QUARTER_DAYS) -> None:
        self.quarter_days = quarter_days

    def should_expire(
        self,
        *,
        last_signal_reinforcement: datetime | None,
        signal_weight: float,
        now: datetime | None = None,
    ) -> bool:
        now = now or datetime.utcnow()
        if signal_weight >= 0.6:
            return False
        if last_signal_reinforcement is None:
            return True  # never reinforced + low signal → expire
        return (now - last_signal_reinforcement) > timedelta(days=self.quarter_days)

    def auto_expire_at(self, last_signal: datetime | None) -> datetime | None:
        if last_signal is None:
            return datetime.utcnow()
        return last_signal + timedelta(days=self.quarter_days)


def smoke_test() -> dict:
    d = DEANExpiry()
    now = datetime.utcnow()
    return {
        "stale_should_expire": d.should_expire(
            last_signal_reinforcement=now - timedelta(days=120),
            signal_weight=0.1,
            now=now,
        ),
        "fresh_keeps": d.should_expire(
            last_signal_reinforcement=now,
            signal_weight=0.9,
            now=now,
        ),
    }


register_paper(
    PaperEntry(
        module_id="dean",
        title="节点时效评分模块",
        cls_name="DEANExpiry",
        module=__name__,
        reference_note="参考 DEAN 的时间衰减 + 信号下限思路",
        smoke_test=smoke_test,
        tags=("collision", "lifecycle", "dean"),
    )
)
