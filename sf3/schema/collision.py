"""CollisionRecord — output of the subgraph collision engine.

Plan §6.5.4 (Sprint 6): when two skills with overlap > 0.6 collide, the engine
produces a CollisionRecord describing the chosen action:
  - merge        — combine the two skills into a new one
  - split        — split one skill into two more specific ones
  - rewrite      — surgical-rewrite (paper: surgical_rewrite) keeps one and
                   patches the conflicting subtree
  - reject       — collision was spurious, no change

Sprint 1 ships only the data-class. Real engine arrives in Sprint 6.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

CollisionAction = Literal["merge", "split", "rewrite", "reject"]
CollisionPriority = Literal["high", "medium", "low"]


class CollisionRecord(BaseModel):
    collision_id: str = Field(..., min_length=1)
    skill_a: str = Field(..., description="One of the colliding SkillNode ids.")
    skill_b: str = Field(..., description="The other colliding SkillNode id.")
    overlap_score: float = Field(
        ...,
        ge=0.0,
        le=1.0,
        description="Jaccard overlap of the two skills' collision_candidates.",
    )
    conflict_score: float = Field(
        ...,
        ge=0.0,
        le=1.0,
        description="Conflict score (paper: subgraph_collision threshold 0.3).",
    )
    priority: CollisionPriority = Field(default="medium")
    action: CollisionAction = Field(..., description="Decided action.")
    new_skill_id: str | None = Field(
        default=None,
        description="When action=merge|split, the resulting SkillNode id.",
    )
    audit_trail: list[str] = Field(
        default_factory=list,
        description="Free-form audit log lines.",
    )
    created_at: datetime = Field(default_factory=datetime.utcnow)

    model_config = {
        "extra": "forbid",
        "validate_assignment": True,
    }
