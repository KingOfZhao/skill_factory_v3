"""Sprint 2 — harvester layer (arxiv client offline + paper_to_skill + scheduler)."""

from __future__ import annotations

from pathlib import Path

import pytest

from sf3.harvester import (
    ArxivClient,
    HarvestScheduler,
    RelevanceFilter,
    paper_to_skill,
)
from sf3.harvester.ai_venues import AI_KEYWORDS_RE, default_categories
from sf3.llm import get_provider
from sf3.schema import SkillNode, validate_or_waste
from sf3.storage.shard_manager import ShardManager
from sf3.storage.sqlite_index import SQLiteIndex


@pytest.fixture(autouse=True)
def force_offline(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every harvester test runs offline + with the mock LLM."""
    monkeypatch.setenv("SF3_HARVESTER_OFFLINE", "1")
    monkeypatch.setenv("SF3_LLM_MOCK", "1")


# ---------------------------------------------------------------------------
# arxiv_client + ai_venues
# ---------------------------------------------------------------------------


def test_default_categories_are_ai_only() -> None:
    assert set(default_categories()) == {"cs.AI", "cs.LG", "cs.CL"}


def test_keyword_regex_matches_plan_terms() -> None:
    for kw in (
        "skill",
        "attention residuals",
        "RAG agent",
        "chain-of-thought",
        "neuro-symbolic",
    ):
        assert AI_KEYWORDS_RE.search(kw)


def test_arxiv_client_returns_fixture_papers_offline() -> None:
    cli = ArxivClient()
    cands = cli.search(max_results=10)
    assert len(cands) >= 4
    ids = {c.arxiv_id for c in cands}
    # Step 12.1 — fixture IDs are obvious-test "9999.000X" form so
    # they cannot be confused with a live arxiv ID.
    assert "9999.00001" in ids  # neuro-symbolic stand-in
    assert "9999.00004" in ids  # subgraph-collision stand-in
    assert all(i.startswith("9999.") for i in ids), (
        f"every fixture ID must use the 9999.* test-marker form, got {ids}"
    )


# ---------------------------------------------------------------------------
# RelevanceFilter
# ---------------------------------------------------------------------------


def test_relevance_filter_keeps_high_scoring() -> None:
    cli = ArxivClient()
    cands = cli.search(max_results=10)
    f = RelevanceFilter(min_score=0.0)  # accept all
    kept = f.filter(cands)
    assert len(kept) == len(cands)


def test_relevance_filter_drops_below_threshold() -> None:
    cli = ArxivClient()
    cands = cli.search(max_results=10)
    f = RelevanceFilter(min_score=11.0)  # impossible threshold
    assert f.filter(cands) == []


# ---------------------------------------------------------------------------
# paper_to_skill
# ---------------------------------------------------------------------------


def test_paper_to_skill_produces_p0_complete_payload() -> None:
    cli = ArxivClient()
    cand = cli.search(max_results=1)[0]
    payload = paper_to_skill(cand, provider=get_provider())
    outcome = validate_or_waste(payload)
    assert isinstance(outcome, SkillNode), payload
    assert outcome.id.startswith("SK-")
    assert outcome.synthesis_method == "paper_harvest"
    assert outcome.source_data_type == "paper_harvest"
    assert len(outcome.neural_repr) == 384


def test_paper_to_skill_attaches_arxiv_tag() -> None:
    cli = ArxivClient()
    cand = cli.search(max_results=1)[0]
    payload = paper_to_skill(cand, provider=get_provider())
    assert cand.arxiv_id in payload["tags"]


# ---------------------------------------------------------------------------
# HarvestScheduler — full pipeline
# ---------------------------------------------------------------------------


def test_scheduler_run_once_persists_skills(tmp_path: Path) -> None:
    idx = SQLiteIndex(tmp_path / "idx.sqlite")
    sm = ShardManager(tmp_path)
    sched = HarvestScheduler(
        index=idx,
        shards=sm,
        top_n=10,
        min_score=0.0,  # accept all
    )
    report = sched.run_once()
    assert report.pulled >= 4
    assert report.kept >= 4
    assert report.skills_created >= 4
    assert idx.count() >= 4
    # Re-run: every paper is now a duplicate.
    report2 = sched.run_once()
    assert report2.duplicate_arxiv_ids >= 4
    assert report2.skills_created == 0


def test_scheduler_demotes_invalid_payload(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Force every paper_to_skill output to be invalid → all rows become wastes."""
    import sf3.harvester.scheduler as scheduler_module

    def _bad_paper_to_skill(*_args, **_kw):
        return {"id": "SK-BROKEN"}  # missing every other P0 field

    monkeypatch.setattr(scheduler_module, "paper_to_skill", _bad_paper_to_skill)
    idx = SQLiteIndex(tmp_path / "idx.sqlite")
    sm = ShardManager(tmp_path)
    sched = HarvestScheduler(index=idx, shards=sm, top_n=10, min_score=0.0)
    report = sched.run_once()
    assert report.skills_created == 0
    assert report.wastes_created >= 4
    assert idx.waste_count() >= 4
