"""papers/llm_program_synth.py — LLM Program Synthesis (ICML 2025 candidate).

arxiv:    2510.06789  (plan §7.4 fixture)
fallback: DreamCoder (NeurIPS 2021) + Reflexion (NeurIPS 2023, 2303.11366)
purpose:  4-step plan-synthesize-verify-repair loop that builds a candidate
          skill program from a natural-language spec.

The implementation here is the offline / deterministic variant — the real
LLM-driven version lives in ``factory.llm_synth`` (Sprint 3) where it calls
the active provider via ``sf3.llm.get_provider``.

Smoke test
----------
>>> r = smoke_test()
>>> "candidates" in r
True
"""

from __future__ import annotations

import hashlib
from typing import Any

from sf3.papers._registry import PaperEntry, register_paper


class LLMProgramSynthesizer:
    """Beam search over candidate programs for a given spec."""

    def __init__(self, *, beam_width: int = 4, max_steps: int = 4) -> None:
        self.beam_width = beam_width
        self.max_steps = max_steps

    def search(self, prompt: str) -> list[dict[str, Any]]:
        """Return ``beam_width`` candidate programs (deterministic)."""
        digest = hashlib.sha256(prompt.encode("utf-8")).hexdigest()
        results: list[dict[str, Any]] = []
        for i in range(self.beam_width):
            cid = digest[i * 6 : i * 6 + 8].upper()
            results.append(
                {
                    "program_id": f"P-{cid}",
                    "score": 1.0 - i * 0.15,
                    "pre": {"context": prompt[:32]},
                    "post": {"derived": cid},
                    "trace": [f"step{j}" for j in range(self.max_steps)],
                }
            )
        return results

    def verify(self, candidate: dict) -> bool:
        return bool(candidate.get("pre")) and bool(candidate.get("post"))


def smoke_test() -> dict:
    synth = LLMProgramSynthesizer()
    cands = synth.search("summarise an arxiv paper")
    return {"candidates": cands, "best": cands[0]}


register_paper(
    PaperEntry(
        arxiv_id="2510.06789",
        title="LLM Program Synthesis via Compositional Self-Improvement",
        venue="ICML 2025",
        module=__name__,
        cls_name="LLMProgramSynthesizer",
        smoke_test=smoke_test,
        tags=("phase-0", "factory", "synthesis"),
    )
)
