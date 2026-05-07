"""rvf/metaphor.py — metaphor RVF: store + cosine-scan the salvaged embedding.

Sprint 9 Step 1 added :func:`scan_metaphor_with_threshold` which exposes a
cosine-similarity reverse lookup against the in-memory KG with two
**age-gated** thresholds:

    * fresh waste (``age_days < long_term_age_days``)  ⇒ short threshold 0.72
      → fragment can be re-injected as a hard-negative.
    * aged  waste (``age_days ≥ long_term_age_days``)  ⇒ long  threshold 0.85
      → waste node is revived back to an active SkillNode (long-term path).

The age gate prevents stale waste (already past the forgetting curve, plan
§6.5.3 / DEAN ``time_decay_tau``) from being trivially revived through the
permissive 0.72 threshold. Sprint-9-step-1 review (post-mortem) flagged the
original "cosine-magnitude-only" routing as a precision regression — fixed
here.

Threshold knobs come from the v3.2 plan §6.5.3 (RVF revival policy). When
``faiss-cpu`` is installed in a future sprint, the module-singleton ``_KG``
will be swapped for a persistent index without changing the public API.
"""

from __future__ import annotations

import math
import uuid
from datetime import datetime
from typing import Any

from sf3.papers.memory_self_regen import MemorySelfRegenerator
from sf3.papers.sliding_attn_kg import SlidingAttnKG
from sf3.schema import RVFFragment, WasteCorpusEntry

# Module-singleton — Sprint 7 will swap this for a persistent FAISS index.
_KG = SlidingAttnKG(window=128)

# User-specified thresholds (Sprint 9 Step 1).
SHORT_TERM_THRESHOLD = 0.72   # applied to fresh waste (age < age cutoff)
LONG_TERM_THRESHOLD = 0.85    # applied to aged waste (age ≥ age cutoff)
LONG_TERM_AGE_DAYS = 7        # waste age (days) cutoff between fresh / aged


def _cosine(a: list[float], b: list[float]) -> float:
    """Cosine similarity in [-1, 1]; safe on zero vectors."""
    if not a or not b:
        return 0.0
    dot = sum(x * y for x, y in zip(a, b, strict=False))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return dot / (norm_a * norm_b)


def scan_metaphor(waste: WasteCorpusEntry) -> list[RVFFragment]:
    """One metaphor fragment per waste, indexed in the sliding KG."""
    text = (
        waste.raw_payload.get("content")
        or str(waste.raw_payload)[:200]
    )
    regen = MemorySelfRegenerator(embed_dim=32).regenerate(text)
    embedding = regen["semantic_embedding"]
    _KG.add(embedding)
    return [
        RVFFragment(
            rvf_id=f"RVF-M-{uuid.uuid4().hex[:6].upper()}",
            type="metaphor",
            valid_confidence=0.5,
            difficulty_param=0.5,
            semantic_embedding=embedding,
            memory_type=regen["memory_type"],
            faiss_index_id=hash(text) & 0xFFFFFFFF,
        )
    ]


def scan_metaphor_with_threshold(
    waste: WasteCorpusEntry,
    *,
    short_threshold: float = SHORT_TERM_THRESHOLD,
    long_threshold: float = LONG_TERM_THRESHOLD,
    long_term_age_days: int = LONG_TERM_AGE_DAYS,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Cosine-scan the KG for the waste's embedding and decide revival.

    The revival path is selected by **waste age**, not by cosine magnitude:

    * ``age_days < long_term_age_days`` (fresh) ⇒ apply ``short_threshold``;
      a pass becomes ``revival_target="short_term"`` (hard-negative inject).
    * ``age_days ≥ long_term_age_days`` (aged)  ⇒ apply ``long_threshold``;
      a pass becomes ``revival_target="long_term"`` (revive to active node).

    This rejects the precision regression where stale waste — already past
    the DEAN forgetting curve — could be revived via the permissive 0.72
    threshold just because cosine was high.

    Parameters
    ----------
    short_threshold, long_threshold:
        Cosine cutoffs for fresh / aged buckets respectively.
    long_term_age_days:
        Day cutoff between fresh and aged. ``≥`` is aged.
    now:
        Override for ``datetime.utcnow()``; tests pin this for deterministic
        age computation.

    Returns
    -------
    dict
        * ``fragments``           — same as :func:`scan_metaphor`
        * ``max_similarity``      — best cosine match (None if KG empty)
        * ``age_days``            — waste age in days at scan time
        * ``is_aged``             — bool, ``age_days ≥ long_term_age_days``
        * ``applied_threshold``   — float, the threshold actually used
        * ``passes``              — bool, ``max_similarity ≥ applied_threshold``
        * ``revival_target``      — ``"long_term"`` / ``"short_term"`` /
                                     ``None`` if not passing the age-gated
                                     threshold
        * ``thresholds``          — both raw cutoffs + age cutoff for audit
    """
    text = (
        waste.raw_payload.get("content")
        or str(waste.raw_payload)[:200]
    )
    regen = MemorySelfRegenerator(embed_dim=32).regenerate(text)
    embedding = regen["semantic_embedding"]

    # Snapshot the existing KG buffer BEFORE adding the new embedding so we
    # don't trivially match ourselves at cosine ≈ 1.0.
    snapshot = list(_KG._buf)  # noqa: SLF001 — module-singleton, safe.
    max_sim: float | None = None
    if snapshot:
        sims = [_cosine(embedding, e) for e in snapshot]
        max_sim = max(sims) if sims else None

    # Now index the fresh embedding so the next scan sees it.
    _KG.add(embedding)

    # cosine ∈ [-1, 1] but RVFFragment.valid_confidence ∈ [0, 1].
    confidence = 0.5 if max_sim is None else max(0.0, min(1.0, max_sim))
    fragments = [
        RVFFragment(
            rvf_id=f"RVF-M-{uuid.uuid4().hex[:6].upper()}",
            type="metaphor",
            valid_confidence=confidence,
            difficulty_param=0.5,
            semantic_embedding=embedding,
            memory_type=regen["memory_type"],
            faiss_index_id=hash(text) & 0xFFFFFFFF,
        )
    ]

    # ── age gate: pick threshold based on how long the waste has been around
    reference = now or datetime.utcnow()
    # ``waste.created_at`` is a naive datetime in this project (validate_or_waste
    # uses ``datetime.utcnow()``); subtraction is therefore safe.
    age_days = max(0, (reference - waste.created_at).days)
    is_aged = age_days >= long_term_age_days
    applied_threshold = long_threshold if is_aged else short_threshold
    passes = max_sim is not None and max_sim >= applied_threshold
    if not passes:
        revival_target: str | None = None
    else:
        revival_target = "long_term" if is_aged else "short_term"

    return {
        "fragments": fragments,
        "max_similarity": max_sim,
        "age_days": age_days,
        "is_aged": is_aged,
        "applied_threshold": applied_threshold,
        "passes": passes,
        "revival_target": revival_target,
        "thresholds": {
            "short_term": short_threshold,
            "long_term": long_threshold,
            "age_cutoff_days": long_term_age_days,
        },
    }
