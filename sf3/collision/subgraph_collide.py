"""collision/subgraph_collide.py — wrapper around papers/subgraph_collision."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sf3.papers.subgraph_collision import SubgraphCollisionDetector
from sf3.schema import CollisionRecord, SkillNode


class SubgraphCollider:
    """Decide an action for a colliding pair and emit a CollisionRecord."""

    def __init__(self, **kwargs: Any) -> None:
        self.det = SubgraphCollisionDetector(**kwargs)

    def collide(self, a: SkillNode, b: SkillNode) -> CollisionRecord:
        out = self.det.detect(
            a_candidates=a.collision_candidates,
            b_candidates=b.collision_candidates,
            a_post=a.symbolic_logic.post,
            b_post=b.symbolic_logic.post,
        )
        priority = "high" if max(a.signal_weight, b.signal_weight) > 0.8 else "medium"
        return CollisionRecord(
            collision_id=f"COL-{uuid.uuid4().hex[:8].upper()}",
            skill_a=a.id,
            skill_b=b.id,
            overlap_score=float(out["overlap"]),
            conflict_score=float(out["conflict"]),
            action=out["action"],
            priority=priority,
            audit_trail=[f"detected at {datetime.utcnow().isoformat()}"],
        )
