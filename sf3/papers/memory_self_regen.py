"""papers/memory_self_regen.py — 记忆嵌入再生成器.

Regenerates semantic embeddings (``short_term`` / ``long_term``)
from a stored RVF fragment so degraded waste can be revived back
into the active corpus.

参考思路: 记忆自再生这一认知论领域的常见思路 — 本模块
采用一个轻量确定性嵌入拼接实现, 不是某一篇论文的复现.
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
        module_id="memory_self_regen",
        title="记忆嵌入再生成器",
        cls_name="MemorySelfRegenerator",
        module=__name__,
        reference_note="参考记忆自再生的认知思路, 无单一论文对应",
        smoke_test=smoke_test,
        tags=("rvf", "metaphor", "structural"),
    )
)
