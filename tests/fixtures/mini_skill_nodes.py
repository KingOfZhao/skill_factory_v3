"""Reusable SkillNode fixtures (plan §3 — 5 mini standard fixtures).

Every helper returns a *fresh* dict suitable for :func:`validate_or_waste`.
Sprint-1 tests + later sprints (fixture sharing) reuse these.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sf3.schema import (
    NEURAL_REPR_MAX_DIM,
    NEURAL_REPR_MIN_DIM,
    AuditEvidence,
    SymbolicLogic,
)


def _embedding(dim: int = NEURAL_REPR_MIN_DIM, *, fill: float = 0.1) -> list[float]:
    """Return a uniform list[float] of ``dim`` length within [-1, 1]."""
    if dim < NEURAL_REPR_MIN_DIM or dim > NEURAL_REPR_MAX_DIM:
        raise ValueError(f"dim must be in [{NEURAL_REPR_MIN_DIM}, {NEURAL_REPR_MAX_DIM}]")
    return [fill] * dim


def _now() -> datetime:
    return datetime.now(tz=timezone.utc).replace(tzinfo=None)


def minimal_p0() -> dict[str, Any]:
    """The smallest legal SkillNode payload (P0-only with default-valid P1/P2)."""
    now = _now()
    return {
        "id": "SK-FIX-MIN1",
        "content": "minimal P0-only SkillNode",
        "neural_repr": _embedding(NEURAL_REPR_MIN_DIM, fill=0.1),
        "symbolic_logic": SymbolicLogic(
            pre={"foo": 1},
            post={"bar": 2},
        ).model_dump(),
        "validation_score": 0.0,
        "signal_weight": 0.5,
        "emergence_potential": 0.5,
        "domain_centrality": 0.0,
        "rvf_fragments": [],
        "audit_evidence": [AuditEvidence(timestamp=now).model_dump()],
        "collision_candidates": [],
        "created_at": now,
        "updated_at": now,
    }


def high_quality() -> dict[str, Any]:
    """A high-quality SkillNode (high signal_weight + emergence + centrality)."""
    p = minimal_p0()
    p["id"] = "SK-FIX-HQ01"
    p["content"] = "polished skill from a peer-reviewed paper"
    p["validation_score"] = 0.95
    p["signal_weight"] = 0.92
    p["emergence_potential"] = 0.88
    p["domain_centrality"] = 0.81
    p["synthesis_method"] = "paper_harvest"
    p["source_data_type"] = "paper_harvest"
    return p


def waste_origin() -> dict[str, Any]:
    """Looks legal but with weak metrics — a future RVF target candidate."""
    p = minimal_p0()
    p["id"] = "SK-FIX-WST1"
    p["validation_score"] = 0.05
    p["signal_weight"] = 0.05
    p["emergence_potential"] = 0.10
    p["forgetting_state"] = "short_term"
    return p


def max_dim() -> dict[str, Any]:
    """SkillNode at the upper neural_repr limit (768 dims)."""
    p = minimal_p0()
    p["id"] = "SK-FIX-MAX1"
    p["neural_repr"] = _embedding(NEURAL_REPR_MAX_DIM, fill=-0.2)
    return p


def with_collisions() -> dict[str, Any]:
    """SkillNode with non-trivial collision_candidates (Sprint 6 dependency)."""
    p = minimal_p0()
    p["id"] = "SK-FIX-COL1"
    p["collision_candidates"] = ["SK-FIX-MIN1", "SK-FIX-HQ01"]
    p["signal_weight"] = 0.85  # high-priority candidate
    return p


# Public mapping used by tests + later sprints.
FIXTURES = {
    "minimal_p0": minimal_p0,
    "high_quality": high_quality,
    "waste_origin": waste_origin,
    "max_dim": max_dim,
    "with_collisions": with_collisions,
}
