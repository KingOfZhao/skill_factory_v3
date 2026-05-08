"""sf3.harvester.arxiv_client — arxiv search API + offline fixture mode.

Plan §7.3: weekly top-N pull from arxiv with rate-limit-friendly retry.
Set ``SF3_HARVESTER_OFFLINE=1`` to use bundled fixture papers (used by tests).
"""

from __future__ import annotations

import os
import re
import time
import xml.etree.ElementTree as ET
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime

from sf3.harvester.ai_venues import AI_KEYWORDS_RE, DEFAULT_CATEGORIES

ARXIV_API = "https://export.arxiv.org/api/query"
ATOM_NS = "{http://www.w3.org/2005/Atom}"


@dataclass
class ArxivCandidate:
    """A pulled arxiv paper candidate (pre-LLM-scoring)."""

    arxiv_id: str
    title: str
    abstract: str
    authors: list[str] = field(default_factory=list)
    categories: list[str] = field(default_factory=list)
    published_at: datetime = field(default_factory=datetime.utcnow)
    pdf_url: str = ""

    def keyword_match(self) -> bool:
        haystack = f"{self.title} {self.abstract}"
        return bool(AI_KEYWORDS_RE.search(haystack))


def _is_offline() -> bool:
    return os.environ.get("SF3_HARVESTER_OFFLINE", "").strip() in ("1", "true", "yes")


# ---------------------------------------------------------------------------
# Bundled fixture papers — offline mode + Sprint 2 phase-0 verification.
#
# IMPORTANT: every entry below is a TEST FIXTURE — NOT A REAL PAPER.
# The `arxiv_id` values use the obviously-impossible `9999.000X` form
# precisely so they cannot be confused with a live arxiv ID. Abstracts
# and titles are realistic-sounding scaffolding for harvester smoke
# tests; do NOT cite them anywhere.
# ---------------------------------------------------------------------------

_FIXTURE_PAPERS: list[ArxivCandidate] = [
    ArxivCandidate(
        # TEST FIXTURE — NOT A REAL PAPER
        arxiv_id="9999.00001",
        title="[fixture] Neuro-Symbolic Skill Generation with Verifiable Causality",
        abstract=(
            "We present a neuro-symbolic framework that pairs differentiable "
            "embeddings with first-order logic constraints to generate skills "
            "whose pre/post conditions are formally verifiable. Skill emergence "
            "is measured by causal-integrity score on held-out task chains."
        ),
        authors=["A. Chen", "B. Liu"],
        categories=["cs.AI", "cs.LG"],
        published_at=datetime(2025, 9, 12),
        pdf_url="https://arxiv.org/pdf/9999.00001",
    ),
    ArxivCandidate(
        # TEST FIXTURE — NOT A REAL PAPER
        arxiv_id="9999.00002",
        title="[fixture] LLM Program Synthesis via Compositional Self-Improvement",
        abstract=(
            "An LLM-based program-synthesis loop that uses reflexion + tool-use "
            "+ chain-of-thought to iteratively repair generated programs. "
            "We report few-shot emergence on SWE-bench under a 4-step plan."
        ),
        authors=["C. Wong"],
        categories=["cs.AI", "cs.LG", "cs.CL"],
        published_at=datetime(2025, 10, 6),
        pdf_url="https://arxiv.org/pdf/9999.00002",
    ),
    ArxivCandidate(
        # TEST FIXTURE — NOT A REAL PAPER
        arxiv_id="9999.00003",
        title="[fixture] SkillGraph Construction from Procedural Text",
        abstract=(
            "We extract skill nodes and edges from procedural text and run "
            "PageRank to estimate domain centrality. Our SkillGraph achieves "
            "F1 = 0.85 on the AGENT-bench skill-extraction subset."
        ),
        authors=["D. Park", "E. Suzuki"],
        categories=["cs.AI", "cs.CL"],
        published_at=datetime(2025, 11, 2),
        pdf_url="https://arxiv.org/pdf/9999.00003",
    ),
    ArxivCandidate(
        # TEST FIXTURE — NOT A REAL PAPER
        arxiv_id="9999.00004",
        title="[fixture] Subgraph Collision: Detecting Conflicts and Merges in SkillGraphs",
        abstract=(
            "We detect overlapping subgraphs in a SkillGraph and apply a "
            "Surgical-Rewrite policy when conflict ≥ 0.3 and overlap ≥ 0.6. "
            "Cross-domain emergence rate improves by 18% on a held-out set."
        ),
        authors=["F. Wang"],
        categories=["cs.AI", "cs.LG"],
        published_at=datetime(2025, 11, 13),
        pdf_url="https://arxiv.org/pdf/9999.00004",
    ),
]


class ArxivClient:
    """Lazy arxiv client with offline fixture mode."""

    def __init__(self, *, timeout_s: float = 15.0) -> None:
        self.timeout_s = timeout_s

    def search(
        self,
        *,
        categories: Iterable[str] = DEFAULT_CATEGORIES,
        max_results: int = 50,
        keyword_filter: bool = True,
    ) -> list[ArxivCandidate]:
        """Return up to ``max_results`` candidates matching the AI categories."""
        if _is_offline():
            results = list(_FIXTURE_PAPERS)
        else:
            results = self._network_search(
                categories=categories, max_results=max_results
            )
        if keyword_filter:
            results = [c for c in results if c.keyword_match()]
        return results[:max_results]

    # ── network branch ─────────────────────────────────────────

    def _network_search(
        self,
        *,
        categories: Iterable[str],
        max_results: int,
    ) -> list[ArxivCandidate]:
        try:
            import httpx
        except ImportError as exc:  # pragma: no cover
            raise RuntimeError(
                "httpx not installed. Either set SF3_HARVESTER_OFFLINE=1 or "
                "run: uv pip install -e .[llm]"
            ) from exc

        cat_query = "+OR+".join(f"cat:{c}" for c in categories)
        params = {
            "search_query": cat_query,
            "sortBy": "submittedDate",
            "sortOrder": "descending",
            "max_results": str(max_results),
        }
        for attempt in range(5):
            try:
                with httpx.Client(timeout=self.timeout_s) as cli:
                    resp = cli.get(ARXIV_API, params=params)
                    resp.raise_for_status()
                    return self._parse_atom(resp.text)
            except Exception:
                time.sleep(min(2**attempt, 60))
                continue
        return []

    @staticmethod
    def _parse_atom(xml_text: str) -> list[ArxivCandidate]:
        try:
            root = ET.fromstring(xml_text)
        except ET.ParseError:
            return []
        out: list[ArxivCandidate] = []
        for entry in root.findall(f"{ATOM_NS}entry"):
            arxiv_url = (entry.findtext(f"{ATOM_NS}id") or "").strip()
            arxiv_id = re.sub(r"^.*?/abs/", "", arxiv_url).strip()
            title = (entry.findtext(f"{ATOM_NS}title") or "").strip()
            abstract = (entry.findtext(f"{ATOM_NS}summary") or "").strip()
            published_raw = (entry.findtext(f"{ATOM_NS}published") or "").strip()
            try:
                published_at = datetime.fromisoformat(published_raw.replace("Z", "+00:00"))
                published_at = published_at.replace(tzinfo=None)
            except ValueError:
                published_at = datetime.utcnow()
            authors = [
                (a.findtext(f"{ATOM_NS}name") or "").strip()
                for a in entry.findall(f"{ATOM_NS}author")
            ]
            categories: list[str] = []
            for cat in entry.findall(
                "{http://arxiv.org/schemas/atom}primary_category"
            ) + entry.findall("category"):
                term = cat.attrib.get("term", "")
                if term:
                    categories.append(term)
            out.append(
                ArxivCandidate(
                    arxiv_id=arxiv_id,
                    title=title,
                    abstract=abstract,
                    authors=[a for a in authors if a],
                    categories=categories,
                    published_at=published_at,
                    pdf_url=f"https://arxiv.org/pdf/{arxiv_id}",
                )
            )
        return out
