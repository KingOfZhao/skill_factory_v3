"""rvf/metaphor.py — metaphor RVF: store the salvaged embedding in a sliding KG."""

from __future__ import annotations

import uuid

from sf3.papers.memory_self_regen import MemorySelfRegenerator
from sf3.papers.sliding_attn_kg import SlidingAttnKG
from sf3.schema import RVFFragment, WasteCorpusEntry

# Module-singleton — Sprint 7 will swap this for a persistent FAISS index.
_KG = SlidingAttnKG(window=128)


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
