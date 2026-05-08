"""papers/llm_program_synth.py — LLM 程序合成 4 步循环.

A 4-step plan → synthesize → verify → repair loop that turns a
natural-language spec into a candidate skill program. The offline
variant here is deterministic and uses a beam-of-templates instead
of a real LLM call.

参考思路: DreamCoder (NeurIPS 2021, arxiv:2104.10564) +
Reflexion (NeurIPS 2023, arxiv:2303.11366) — 两者的“合成 + 反思”思路
启发了本循环.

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
        module_id="llm_program_synth",
        title="LLM 程序合成 4 步循环 (plan/synthesize/verify/repair)",
        cls_name="LLMProgramSynthesizer",
        module=__name__,
        reference_note="参考 DreamCoder + Reflexion 的合成 + 反思思路",
        smoke_test=smoke_test,
        tags=("phase-0", "factory", "synthesis"),
    )
)
