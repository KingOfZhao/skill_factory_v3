"""papers/dean.py — DEAN 2026 (Dynamic Expiration of Aging Nodes).

arxiv: 2602.09988
purpose: time-decay + auto-expire for stale skills / wastes.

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
        arxiv_id="2602.09988",
        title="DEAN — Dynamic Expiration of Aging Nodes",
        venue="arxiv 2026",
        module=__name__,
        cls_name="DEANExpiry",
        smoke_test=smoke_test,
        tags=("collision", "lifecycle", "dean"),
    )
)
