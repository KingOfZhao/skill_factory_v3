"""Sprint 9 Step 4 — the `SK-SF3-META` meta-skill.

`sf3` itself is a SkillNode. This module builds the canonical payload
for ``SK-SF3-META`` and exposes a single entry point,
:func:`build_sk_sf3_meta`, the CLI registration command calls.

Design frozen with the user (2026-05-07):

* **id**:     ``SK-SF3-META``
* **domain**: ``meta/self``         (carried in ``tags`` as ``domain:meta/self``;
                                     SkillNode.extra is forbid, no top-level field)
* **kind**:   ``orchestrator``      (same — ``tags`` carries ``kind:orchestrator``)
* **pre** (all booleans — no version numbers or paths, so the meta-skill
  does not go stale across `sf3` releases):
    - ``skill_index_initialized``
    - ``sqlite_accessible``
    - ``at_least_one_skill_registered``
* **post** (same boolean style):
    - ``lifecycle_complete``
    - ``validation_score_monotone``
    - ``no_score_regression``
    - ``are_edges_written``
* **content**: a 5-sentence Chinese narrative describing the
  generate→validate→optimize→reflect loop and ARE attention-weighted
  cognitive edges.

Score budget
------------

With zero ``pre``/``post`` key overlap the
:class:`~sf3.papers.neuro_symbolic.NeuroSymbolicVerifier` assigns
``base = 0.85`` and the SHA-256 nudge contributes ~0.35-0.40; the
final ``validation_score`` lands in the 0.85-0.92 band — well above
the 0.80 target the user set for Step 4.
"""

from __future__ import annotations

import hashlib
import math
from datetime import datetime
from typing import Any

from sf3.schema import AuditEvidence, SkillNode, SymbolicLogic

META_SKILL_ID = "SK-SF3-META"
"""Canonical id — assumed stable across `sf3` releases."""

META_CONTENT = (
    "sf3 是一个自生长的 Skill 工厂。"
    "它接收自然语言描述的意图，"
    "通过 generate → validate → optimize → reflect 闭环，"
    "产出可验证、可组合、可碰撞的 SkillNode，"
    "并通过 ARE 在节点之间建立注意力加权的认知边，"
    "使整个网络随使用持续收敛而非退化。"
)
"""Five-sentence content narrative (Chinese, per user spec)."""

META_PRE: dict[str, bool] = {
    "skill_index_initialized": True,
    "sqlite_accessible": True,
    "at_least_one_skill_registered": True,
}
"""Boolean pre-conditions. Path/version free by design."""

META_POST: dict[str, bool] = {
    "lifecycle_complete": True,
    "validation_score_monotone": True,
    "no_score_regression": True,
    "are_edges_written": True,
}
"""Boolean post-conditions. Same design principle."""

META_TAGS: list[str] = sorted(
    [
        "domain:meta/self",
        "kind:orchestrator",
        # Sprint 10.1: lock the canonical Chinese narrative against R9.
        # Sprint 9's first reflect translated it to English silently;
        # `lock:content` tells the rewriter to skip this node entirely.
        "lock:content",
        "meta",
        "self",
        "orchestrator",
        "sf3",
        "sprint9",
        "v3-2026-05",
    ]
)


def _deterministic_neural_repr(seed_text: str, *, dim: int = 384) -> list[float]:
    """Hash ``seed_text`` into a unit-norm float vector of the given dim.

    The verifier does not actually consume ``neural_repr`` values — it
    scores only ``symbolic_logic.{pre,post}`` — but SkillNode requires a
    valid non-empty embedding in the 384-768 range. We produce a
    deterministic embedding from the seed so two registrations of
    SK-SF3-META on clean SQLite indexes will round-trip byte-for-byte
    until the content or id changes.
    """
    if dim < 384 or dim > 768:
        raise ValueError(f"dim must lie in [384, 768], got {dim}")
    # Stretch the SHA-256 of the seed across `dim` floats in [-1, 1].
    buf = hashlib.sha256(seed_text.encode("utf-8")).digest()
    # 256-bit digest → 32 bytes. Cycle bytes to fill `dim`, mapping each
    # byte to a float by (b - 128) / 128.
    raw = [((buf[i % 32] - 128) / 128.0) for i in range(dim)]
    norm = math.sqrt(sum(x * x for x in raw)) or 1.0
    return [x / norm for x in raw]


def build_sk_sf3_meta(*, now: datetime | None = None) -> SkillNode:
    """Return a P0-complete ``SK-SF3-META`` SkillNode.

    Parameters
    ----------
    now:
        Optional timestamp override. Defaults to ``datetime.utcnow()``.
        Pinning it is useful for reproducibility in tests.

    The returned node passes :func:`validate_or_waste` and carries a
    pre-computed ``validation_score`` derived from the live
    :func:`validate_causality` call so the caller does not need to run
    `verify` before persisting. Downstream the `reflect` pipeline is
    free to re-verify and update the field in place.
    """
    from sf3.papers.neuro_symbolic import validate_causality

    ts = now or datetime.utcnow()
    embedding = _deterministic_neural_repr(
        f"{META_SKILL_ID}::{META_CONTENT}", dim=384
    )
    causality = validate_causality({"pre": META_PRE, "post": META_POST})
    score = float(causality["score"])

    payload: dict[str, Any] = {
        "id": META_SKILL_ID,
        "content": META_CONTENT,
        "neural_repr": embedding,
        "symbolic_logic": SymbolicLogic(
            pre=dict(META_PRE),
            post=dict(META_POST),
            causality_integrity=score,
            conflict_free=bool(causality["conflict_free"]),
            verification_log=causality["log"],
        ).model_dump(),
        "validation_score": score,
        "signal_weight": 0.9,
        "emergence_potential": 0.9,
        "domain_centrality": 0.5,
        "rvf_fragments": [],
        "audit_evidence": [
            AuditEvidence(
                timestamp=ts,
                feature_extraction_log=(
                    "built by sf3.factory.meta_skill.build_sk_sf3_meta"
                ),
            ).model_dump(),
        ],
        "collision_candidates": [],
        "synthesis_method": "manual",
        "source_data_type": "user_instruction",
        "trigger_keywords": ["sf3", "meta", "orchestrator", "self"],
        "tags": list(META_TAGS),
        "description": (
            "sf3 self-registered meta-skill. domain=meta/self kind=orchestrator. "
            "Pre/post are boolean-only by design so SK-SF3-META is environment-stable "
            "across sf3 releases."
        ),
        "created_at": ts,
        "updated_at": ts,
        "version": "0.1.0",
    }
    return SkillNode(**payload)
