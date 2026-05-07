"""WasteCorpusEntry — failed SkillNodes that survive for RVF mining.

Plan §4.3: when a SkillNode fails P0 validation it is **not** discarded; it is
demoted to a `WasteCorpusEntry` so the RVF extractor (Sprint 5, plan §6.5.3)
can salvage `structural`/`contrastive`/`metaphor` fragments from it.

DEAN (paper: dean, Sprint 6) eventually expires un-salvageable wastes after a
quarter (plan §11 metric #8: ≥ 60% per quarter).
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

WasteStatus = Literal[
    "pending_rvf",          # newly demoted, waiting for the RVF extractor
    "rvf_extracted",        # at least one RVFFragment recovered
    "rvf_extract_failed",   # 3 retries exhausted (plan §6.5.3)
    "expired",              # DEAN has aged it out
]


class WasteCorpusEntry(BaseModel):
    """A demoted-but-not-discarded SkillNode, waiting for RVF mining."""

    waste_id: str = Field(
        ...,
        min_length=1,
        description="Unique waste id, e.g. WASTE-XXXXXX.",
    )
    origin_skill_id: str = Field(
        ...,
        description="Id of the SkillNode that failed validation (or 'anonymous').",
    )
    failure_reason: str = Field(
        default="",
        description="Stringified ValidationError or other failure context.",
    )
    raw_payload: dict = Field(
        default_factory=dict,
        description="The original raw dict, kept verbatim so RVF can scan subtrees.",
    )
    staleness_score: float = Field(
        default=0.0,
        ge=0.0,
        le=1.0,
        description="0=fresh, 1=fully stale; DEAN expires when score≥0.9 for a full cycle.",
    )
    status: WasteStatus = Field(
        default="pending_rvf",
        description="Lifecycle state of this waste entry.",
    )
    created_at: datetime = Field(
        default_factory=lambda: datetime.utcnow(),
        description="UTC timestamp at which the entry was demoted.",
    )

    model_config = {
        "extra": "forbid",
        "validate_assignment": True,
    }
