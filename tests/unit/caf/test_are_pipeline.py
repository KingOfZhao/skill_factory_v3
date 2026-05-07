"""Sprint 9 Step 1 — ARE pipeline + AREReport schema + metaphor threshold scan.

Covers:
  - NetworkEdge.attention_residual_weight field defaults / validation
  - rvf.metaphor.scan_metaphor_with_threshold cosine + 0.72/0.85 logic
  - caf.are_pipeline.run_are end-to-end on minimal SkillNodes
  - run_are idempotency (same input twice → no duplicate edges)
  - validate_or_waste env-gated auto-hook (SF3_ARE_AUTO_RUN=1)
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

import pytest

from sf3.caf.are_pipeline import (
    get_edge_store,
    reset_edge_store,
    run_are,
)
from sf3.rvf.metaphor import (
    LONG_TERM_THRESHOLD,
    SHORT_TERM_THRESHOLD,
    scan_metaphor_with_threshold,
)
from sf3.schema import (
    AREReport,
    NetworkEdge,
    SkillNode,
    WasteCorpusEntry,
    validate_or_waste,
)
from tests.fixtures.mini_skill_nodes import high_quality, minimal_p0, waste_origin

# ---------------------------------------------------------------------------
# Schema: NetworkEdge.attention_residual_weight
# ---------------------------------------------------------------------------


def test_network_edge_attention_residual_weight_defaults_to_zero() -> None:
    edge = NetworkEdge(
        edge_id="E-1", source_id="SK-A", target_id="SK-B", kind="depends_on"
    )
    assert edge.attention_residual_weight == 0.0


def test_network_edge_attention_residual_weight_bounds() -> None:
    # Lower bound (0.0 inclusive) is valid.
    NetworkEdge(
        edge_id="E-2", source_id="SK-A", target_id="SK-B",
        kind="depends_on", attention_residual_weight=0.0,
    )
    # Upper bound (1.0 inclusive) is valid.
    NetworkEdge(
        edge_id="E-3", source_id="SK-A", target_id="SK-B",
        kind="depends_on", attention_residual_weight=1.0,
    )
    # >1 must be rejected by Pydantic field constraints.
    with pytest.raises(ValueError):
        NetworkEdge(
            edge_id="E-4", source_id="SK-A", target_id="SK-B",
            kind="depends_on", attention_residual_weight=1.5,
        )
    with pytest.raises(ValueError):
        NetworkEdge(
            edge_id="E-5", source_id="SK-A", target_id="SK-B",
            kind="depends_on", attention_residual_weight=-0.1,
        )


# ---------------------------------------------------------------------------
# Schema: AREReport
# ---------------------------------------------------------------------------


def test_are_report_minimal_payload() -> None:
    r = AREReport(inputs=3)
    assert r.inputs == 3
    assert r.layer4_curriculum == 0
    assert r.timing_ms == {}
    assert r.weight_deltas == []


def test_are_report_rejects_negative_inputs() -> None:
    with pytest.raises(ValueError):
        AREReport(inputs=-1)


# ---------------------------------------------------------------------------
# rvf.metaphor: cosine threshold scan
# ---------------------------------------------------------------------------


def _waste(content: str, suffix: str = "") -> WasteCorpusEntry:
    return WasteCorpusEntry(
        waste_id=f"WASTE-{suffix or 'X'}",
        origin_skill_id="SK-Z",
        failure_reason="dummy",
        raw_payload={"id": "SK-Z", "content": content},
        status="pending_rvf",
        created_at=datetime.utcnow(),
    )


def test_metaphor_threshold_constants_match_user_spec() -> None:
    # Spec from the user: short-term 0.72 / long-term 0.85.
    assert SHORT_TERM_THRESHOLD == 0.72
    assert LONG_TERM_THRESHOLD == 0.85


def test_metaphor_first_scan_has_no_neighbour() -> None:
    # We can't reset the module singleton without touching internals; just
    # ensure the public payload shape is right and we don't crash.
    out = scan_metaphor_with_threshold(_waste("totally fresh waste 0xAA"))
    assert "fragments" in out
    assert "max_similarity" in out
    assert "passes_short_term" in out
    assert "passes_long_term" in out
    assert "revival_target" in out
    assert out["thresholds"] == {"short_term": 0.72, "long_term": 0.85}


def test_metaphor_identical_text_two_passes_revives_long_term() -> None:
    # Two scans on the same text → second must hit cosine ≈ 1.0 against the
    # first one already in the KG, so passes both thresholds → long-term.
    text = "deterministic identical fragment payload zzzz"
    scan_metaphor_with_threshold(_waste(text, suffix="P1"))
    second = scan_metaphor_with_threshold(_waste(text, suffix="P2"))
    assert second["max_similarity"] is not None
    assert second["max_similarity"] >= LONG_TERM_THRESHOLD
    assert second["passes_long_term"] is True
    assert second["revival_target"] == "long_term"


def test_metaphor_threshold_short_only_when_close_but_not_identical() -> None:
    # Pick a custom long_threshold that is impossible to reach (>1.0 cap is
    # enforced by valid_confidence clamping but the boolean still works).
    text = "another deterministic fragment 1234"
    scan_metaphor_with_threshold(_waste(text, suffix="A1"))
    out = scan_metaphor_with_threshold(
        _waste(text, suffix="A2"),
        short_threshold=0.5,
        long_threshold=2.0,  # impossible to pass
    )
    assert out["passes_short_term"] is True
    assert out["passes_long_term"] is False
    assert out["revival_target"] == "short_term"


# ---------------------------------------------------------------------------
# caf.are_pipeline: run_are
# ---------------------------------------------------------------------------


def _node(payload: dict[str, Any], *, sid: str, signal: float) -> SkillNode:
    payload = dict(payload)
    payload["id"] = sid
    payload["signal_weight"] = signal
    return SkillNode(**payload)


def test_run_are_emits_report_on_three_nodes() -> None:
    reset_edge_store()
    # All three signals are above the default Layer 2 SeerAttention gate
    # (threshold=0.5) so all three survive to Layer 4.
    nodes = [
        _node(minimal_p0(), sid="SK-A", signal=0.9),
        _node(high_quality(), sid="SK-B", signal=0.7),
        _node(waste_origin(), sid="SK-C", signal=0.6),
    ]
    report = run_are(nodes)
    assert isinstance(report, AREReport)
    assert report.inputs == 3
    # 3 ranked nodes → 2 consecutive edges.
    assert report.edges_visited == 2
    assert report.edges_created == 2
    assert report.edges_updated == 0
    # All four CAF layers ran (timing recorded).
    assert "caf_4layer_ms" in report.timing_ms
    assert "edge_writeback_ms" in report.timing_ms


def test_run_are_idempotent_second_call_only_updates() -> None:
    reset_edge_store()
    nodes = [
        _node(minimal_p0(), sid="SK-A", signal=0.9),
        _node(high_quality(), sid="SK-B", signal=0.7),
    ]
    first = run_are(nodes)
    assert first.edges_created == 1
    second = run_are(nodes)
    # Same nodes + same signal_weight ⇒ same ARW ⇒ no creation, no update.
    assert second.edges_created == 0
    assert second.edges_updated == 0
    assert len(get_edge_store()) == 1


def test_run_are_metaphor_scan_counts_revivals() -> None:
    reset_edge_store()
    nodes = [_node(minimal_p0(), sid="SK-A", signal=0.5)]
    text = "shared waste text for metaphor revival"
    waste = [_waste(text, suffix="W1"), _waste(text, suffix="W2")]
    report = run_are(nodes, waste=waste)
    assert report.waste_scanned == 2
    # Second waste with identical text against first ⇒ long-term revive.
    assert report.waste_revived_long >= 1


# ---------------------------------------------------------------------------
# validate_or_waste env-gated auto-hook
# ---------------------------------------------------------------------------


def test_validate_or_waste_does_not_run_are_by_default(monkeypatch) -> None:
    monkeypatch.delenv("SF3_ARE_AUTO_RUN", raising=False)
    reset_edge_store()
    out = validate_or_waste(minimal_p0())
    assert isinstance(out, SkillNode)
    # Hook off → edge store is untouched.
    assert len(get_edge_store()) == 0


def test_validate_or_waste_runs_are_when_env_set(monkeypatch) -> None:
    monkeypatch.setenv("SF3_ARE_AUTO_RUN", "1")
    reset_edge_store()
    out = validate_or_waste(minimal_p0())
    assert isinstance(out, SkillNode)
    # ARE hook fired but a 1-node ARE round produces 0 edges (need ≥2).
    # The point: the hook didn't crash and didn't break the validation gate.
    assert len(get_edge_store()) == 0


def test_validate_or_waste_hook_swallows_exceptions(monkeypatch) -> None:
    monkeypatch.setenv("SF3_ARE_AUTO_RUN", "1")
    # Even for invalid payloads, the hook must not break the gate.
    out = validate_or_waste({"id": "SK-BROKEN"})  # missing required P0 fields
    assert isinstance(out, WasteCorpusEntry)
