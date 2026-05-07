"""ChainTrace — execution trace of a skill chain (DAG of SkillNodes).

Plan §7 + §3 (Sprint 8 orchestrator): once the orchestrator runs a skill chain
(harvest -> gen -> ARE -> collide -> NAS), it emits a ChainTrace describing
which SkillNodes fired, in what order, and with what intermediate signals.

Sprint 1 ships only the data-class. Real DAG runner arrives in Sprint 8.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

ChainStatus = Literal["pending", "running", "succeeded", "failed", "partial"]


class ChainStep(BaseModel):
    """A single step inside a chain execution."""

    skill_id: str = Field(..., min_length=1)
    started_at: datetime = Field(...)
    finished_at: datetime | None = None
    status: ChainStatus = Field(default="pending")
    inputs_hash: str = Field(default="", description="SHA-256 prefix of step inputs.")
    outputs_hash: str = Field(default="", description="SHA-256 prefix of step outputs.")
    error: str = Field(default="", description="Error message if status==failed.")


class ChainTrace(BaseModel):
    chain_id: str = Field(..., min_length=1)
    skill_dag: list[str] = Field(
        ...,
        description="Topologically-sorted SkillNode ids (the DAG vertices).",
    )
    steps: list[ChainStep] = Field(default_factory=list)
    status: ChainStatus = Field(default="pending")
    started_at: datetime = Field(default_factory=datetime.utcnow)
    finished_at: datetime | None = None

    model_config = {
        "extra": "forbid",
        "validate_assignment": True,
    }
