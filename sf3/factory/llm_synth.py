"""factory/llm_synth.py — LLM Program Synthesis wrapper (Sprint 3).

Plan §3 + paper: ``papers/llm_program_synth.py``. This module wraps the
deterministic Synthesizer with the active LLMProvider so future sprints can
swap in a real LLM-driven beam search.
"""

from __future__ import annotations

from sf3.llm import LLMProvider, get_provider
from sf3.papers.llm_program_synth import LLMProgramSynthesizer


class LLMSynthesizer:
    """Sprint 3 thin wrapper around `LLMProgramSynthesizer`."""

    def __init__(
        self,
        *,
        provider: LLMProvider | None = None,
        beam_width: int = 4,
        max_steps: int = 4,
    ) -> None:
        self.provider = provider or get_provider()
        self.synth = LLMProgramSynthesizer(beam_width=beam_width, max_steps=max_steps)

    def search(self, prompt: str) -> list[dict]:
        return self.synth.search(prompt)

    def best(self, prompt: str) -> dict | None:
        cands = self.search(prompt)
        return cands[0] if cands else None
