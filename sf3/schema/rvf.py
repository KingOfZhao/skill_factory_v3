"""RVFFragment — Residual Valid Fragment (three subtypes).

Source papers (Sprint 5):
  - structural   -> papers/memory_self_regen.py + papers/mesu_replay.py
  - contrastive  -> papers/lq_neg_partition.py + papers/condns.py
  - metaphor     -> papers/sliding_attn_kg.py + papers/memory_self_regen.py

A waste node (failed SkillNode) is decomposed into one or more RVFFragments by
`rvf.extractor.extract_rvf` (Sprint 5, see plan §6.5.3). Each fragment carries a
type tag and type-specific optional fields; type-irrelevant fields stay None.

In Sprint 1 this module only ships the data-class. The actual extractor and the
three type-specific scanners arrive in Sprint 5.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

RVFType = Literal["structural", "contrastive", "metaphor"]
RVFMemoryType = Literal["short_term", "long_term"]
RVFInjectTarget = Literal["collision", "test_pool", "metaphor_index"]


class RVFFragment(BaseModel):
    """A valid sub-fragment recovered from a failed SkillNode (waste).

    Plan §4.2 v3.1: every fragment must declare `type` + `valid_confidence` +
    `difficulty_param`. Type-specific fields below are optional (None when not
    applicable to the chosen type).
    """

    # ── Common (all three types) ─────────────────────────────────
    rvf_id: str = Field(..., description="Unique fragment id, e.g. RVF-XXXXXX.")
    type: RVFType = Field(..., description="One of: structural | contrastive | metaphor.")
    valid_confidence: float = Field(
        ...,
        ge=0.0,
        le=1.0,
        description="Confidence that this fragment is salvageable (0=trash, 1=fully valid).",
    )
    difficulty_param: float = Field(
        ...,
        ge=0.1,
        le=0.9,
        description="ConDNS difficulty curriculum parameter (paper: condns).",
    )

    # ── structural-only ──────────────────────────────────────────
    subtree_path: str | None = Field(
        default=None,
        description="JSON-pointer path of the salvaged subtree (structural only).",
    )

    # ── contrastive-only ─────────────────────────────────────────
    counter_example: dict | None = Field(
        default=None,
        description="A counter-example payload used as a hard-negative (contrastive only).",
    )

    # ── metaphor-only ────────────────────────────────────────────
    semantic_embedding: list[float] | None = Field(
        default=None,
        description="Sentence-transformer embedding for FAISS index (metaphor only).",
    )
    memory_type: RVFMemoryType | None = Field(
        default=None,
        description="short_term (FAISS) vs long_term (skill graph). Paper: memory_self_regen.",
    )
    faiss_index_id: int | None = Field(
        default=None,
        description="Row id inside the FAISS metaphor index.",
    )

    # ── replay / injection control (paper: mesu_replay) ─────────
    replay_buffer_slot: int | None = Field(
        default=None,
        description="Slot id in the MESU replay buffer.",
    )
    inject_weight: float | None = Field(
        default=None,
        description="Weight used when injecting back into the main graph.",
    )
    injected_to: RVFInjectTarget | None = Field(
        default=None,
        description="Target receiving this fragment after replay.",
    )

    model_config = {
        "extra": "forbid",
        "validate_assignment": True,
    }
