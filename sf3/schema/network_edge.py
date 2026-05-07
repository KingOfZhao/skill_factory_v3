"""NetworkEdge — directed edge in the SkillGraph.

Plan §4: skill→skill edges form the SkillGraph used by PageRank centrality
(`SkillNode.domain_centrality`, paper: skill_graph) and the collision engine
(paper: subgraph_collision).

Sprint 1 ships only the data-class. SkillGraph construction lives in
`factory/skill_graph_build.py` (Sprint 3) and `collision/engine.py` (Sprint 6).
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, model_validator

EdgeKind = Literal[
    "depends_on",       # SkillNode A requires SkillNode B
    "extends",          # A is a refinement of B
    "conflicts_with",   # A and B's symbolic_logic.post diverge
    "collides_with",    # A and B share collision_candidates
    "rewrites",         # A surgically rewrote B (paper: surgical_rewrite)
]


class NetworkEdge(BaseModel):
    edge_id: str = Field(..., min_length=1)
    source_id: str = Field(..., description="Source SkillNode id.")
    target_id: str = Field(..., description="Target SkillNode id.")
    kind: EdgeKind = Field(..., description="Edge kind.")
    weight: float = Field(default=1.0, ge=0.0, le=1.0)
    attention_residual_weight: float = Field(
        default=0.0,
        ge=0.0,
        le=1.0,
        description=(
            "ARE-injected weight from the CAF 4-layer pipeline "
            "(MoSA × SeerAttention × SpargeAttn × SPCNet). Updated each "
            "ARE round; 0.0 means edge has not yet been visited."
        ),
    )
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(
        default_factory=datetime.utcnow,
        description=(
            "Last time the edge's attention_residual_weight was mutated by "
            "ARE. On creation equals created_at; thereafter bumped on each "
            "non-no-op _upsert_edge call (Sprint 10.2)."
        ),
    )

    @model_validator(mode="after")
    def _default_updated_at_to_created_at(self) -> NetworkEdge:
        # If a caller passed created_at explicitly but left updated_at to
        # the factory default (which fires later than created_at's), we
        # mirror created_at so a freshly-built edge has updated_at ==
        # created_at to the microsecond. Idempotent on subsequent saves.
        if self.updated_at < self.created_at:
            object.__setattr__(self, "updated_at", self.created_at)
        return self

    model_config = {
        "extra": "forbid",
        "validate_assignment": True,
    }
