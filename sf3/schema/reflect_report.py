"""ReflectReport — Sprint 9 Step 3 outer-loop summary.

A ReflectReport captures one full ``sf3 skill reflect <id>`` round:

* ``verify`` outcome (causality_integrity, conflict_free).
* Optional ``optimize(deep, [deep_llm])`` run — patch list + Δ score.
* Optional ARE round — references the AREReport produced by
  :func:`sf3.caf.are_pipeline.run_are`. We embed only the subset of
  edge / weight deltas that touch the *target* SkillNode so the JSON
  stays bounded.

* Outer-loop rollback flag — ``rollback_triggered = True`` iff the
  final post-pipeline ``validation_score`` regressed strictly below
  the pre-pipeline baseline. The orchestrator restores the node from
  a snapshot in that case; the report records the fact so reflect-
  success-rate can be tracked over time.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from sf3.schema.are_report import AREReport


class ReflectReport(BaseModel):
    """One ``sf3 skill reflect`` round summary (immutable record)."""

    ran_at: datetime = Field(default_factory=datetime.utcnow)
    skill_id: str = Field(..., description="Target SkillNode id.")

    # Mode flags reflecting which stages actually ran.
    shallow: bool = Field(
        default=False,
        description="True when only `verify` ran (no optimize, no ARE).",
    )
    deep_llm: bool = Field(
        default=False,
        description="True when R9 LLM rewrites were enabled during optimize.",
    )
    are_ran: bool = Field(
        default=False,
        description="True when one ARE round was executed.",
    )

    # Score evolution.
    before_validation_score: float = Field(..., ge=0.0, le=1.0)
    after_validation_score: float = Field(..., ge=0.0, le=1.0)

    # Optimize stage (Sprint 9 Step 2 reuse).
    optimize_iterations: int = Field(default=0, ge=0)
    optimize_patches: list[dict[str, Any]] = Field(default_factory=list)
    optimize_improvement: float = Field(
        default=0.0,
        description="Σ delta_score across applied patches.",
    )

    # ARE stage (Sprint 9 Step 1 reuse). Embedded inline for full
    # auditability; AREReport already caps weight_deltas at top-50.
    are_report: AREReport | None = None

    # Convenience top-level summaries (denormalised from `are_report` /
    # `optimize_patches` so reflect-success-rate dashboards do not need
    # to walk the embedded objects):
    are_edges_written: int = Field(
        default=0,
        ge=0,
        description=(
            "edges_created + edges_updated from the embedded AREReport. "
            "0 when the ARE stage was skipped (shallow / --no-are)."
        ),
    )
    r9_applied: int = Field(
        default=0,
        ge=0,
        description=(
            "Number of R9 LLM-rewrite patches applied this round "
            "(rule prefix `R9_`). Caps at 2 per node thanks to the "
            "once-per-optimize gate landed in Sprint 9 Step 2."
        ),
    )

    # Outer rollback safety net.
    rollback_triggered: bool = Field(
        default=False,
        description=(
            "True when after_validation_score < before_validation_score "
            "by more than the float tolerance, in which case the orchestrator "
            "restored the SkillNode from the pre-pipeline snapshot."
        ),
    )
    rollback_reason: str = Field(default="", description="Free-form rationale.")

    # Wall-clock — useful for `--all` runs to spot slow nodes (typically R9
    # HTTP-bound when --deep-llm is set).
    reflect_duration_ms: float = Field(
        default=0.0,
        ge=0.0,
        description="Wall-clock duration of the reflect round, milliseconds.",
    )

    # Free-form notes useful for ad-hoc analysis (waste revivals attributed
    # to the target node, threshold overrides, etc.).
    notes: list[str] = Field(default_factory=list)

    @property
    def improvement(self) -> float:
        """Net score change after orchestration (always >= 0 because the
        rollback is enforced when it would otherwise be < 0)."""
        return self.after_validation_score - self.before_validation_score

    model_config = {
        "extra": "forbid",
        "validate_assignment": True,
    }
