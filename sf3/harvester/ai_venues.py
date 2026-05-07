"""sf3.harvester.ai_venues — arxiv categories + AI-only keyword regex.

Plan §7.3 explicit user requirement: AI domain only.
  - arxiv main classes: cs.AI / cs.LG / cs.CL
  - keywords (regex):  (skill|attention|residual|agent|RAG|tool|self-improv|
                       reflexion|chain.of.thought|emergence|CoT|few-shot)
"""

from __future__ import annotations

import re
from typing import Final

# Top-level AI venues (plan §7) — used for OpenReview RSS later.
AI_VENUES: Final[tuple[str, ...]] = (
    "ICML",
    "NeurIPS",
    "ICLR",
    "AAAI",
    "ACL",
    "EMNLP",
    "OpenReview",
)

# Plan §7.3 — arxiv main classes restricted to the AI bucket.
DEFAULT_CATEGORIES: Final[tuple[str, ...]] = ("cs.AI", "cs.LG", "cs.CL")


def default_categories() -> tuple[str, ...]:
    """Return the categories used by the harvester (plan §7.3)."""
    return DEFAULT_CATEGORIES


# Plan §7.3 — relevance regex (case-insensitive). Hits → keep candidate.
AI_KEYWORDS_RE: Final[re.Pattern] = re.compile(
    r"(skill|attention|residual|agent|RAG|tool|self.improv|"
    r"reflexion|chain.of.thought|emergence|CoT|few.shot|"
    r"neuro.symbolic|program.synthesis|skill.graph|subgraph.collision)",
    flags=re.IGNORECASE,
)
