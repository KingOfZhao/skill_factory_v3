"""PaperEntry — record of an arxiv paper ingested by the harvester.

Plan §7 (Sprint 2): the weekly harvester pulls top-50 candidate papers from
arxiv (cs.AI / cs.LG / cs.CL) and lets DeepSeek score each one. Papers with a
score >= 7 enter the database as PaperEntry records and feed
`harvester/paper_to_skill.py` which produces SkillNodes.

Sprint 1 ships only the data-class. Real harvester arrives in Sprint 2.
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

PaperVenue = Literal["arxiv", "ICML", "NeurIPS", "ICLR", "AAAI", "OpenReview", "other"]
PaperStatus = Literal["pending", "scored", "ingested", "rejected", "phase0_verified"]


class PaperEntry(BaseModel):
    arxiv_id: str = Field(..., min_length=1, description="arxiv id, e.g. 2509.12345.")
    title: str = Field(..., min_length=1)
    abstract: str = Field(..., min_length=1)
    venue: PaperVenue = Field(default="arxiv")
    authors: list[str] = Field(default_factory=list)
    published_at: datetime = Field(..., description="arxiv publication timestamp (UTC).")

    deepseek_score: float = Field(
        default=0.0,
        ge=0.0,
        le=10.0,
        description="LLM relevance score; >=7 means we ingest.",
    )
    content_hash: str = Field(
        default="",
        description="SHA-256 prefix (16 chars) of the abstract — used for de-dup.",
    )
    status: PaperStatus = Field(default="pending")

    # Set after `paper_to_skill.py` produces a SkillNode
    derived_skill_ids: list[str] = Field(default_factory=list)

    # Phase-0 verification (plan §7.4, Sprint 2 day-1)
    phase0_verification_path: str | None = Field(
        default=None,
        description="Path to verification_<name>.md when the paper is phase-0.",
    )

    created_at: datetime = Field(default_factory=datetime.utcnow)

    model_config = {
        "extra": "forbid",
        "validate_assignment": True,
    }
