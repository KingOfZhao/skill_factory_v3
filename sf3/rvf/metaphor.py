"""rvf/metaphor.py — metaphor RVF: store + cosine-scan the salvaged embedding.

Sprint 9 Step 1 added :func:`scan_metaphor_with_threshold` which exposes a
cosine-similarity reverse lookup against the in-memory KG with the
user-specified thresholds:

    * **short-term**  ≥ 0.72  → fragment can be re-injected as a hard-negative
    * **long-term**   ≥ 0.85  → waste node is revived back to active SkillNode

The threshold knobs come from the v3.2 plan §6.5.3 (RVF revival policy). When
``faiss-cpu`` is installed in a future sprint, the module-singleton ``_KG``
will be swapped for a persistent index without changing the public API.
"""

from __future__ import annotations

import math
import uuid
from typing import Any

from sf3.papers.memory_self_regen import MemorySelfRegenerator
from sf3.papers.sliding_attn_kg import SlidingAttnKG
from sf3.schema import RVFFragment, WasteCorpusEntry

# Module-singleton — Sprint 7 will swap this for a persistent FAISS index.
_KG = SlidingAttnKG(window=128)

# User-specified thresholds (Sprint 9 Step 1).
SHORT_TERM_THRESHOLD = 0.72
LONG_TERM_THRESHOLD = 0.85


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
) -> dict[str, Any]:
    """Cosine-scan the KG for the waste's embedding and decide revival.

    Returns a payload with:

    * ``fragments``           — the same RVFFragment list as :func:`scan_metaphor`
    * ``max_similarity``      — best cosine match found in the sliding KG
                                 (None if KG is empty before this scan)
    * ``passes_short_term``   — bool, ``max_similarity ≥ short_threshold``
    * ``passes_long_term``    — bool, ``max_similarity ≥ long_threshold``
    * ``revival_target``      — one of ``"long_term"``, ``"short_term"``, ``None``;
                                 callers (ARE) use this to upgrade the waste
                                 back to an active SkillNode (long-term) or to
                                 re-inject it as a contrastive hard-negative
                                 (short-term)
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

    passes_short = max_sim is not None and max_sim >= short_threshold
    passes_long = max_sim is not None and max_sim >= long_threshold
    if passes_long:
        revival_target: str | None = "long_term"
    elif passes_short:
        revival_target = "short_term"
    else:
        revival_target = None

    return {
        "fragments": fragments,
        "max_similarity": max_sim,
        "passes_short_term": passes_short,
        "passes_long_term": passes_long,
        "revival_target": revival_target,
        "thresholds": {
            "short_term": short_threshold,
            "long_term": long_threshold,
        },
    }
