"""rvf/structural.py — structural RVF: salvage subtrees of depth ≤ 2.

paper: memory_self_regen + mesu_replay (Sprint 5).
"""

from __future__ import annotations

import uuid
from typing import Any

from sf3.papers.memory_self_regen import MemorySelfRegenerator
from sf3.schema import RVFFragment, WasteCorpusEntry


def _walk(payload: Any, *, depth: int = 0, max_depth: int = 2, prefix: str = "$") -> list[tuple[str, Any]]:
    """Return (jsonpath, value) pairs for every subtree at depth ≤ max_depth."""
    out: list[tuple[str, Any]] = [(prefix, payload)]
    if depth >= max_depth:
        return out
    if isinstance(payload, dict):
        for k, v in payload.items():
            out.extend(_walk(v, depth=depth + 1, max_depth=max_depth, prefix=f"{prefix}.{k}"))
    elif isinstance(payload, list):
        for i, v in enumerate(payload):
            out.extend(_walk(v, depth=depth + 1, max_depth=max_depth, prefix=f"{prefix}[{i}]"))
    return out


def scan_structural(waste: WasteCorpusEntry) -> list[RVFFragment]:
    """Convert salvageable subtrees into structural RVFFragments."""
    pairs = _walk(waste.raw_payload, max_depth=2)
    regen = MemorySelfRegenerator()
    fragments: list[RVFFragment] = []
    for path, value in pairs:
        # Skip top-level (already represented by waste itself)
        if path == "$":
            continue
        if value in (None, "", [], {}):
            continue
        text = f"{path}={value!r}"
        regen_out = regen.regenerate(text)
        fragments.append(
            RVFFragment(
                rvf_id=f"RVF-S-{uuid.uuid4().hex[:6].upper()}",
                type="structural",
                valid_confidence=0.6,
                difficulty_param=0.4,
                subtree_path=path,
                semantic_embedding=regen_out["semantic_embedding"][:32],
                memory_type=regen_out["memory_type"],
            )
        )
    return fragments
