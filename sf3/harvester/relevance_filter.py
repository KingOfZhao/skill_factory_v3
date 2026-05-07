"""sf3.harvester.relevance_filter — DeepSeek-driven relevance scoring.

Plan §7.3 explicit: top-50 → DeepSeek scores 0..10 → keep those ≥ 7.

Auto-fallback: when DeepSeek is unhealthy the registry routes to Ollama or
mock (plan §6 Sprint 2 blocking-condition table). Tests run in mock mode by
default.
"""

from __future__ import annotations

import logging

from sf3.harvester.arxiv_client import ArxivCandidate
from sf3.llm import LLMProvider, get_provider

log = logging.getLogger(__name__)

DEFAULT_MIN_SCORE = 7.0
DEFAULT_SCALE = (0.0, 10.0)


class RelevanceFilter:
    """Score every candidate then drop those below ``min_score``."""

    def __init__(
        self,
        *,
        provider: LLMProvider | None = None,
        min_score: float = DEFAULT_MIN_SCORE,
    ) -> None:
        self.provider: LLMProvider = provider or get_provider()
        self.min_score = min_score

    def score(self, candidate: ArxivCandidate) -> float:
        prompt = (
            f"Title: {candidate.title}\n"
            f"Categories: {','.join(candidate.categories)}\n"
            f"Abstract: {candidate.abstract[:1500]}\n\n"
            f"How relevant is this paper to building an agentic skill-factory "
            f"that handles attention residuals, neuro-symbolic skills, and "
            f"emergent collisions? Reply with a single float in "
            f"[{DEFAULT_SCALE[0]}, {DEFAULT_SCALE[1]}]."
        )
        try:
            return float(self.provider.score(prompt, scale=DEFAULT_SCALE))
        except Exception as exc:  # noqa: BLE001
            log.warning("[harvester] score() failed for %s: %s", candidate.arxiv_id, exc)
            return 0.0

    def filter(self, candidates: list[ArxivCandidate]) -> list[tuple[ArxivCandidate, float]]:
        scored = [(c, self.score(c)) for c in candidates]
        return [(c, s) for (c, s) in scored if s >= self.min_score]
