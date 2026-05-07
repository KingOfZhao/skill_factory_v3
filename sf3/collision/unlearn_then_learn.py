"""collision/unlearn_then_learn.py — surgical-rewrite-driven unlearn-then-learn."""

from __future__ import annotations

from datetime import datetime

from sf3.papers.surgical_rewrite import SurgicalRewriter
from sf3.schema import SkillNode, SymbolicLogic


class UnlearnThenLearn:
    """Surgical unlearn (drop conflict) then re-learn (write new post)."""

    def __init__(self) -> None:
        self.rw = SurgicalRewriter()

    def apply(self, target: SkillNode, donor: SkillNode) -> SkillNode:
        new_post = self.rw.rewrite(
            original_post=target.symbolic_logic.post,
            target_post=donor.symbolic_logic.post,
        )
        target.symbolic_logic = SymbolicLogic(
            pre=target.symbolic_logic.pre,
            post=new_post,
            causality_integrity=target.symbolic_logic.causality_integrity,
            conflict_free=True,  # post-rewrite invariant
            verification_log=(
                f"surgical_rewrite from {donor.id} at {datetime.utcnow().isoformat()}"
            )[:200],
        )
        target.updated_at = datetime.utcnow()
        return target
