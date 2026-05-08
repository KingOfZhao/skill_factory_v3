"""sf3.schema — single source of truth (Pydantic v2).

Plan §4: every other layer (CLI, LLM, papers, CAF, RVF, collision, storage)
depends on this package; nothing flows the other way. Bumping any P0 field
**must** also bump `SCHEMA_VERSION` and ship a migration script.

Public surface
--------------
- :class:`SkillNode`       — the unit of cognition
- :class:`SymbolicLogic`   — formal-logic constraints (P0 pre/post)
- :class:`FailureSignature`— diagnostic record on partial failures
- :class:`AuditEvidence`   — verifier-auditor evidence chain
- :class:`RVFFragment`     — residual-valid fragment (3 subtypes)
- :class:`WasteCorpusEntry`— demoted node awaiting RVF mining
- :class:`NetworkEdge`     — SkillGraph edge
- :class:`CAFConfig`       — 4-layer CAF pipeline config
- :class:`CollisionRecord` — collision engine output
- :class:`PaperEntry`      — harvested paper
- :class:`ChainTrace`      — orchestrator chain execution trace
- :func:`validate_or_waste`— the canonical validation gate (plan §4.3)
- :data:`SCHEMA_VERSION`   — bumped on any breaking change
"""

from __future__ import annotations

import os
import uuid
from datetime import datetime

from pydantic import ValidationError

from sf3.schema.are_report import AREReport
from sf3.schema.audit import AuditEvidence
from sf3.schema.caf_config import CAFConfig
from sf3.schema.chain_trace import ChainStatus, ChainStep, ChainTrace
from sf3.schema.collision import CollisionAction, CollisionPriority, CollisionRecord
from sf3.schema.network_edge import EdgeKind, NetworkEdge
from sf3.schema.paper import PaperEntry, PaperStatus, PaperVenue
from sf3.schema.reflect_report import ReflectReport
from sf3.schema.rvf import RVFFragment, RVFInjectTarget, RVFMemoryType, RVFType
from sf3.schema.skill_node import (
    NEURAL_REPR_MAX_DIM,
    NEURAL_REPR_MIN_DIM,
    SCHEMA_VERSION,
    FailureSignature,
    ForgettingState,
    SkillNode,
    SkillStatus,
    SourceDataType,
    SymbolicLogic,
    SynthesisMethod,
)
from sf3.schema.waste_corpus import WasteCorpusEntry, WasteStatus

__all__ = [
    # versioning
    "SCHEMA_VERSION",
    "NEURAL_REPR_MIN_DIM",
    "NEURAL_REPR_MAX_DIM",
    # core
    "SkillNode",
    "SymbolicLogic",
    "FailureSignature",
    "AuditEvidence",
    "RVFFragment",
    "WasteCorpusEntry",
    # ARE / harvester / orchestrator
    "NetworkEdge",
    "AREReport",
    "ReflectReport",
    "CAFConfig",
    "CollisionRecord",
    "PaperEntry",
    "ChainTrace",
    "ChainStep",
    # enumerations re-export
    "EdgeKind",
    "RVFType",
    "RVFMemoryType",
    "RVFInjectTarget",
    "WasteStatus",
    "CollisionAction",
    "CollisionPriority",
    "PaperVenue",
    "PaperStatus",
    "ChainStatus",
    "ForgettingState",
    "SkillStatus",
    "SynthesisMethod",
    "SourceDataType",
    # validation gate
    "validate_or_waste",
    "ValidationOutcome",
]

# Type alias for the disjunction returned by `validate_or_waste`.
ValidationOutcome = SkillNode | WasteCorpusEntry


def validate_or_waste(raw: dict) -> ValidationOutcome:
    """The canonical validation gate (plan §4.3).

    Try to build a :class:`SkillNode` from ``raw``. If P0 validation fails, do
    **not** raise — instead demote the payload to a :class:`WasteCorpusEntry`
    so the RVF extractor (Sprint 5) can mine salvageable fragments.

    Parameters
    ----------
    raw:
        Plain ``dict`` payload (e.g. parsed JSON from disk or LLM output).

    Returns
    -------
    SkillNode | WasteCorpusEntry
        ``SkillNode`` if all P0 fields are valid; otherwise
        ``WasteCorpusEntry`` with ``status="pending_rvf"``.

    Notes
    -----
    The waste's :pyattr:`WasteCorpusEntry.raw_payload` keeps the original dict
    verbatim so the structural / contrastive / metaphor scanners (Sprint 5)
    can walk the subtree.
    """
    try:
        outcome: ValidationOutcome = SkillNode(**raw)
    except ValidationError as exc:
        outcome = WasteCorpusEntry(
            waste_id=f"WASTE-{uuid.uuid4().hex[:8].upper()}",
            origin_skill_id=str(raw.get("id", "anonymous")),
            failure_reason=_truncate(str(exc), limit=2000),
            raw_payload=dict(raw),  # defensive copy
            status="pending_rvf",
            created_at=datetime.utcnow(),
        )
    _maybe_run_are_hook(outcome)
    return outcome


def _maybe_run_are_hook(outcome: ValidationOutcome) -> None:
    """env-gated auto-ARE: SF3_ARE_AUTO_RUN=1 → feed outcome to ARE round.

    Lazy-imports ``sf3.caf.are_pipeline`` to avoid the schema → caf circular
    dependency at module load time. Errors inside the hook are swallowed so a
    broken ARE never blocks the validation gate.
    """
    if os.environ.get("SF3_ARE_AUTO_RUN") != "1":
        return
    try:
        from sf3.caf.are_pipeline import run_are

        if isinstance(outcome, SkillNode):
            run_are([outcome])
        else:
            run_are([], waste=[outcome])
    except Exception:  # noqa: BLE001 — hook must not break validation
        return


def _truncate(text: str, *, limit: int) -> str:
    """Truncate long error strings so a waste record never explodes the index."""
    if len(text) <= limit:
        return text
    return text[: limit - 12] + "...[truncated]"
