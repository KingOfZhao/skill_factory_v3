"""AuditEvidence — verifier-auditor evidence chain.

Schema designed for the audit trail produced by
:mod:`sf3.papers.asg_si` (审计证据生成器). 参考思路: ASG-SI's
verification-audit chain — the schema below is sf3's own minimal
shape, not a 1:1 ASG-SI port.

P0 (must) field: `timestamp` only (when did the audit event happen?).
P1 (async, may be filled later) fields: 4 evidence-chain fields whose generation
    requires LLM calls; deferring them keeps real-time skill generation under
    the 500ms budget (see plan §4.2.1).
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class AuditEvidence(BaseModel):
    """A single audit evidence record.

    Plan §4.2 (v3.1 elasticity):
      - P0 (must): timestamp
      - P1 (async, default empty / 0): input_embedding_hash, feature_extraction_log,
        weight_computation, routing_decision

    Filled progressively: at SkillNode creation only `timestamp` must be set; the
    auditor (`papers/asg_si.py`, Sprint 6) backfills the remaining P1 fields
    asynchronously via `asyncio.to_thread` to avoid blocking the main flow.
    """

    # ── P0 (must) ────────────────────────────────────────────────
    timestamp: datetime = Field(
        ...,
        description="When the audited event happened (UTC).",
    )

    # ── P1 (async backfill) ─────────────────────────────────────
    input_embedding_hash: str = Field(
        default="",
        description="P1 — SHA-256 prefix of the input embedding (filled by auditor).",
    )
    feature_extraction_log: str = Field(
        default="",
        description="P1 — feature-extraction trace (filled by auditor).",
    )
    weight_computation: float = Field(
        default=0.0,
        ge=0.0,
        description="P1 — CAF weight derivation log scalar (filled by auditor).",
    )
    routing_decision: str = Field(
        default="",
        description="P1 — collision / RVF / merge routing decision (filled by auditor).",
    )

    model_config = {
        "extra": "forbid",
        "validate_assignment": True,
    }
