"""SkillNode — single source of truth for the entire system.

Plan §4 (v3.2): the SkillNode is the *only* schema. L1 (storage) through L5
(presentation) all depend on it; nothing flows the other way. Any field change
must bump `SCHEMA_VERSION` and ship a migration script
(`scripts/migrate_legacy_nodes.py`).

Field tiers (plan §4.1):
  - **P0 (must)**     : 11 fields. Missing P0 -> validation fails -> the node
                        is downgraded to a `WasteCorpusEntry` and routed to
                        the RVF extractor.
  - **P1 (ARE-async)**: ~10 fields. Filled by CAF / RVF / collision engine.
                        Default-valid so they never block construction.
  - **P2 (metadata)** : ~10 fields. Soft-validated, used for lint & display.

v3.1 elasticity (plan §4.2.1):
  - `neural_repr` accepts 384..768 dims (sentence-transformers / OpenAI ada /
    DeepSeek embed all fit).
  - `SymbolicLogic.pre/post` are P0; `causality_integrity`, `conflict_free`,
    `verification_log` become P1 (async backfill).
  - `AuditEvidence.timestamp` is P0; the other 4 fields are P1 (async backfill).

The combined effect drops real-time strict-validate latency from ~1.2s to ~0.4s
(plan §4.2.1).
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from sf3.schema.audit import AuditEvidence
from sf3.schema.rvf import RVFFragment

# ---------------------------------------------------------------------------
# Module constants
# ---------------------------------------------------------------------------

SCHEMA_VERSION = "3.2.0"
"""Bump on any breaking field change; pair with a migration script."""

NEURAL_REPR_MIN_DIM = 384
NEURAL_REPR_MAX_DIM = 768

# Lifecycle / synthesis enumerations (kept here to avoid extra files)
ForgettingState = Literal["active", "short_term", "long_term", "expired"]
SkillStatus = Literal["active", "draft", "quarantined"]
"""Step 12.2 — node lifecycle position, ORTHOGONAL to ``forgetting_state``.

* ``active`` — passed validation, in the main network
* ``draft`` — generation in progress, validation not yet complete
* ``quarantined`` — failed validation, isolated awaiting human review

``forgetting_state`` answers "how fresh is this node's last
reinforcement?", whereas ``status`` answers "is this node a citizen
of the main network at all?". They are independent: an ``active``
node can be in any forgetting state; a ``quarantined`` node is
intentionally excluded from CAF reinforcement so its
``forgetting_state`` will drift toward ``expired``.
"""

SynthesisMethod = Literal[
    "program_synthesis",
    "knowledge_extraction",
    "paper_harvest",
    "manual",
    "collision",
]
SourceDataType = Literal[
    "user_instruction",
    "log_stream",
    "collision_result",
    "paper_harvest",
]


# ---------------------------------------------------------------------------
# Nested schemas tightly coupled to SkillNode
# ---------------------------------------------------------------------------


class SymbolicLogic(BaseModel):
    """Formal-logic constraints attached to a SkillNode (paper: neuro_symbolic).

    v3.1 elasticity (plan §4.2.1): `pre` and `post` are P0 (must, non-empty).
    The remaining fields are P1 — they are produced by an LLM-driven causality
    check that costs ~700ms per call, so we let them be backfilled
    asynchronously (`factory.neuro_symbolic_gen.generate`, plan §6.5.1).
    """

    # ── P0 (must) ────────────────────────────────────────────────
    pre: dict = Field(
        ...,
        min_length=1,
        description="P0 — pre-conditions (non-empty dict).",
    )
    post: dict = Field(
        ...,
        min_length=1,
        description="P0 — post-conditions / expected outputs (non-empty dict).",
    )

    # ── P1 (async backfill) ─────────────────────────────────────
    causality_integrity: float = Field(
        default=0.0,
        ge=0.0,
        le=1.0,
        description="P1 — causal-integrity score from neuro-symbolic verifier (async).",
    )
    conflict_free: bool = Field(
        default=False,
        description="P1 — true once the causality checker confirms no conflict (async).",
    )
    verification_log: str = Field(
        default="",
        description="P1 — verifier log lines (async).",
    )

    model_config = {
        "extra": "forbid",
        "validate_assignment": True,
    }


class FailureSignature(BaseModel):
    """Diagnostic record attached when a SkillNode partially fails.

    Used by the surgical-rewrite engine (paper: surgical_rewrite, Sprint 6) to
    decide which subtrees / circuits to rewrite vs. preserve.
    """

    failed_tests: list[str] = Field(default_factory=list)
    failure_reason: str = ""
    partial_pass_subtrees: list[str] = Field(default_factory=list)
    conflict_circuits: list[str] = Field(default_factory=list)

    model_config = {
        "extra": "forbid",
        "validate_assignment": True,
    }


# ---------------------------------------------------------------------------
# Main schema
# ---------------------------------------------------------------------------


class SkillNode(BaseModel):
    """The AGI cognitive self-consistency unit.

    A SkillNode unifies two paths (plan §0.1):
      - **top-down**  (human / AI imagination): `content` + `symbolic_logic`
      - **bottom-up** (paper -> ARE -> emergence): `neural_repr` +
        `validation_score` + `signal_weight` + `collision_candidates`

    Both paths must coexist on every node (`neural_repr` AND `symbolic_logic`
    AND `validation_score` are all P0 mandatory).
    """

    # ════════════════════════════════════════════════════════════════════
    # P0 — AGI cognitive self-consistency, 11 fields (must)
    # Missing any of these → ValidationError → downgrade to WasteCorpusEntry.
    # ════════════════════════════════════════════════════════════════════

    id: str = Field(
        ...,
        min_length=1,
        description="P0 — unique skill id, e.g. SK-XXXXXX.",
    )
    content: str = Field(
        ...,
        min_length=1,
        description="P0 — human-readable description / instruction.",
    )
    neural_repr: list[float] = Field(
        ...,
        min_length=NEURAL_REPR_MIN_DIM,
        max_length=NEURAL_REPR_MAX_DIM,
        description=(
            "P0 — semantic embedding (384..768 dims, v3.1 elasticity). "
            "Compatible with sentence-transformers, OpenAI ada-002, DeepSeek embed."
        ),
    )
    symbolic_logic: SymbolicLogic = Field(
        ...,
        description="P0 — formal-logic constraints (paper: neuro_symbolic).",
    )
    validation_score: float = Field(
        ...,
        ge=0.0,
        le=1.0,
        description="P0 — neuro-symbolic verifier pass rate (0..1).",
    )
    status: SkillStatus = Field(
        default="active",
        description=(
            "Step 12.2 — node lifecycle position (active / draft / "
            "quarantined). Orthogonal to ``forgetting_state``: legacy "
            "rows migrate as 'active' by default."
        ),
    )
    domain: str | None = Field(
        default=None,
        description=(
            "Step 12.2 — first-class search field, extracted from "
            "``tags['domain:*']`` during migration. Stripped of the "
            "``domain:`` prefix; e.g. tag 'domain:meta/self' becomes "
            "domain='meta/self'. None when no domain tag present."
        ),
    )
    signal_weight: float = Field(
        ...,
        ge=0.0,
        le=1.0,
        description="P0 — CAF dynamic signal weight (paper: dca + mudd).",
    )
    emergence_potential: float = Field(
        ...,
        ge=0.0,
        le=1.0,
        description="P0 — emergence potential (paper: llm_program_synth).",
    )
    domain_centrality: float = Field(
        ...,
        ge=0.0,
        le=1.0,
        description="P0 — PageRank centrality in the SkillGraph (paper: skill_graph).",
    )
    rvf_fragments: list[RVFFragment] = Field(
        default_factory=list,
        description="P0 — three-layer RVF fragments (may be empty when fresh).",
    )
    audit_evidence: list[AuditEvidence] = Field(
        default_factory=list,
        description="P0 — auditable evidence chain (paper: asg_si).",
    )
    collision_candidates: list[str] = Field(
        default_factory=list,
        description="P0 — overlapping skill ids (Jaccard > 0.6) for the collision engine.",
    )

    # ════════════════════════════════════════════════════════════════════
    # P1 — ARE pipeline enrichment (async, default-valid)
    # ════════════════════════════════════════════════════════════════════

    failure_signature: FailureSignature | None = Field(
        default=None,
        description="P1 — set when the node partially fails its tests.",
    )
    time_decay_tau: int = Field(
        default=100,
        ge=1,
        description="P1 — high-quality 100, waste 1000 (paper: sliding_attn_kg).",
    )
    boost_factor: float = Field(
        default=1.0,
        ge=0.0,
        description="P1 — bumped to 1.5 after 3 consecutive passes.",
    )
    layer_rank_ratio: float = Field(
        default=0.8,
        ge=0.0,
        le=1.0,
        description="P1 — DCA critical threshold (paper: dca).",
    )
    recall_cycle: int = Field(
        default=100,
        ge=1,
        description="P1 — SPCNet recall cycle (paper: spc_net).",
    )
    forgetting_state: ForgettingState = Field(
        default="active",
        description="P1 — DEAN lifecycle state (paper: dean).",
    )
    last_signal_reinforcement: datetime | None = Field(
        default=None,
        description="P1 — last time CAF reinforced this node.",
    )
    auto_expire_at: datetime | None = Field(
        default=None,
        description="P1 — DEAN auto-expiration timestamp (paper: dean).",
    )
    synthesis_method: SynthesisMethod = Field(
        default="manual",
        description="P1 — how this node was generated.",
    )
    source_data_type: SourceDataType = Field(
        default="user_instruction",
        description="P1 — origin of the seed data.",
    )

    # ════════════════════════════════════════════════════════════════════
    # P2 — business metadata (soft-validated, used for lint / display)
    # ════════════════════════════════════════════════════════════════════

    schema_version: str = Field(
        default=SCHEMA_VERSION,
        description="P2 — used by migration scripts.",
    )
    version: str = Field(default="0.1.0", description="P2 — SemVer of this skill.")
    created_at: datetime = Field(..., description="P2 — node creation time (UTC).")
    updated_at: datetime = Field(..., description="P2 — last mutation time (UTC).")
    description: str = ""
    trigger_keywords: list[str] = Field(default_factory=list)
    inputs: dict = Field(default_factory=dict)
    outputs: dict = Field(default_factory=dict)
    scripts: list[str] = Field(default_factory=list)
    examples: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)

    # ── strict mode: forbid extra keys, re-validate on assignment ──
    model_config = {
        "extra": "forbid",
        "validate_assignment": True,
    }
