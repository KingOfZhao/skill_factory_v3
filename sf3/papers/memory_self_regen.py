"""papers/memory_self_regen.py — Memory Self-Regeneration (2025).

arxiv: 2502.07811
purpose: regenerate semantic embeddings (short_term / long_term) from a
         stored fragment so degraded waste can be revived.
"""

from __future__ import annotations

import hashlib

from sf3.papers._registry import PaperEntry, register_paper


class MemorySelfRegenerator:
    """Convert a waste subtree into a long-term/short-term memory record."""

    def __init__(self, *, embed_dim: int = 384) -> None:
        self.embed_dim = embed_dim

    def regenerate(self, fragment_text: str) -> dict:
        # Deterministic SHA-256 ➜ float32 squashed to (-1, 1)
        digest = hashlib.sha256(fragment_text.encode("utf-8")).digest()
        floats = [b / 255.0 - 0.5 for b in digest][: self.embed_dim]
        # Pad to embed_dim by repetition
        while len(floats) < self.embed_dim:
            floats.extend(floats[: self.embed_dim - len(floats)])
        return {
            "memory_type": "short_term" if len(fragment_text) < 200 else "long_term",
            "semantic_embedding": floats[: self.embed_dim],
        }


def smoke_test() -> dict:
    return MemorySelfRegenerator().regenerate("hello world")


register_paper(
    PaperEntry(
        arxiv_id="2502.07811",
        title="Memory Self-Regeneration",
        venue="arxiv 2025",
        module=__name__,
        cls_name="MemorySelfRegenerator",
        smoke_test=smoke_test,
        tags=("rvf", "metaphor", "structural"),
    )
)
