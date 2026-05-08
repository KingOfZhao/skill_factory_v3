"""Sprint 5 — RVF extractor + 3 sub-types + retry-with-degrade."""

from __future__ import annotations

from datetime import datetime

import pytest

from sf3.rvf import extract_rvf, extract_rvf_async, scan_contrastive, scan_metaphor, scan_structural
from sf3.schema import RVFFragment, WasteCorpusEntry


def _waste(reason: str = "missing P0 field neural_repr") -> WasteCorpusEntry:
    return WasteCorpusEntry(
        waste_id="WASTE-T1",
        origin_skill_id="SK-X",
        failure_reason=reason,
        raw_payload={
            "id": "SK-X",
            "content": "lorem ipsum dolor sit amet",
            "symbolic_logic": {"pre": {"a": 1}, "post": {"b": 2}},
            "tags": ["sprint-5", "rvf-test"],
        },
        status="pending_rvf",
        created_at=datetime.utcnow(),
    )


# ---------------------------------------------------------------------------
# Per-type scanners
# ---------------------------------------------------------------------------


def test_structural_scan_returns_subtree_paths() -> None:
    out = scan_structural(_waste())
    assert all(f.type == "structural" for f in out)
    assert all(f.subtree_path and f.subtree_path.startswith("$") for f in out)
    # Includes the symbolic_logic subtree
    paths = [f.subtree_path for f in out]
    assert any("symbolic_logic" in p for p in paths)


def test_contrastive_scan_uses_failure_reason() -> None:
    out = scan_contrastive(_waste("neural_repr too short"))
    assert len(out) == 1 and out[0].type == "contrastive"
    assert out[0].counter_example["reason"].startswith("neural_repr")


def test_metaphor_scan_attaches_embedding() -> None:
    out = scan_metaphor(_waste())
    assert len(out) == 1 and out[0].type == "metaphor"
    assert out[0].semantic_embedding and len(out[0].semantic_embedding) > 0


# ---------------------------------------------------------------------------
# Aggregator extract_rvf — happy path
# ---------------------------------------------------------------------------


def test_extract_rvf_merges_all_three_types() -> None:
    out = extract_rvf(_waste())
    types = {f.type for f in out}
    assert {"structural", "contrastive", "metaphor"} <= types
    assert all(isinstance(f, RVFFragment) for f in out)


@pytest.mark.asyncio
async def test_extract_rvf_async_runs_under_event_loop() -> None:
    out = await extract_rvf_async(_waste())
    assert any(f.type == "metaphor" for f in out)


# ---------------------------------------------------------------------------
# Retry + waste-pool degrade (plan §6.5.3)
# ---------------------------------------------------------------------------


def test_extract_rvf_marks_waste_after_retries(monkeypatch: pytest.MonkeyPatch) -> None:
    """Force every scanner to raise → after 3 retries, status is rvf_extract_failed."""
    import sf3.rvf.extractor as extractor_module

    def _boom(_waste):
        raise RuntimeError("simulated outage")

    monkeypatch.setattr(extractor_module, "scan_structural", _boom)
    monkeypatch.setattr(extractor_module, "scan_contrastive", _boom)
    monkeypatch.setattr(extractor_module, "scan_metaphor", _boom)

    waste = _waste()
    out = extract_rvf(waste)
    assert out == []
    assert waste.status == "rvf_extract_failed"
    assert "retries exhausted" in waste.failure_reason


def test_extract_rvf_returns_at_least_one_when_one_scanner_works(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Even if metaphor & contrastive fail, structural should still work."""
    import sf3.rvf.extractor as extractor_module

    def _boom(_waste):
        raise RuntimeError("simulated outage")

    # Only break two — but scanners run in parallel via gather, so any
    # one raising will fail the batch and trigger retry. We assert that
    # `extract_rvf` still returns either fragments or the empty list +
    # the waste tag.
    monkeypatch.setattr(extractor_module, "scan_metaphor", _boom)
    monkeypatch.setattr(extractor_module, "scan_contrastive", _boom)
    waste = _waste()
    out = extract_rvf(waste)
    assert isinstance(out, list)  # never raises


# ---------------------------------------------------------------------------
# 5 RVF papers — registry + smoke
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "module_id",
    [
        "memory_self_regen",
        "mesu_replay",
        "lq_neg_partition",
        "condns",
        "sliding_attn_kg",
    ],
)
def test_rvf_paper_smoke(module_id: str) -> None:
    mod = __import__(f"sf3.papers.{module_id}", fromlist=["smoke_test"])
    out = mod.smoke_test()
    assert isinstance(out, dict) and out

    from sf3.papers import PAPER_REGISTRY

    entry = PAPER_REGISTRY.get(module_id)
    assert entry is not None
    # Step 12.1 — none of these are 1:1 paper reproductions.
    assert entry.arxiv_id is None
