"""sf3.harvester.scheduler — orchestrate a single harvest run.

Plan §7: weekly cron pulls top-N candidates → relevance filter → paper_to_skill
→ validate_or_waste → push to NAS via NASRouter. The Sprint 8 cron caller
will simply invoke :func:`HarvestScheduler.run_once`.
"""

from __future__ import annotations

import hashlib
import logging
import time
from dataclasses import dataclass

from sf3.harvester.arxiv_client import ArxivCandidate, ArxivClient
from sf3.harvester.paper_to_skill import paper_to_skill
from sf3.harvester.relevance_filter import RelevanceFilter
from sf3.llm import LLMProvider, get_provider
from sf3.schema import SkillNode, WasteCorpusEntry, validate_or_waste
from sf3.storage.shard_manager import ShardManager
from sf3.storage.sqlite_index import SQLiteIndex

log = logging.getLogger(__name__)


@dataclass
class HarvestReport:
    """Plan §7.3 weekly harvest report payload."""

    pulled: int
    kept: int
    skills_created: int
    wastes_created: int
    duplicate_arxiv_ids: int
    duration_s: float
    skill_ids: list[str]
    waste_ids: list[str]


class HarvestScheduler:
    """One-shot weekly harvest orchestrator (plan §7)."""

    def __init__(
        self,
        *,
        provider: LLMProvider | None = None,
        index: SQLiteIndex | None = None,
        shards: ShardManager | None = None,
        top_n: int = 50,
        min_score: float = 7.0,
    ) -> None:
        self.provider = provider or get_provider()
        self.index = index or SQLiteIndex()
        self.shards = shards or ShardManager()
        self.client = ArxivClient()
        self.filter = RelevanceFilter(provider=self.provider, min_score=min_score)
        self.top_n = top_n

    def run_once(self) -> HarvestReport:
        start = time.perf_counter()
        candidates = self.client.search(max_results=self.top_n)

        # De-duplicate against the index (plan §7.3 — abstract hash + arxiv_id).
        seen: set[str] = set()
        deduped: list[ArxivCandidate] = []
        duplicates = 0
        for c in candidates:
            key = c.arxiv_id or hashlib.sha256(c.title.encode()).hexdigest()[:16]
            if key in seen:
                duplicates += 1
                continue
            seen.add(key)
            # Skip candidates already produced by a prior harvest.
            existing = self.index.search(c.arxiv_id, limit=1)
            if existing:
                duplicates += 1
                continue
            deduped.append(c)

        scored = self.filter.filter(deduped)

        skill_ids: list[str] = []
        waste_ids: list[str] = []
        for cand, score in scored:
            payload = paper_to_skill(cand, provider=self.provider, score=score)
            outcome = validate_or_waste(payload)
            if isinstance(outcome, SkillNode):
                self.index.upsert(outcome)
                self.shards.write(outcome)
                skill_ids.append(outcome.id)
            elif isinstance(outcome, WasteCorpusEntry):
                self.index.upsert_waste(
                    waste_id=outcome.waste_id,
                    origin_skill_id=outcome.origin_skill_id,
                    failure_reason=outcome.failure_reason,
                    status=outcome.status,
                    payload=payload,
                    created_at_iso=outcome.created_at.isoformat(),
                )
                waste_ids.append(outcome.waste_id)

        duration = time.perf_counter() - start
        report = HarvestReport(
            pulled=len(candidates),
            kept=len(scored),
            skills_created=len(skill_ids),
            wastes_created=len(waste_ids),
            duplicate_arxiv_ids=duplicates,
            duration_s=duration,
            skill_ids=skill_ids,
            waste_ids=waste_ids,
        )
        log.info("[harvester] %s", report)
        return report
