"""sf3.harvester — paper harvest pipeline (plan §7).

Weekly flow (cron'd by `scheduler.py`):
  1. arxiv_client     pull top-N from cs.AI / cs.LG / cs.CL
  2. relevance_filter LLM scores each → keep those ≥ min_score
  3. paper_to_skill   prompt LLM to extract a SkillNode payload
  4. validate_or_waste schema gate (plan §4.3); failures → waste pool
  5. nas_sync         push to NAS via NASRouter (plan §7.1.1)
"""

from sf3.harvester.ai_venues import AI_KEYWORDS_RE, AI_VENUES, default_categories
from sf3.harvester.arxiv_client import ArxivCandidate, ArxivClient
from sf3.harvester.paper_to_skill import paper_to_skill
from sf3.harvester.relevance_filter import RelevanceFilter
from sf3.harvester.scheduler import HarvestScheduler

__all__ = [
    "AI_VENUES",
    "AI_KEYWORDS_RE",
    "default_categories",
    "ArxivClient",
    "ArxivCandidate",
    "RelevanceFilter",
    "paper_to_skill",
    "HarvestScheduler",
]
