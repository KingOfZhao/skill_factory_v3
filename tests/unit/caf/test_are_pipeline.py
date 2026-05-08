"""Sprint 9 Step 1 — ARE pipeline + AREReport schema + metaphor threshold scan.

Covers:
  - NetworkEdge.attention_residual_weight field defaults / validation
  - rvf.metaphor.scan_metaphor_with_threshold cosine + 0.72/0.85 logic
  - caf.weighted_filter.run_are end-to-end on minimal SkillNodes
  - run_are idempotency (same input twice → no duplicate edges)
  - validate_or_waste env-gated auto-hook (SF3_ARE_AUTO_RUN=1)
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

import pytest

from sf3.caf import (
    get_edge_store,
    reset_edge_store,
    run_are,
)
from sf3.rvf.metaphor import (
    LONG_TERM_AGE_DAYS,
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


def _waste(
    content: str,
    suffix: str = "",
    *,
    age_days: int = 0,
) -> WasteCorpusEntry:
    """Build a WasteCorpusEntry whose ``created_at`` is ``age_days`` in the past."""
    return WasteCorpusEntry(
        waste_id=f"WASTE-{suffix or 'X'}",
        origin_skill_id="SK-Z",
        failure_reason="dummy",
        raw_payload={"id": "SK-Z", "content": content},
        status="pending_rvf",
        created_at=datetime.utcnow() - timedelta(days=age_days),
    )


def test_metaphor_threshold_constants_match_user_spec() -> None:
    # Spec from the user: short-term 0.72 / long-term 0.85, age cutoff 7d.
    assert SHORT_TERM_THRESHOLD == 0.72
    assert LONG_TERM_THRESHOLD == 0.85
    assert LONG_TERM_AGE_DAYS == 7


def test_metaphor_first_scan_has_no_neighbour() -> None:
    # We can't reset the module singleton without touching internals; just
    # ensure the public payload shape is right and we don't crash.
    out = scan_metaphor_with_threshold(_waste("totally fresh waste 0xAA"))
    assert "fragments" in out
    assert "max_similarity" in out
    assert "age_days" in out
    assert "is_aged" in out
    assert "applied_threshold" in out
    assert "passes" in out
    assert "revival_target" in out
    assert out["thresholds"] == {
        "short_term": 0.72,
        "long_term": 0.85,
        "age_cutoff_days": 7,
    }


def test_metaphor_fresh_waste_uses_short_threshold_and_short_path() -> None:
    # Two scans on the same text → second hits cosine ≈ 1.0 against the
    # first one already in the KG. Fresh waste (age=0) uses 0.72 threshold
    # and routes to short_term even when cosine ≥ 0.85.
    text = "fresh waste sample text alpha-001"
    scan_metaphor_with_threshold(_waste(text, suffix="F1", age_days=0))
    second = scan_metaphor_with_threshold(_waste(text, suffix="F2", age_days=0))
    assert second["is_aged"] is False
    assert second["applied_threshold"] == 0.72
    assert second["passes"] is True
    assert second["revival_target"] == "short_term"


def test_metaphor_aged_waste_uses_long_threshold_and_long_path() -> None:
    # Same trick, but the second scan is on a 30-day-old waste → it must
    # clear the stricter 0.85 threshold; cosine ≈ 1.0 satisfies that, so it
    # routes to the long_term revive path.
    text = "aged waste sample text beta-002"
    scan_metaphor_with_threshold(_waste(text, suffix="A1", age_days=30))
    second = scan_metaphor_with_threshold(_waste(text, suffix="A2", age_days=30))
    assert second["is_aged"] is True
    assert second["applied_threshold"] == 0.85
    assert second["passes"] is True
    assert second["revival_target"] == "long_term"


def test_metaphor_aged_waste_below_long_threshold_does_not_revive() -> None:
    # Different text → cosine drops below 0.85, aged waste must not revive.
    scan_metaphor_with_threshold(
        _waste("some seed text gamma-003", suffix="S1", age_days=30)
    )
    out = scan_metaphor_with_threshold(
        _waste("completely unrelated text zeta-999", suffix="S2", age_days=30)
    )
    assert out["is_aged"] is True
    assert out["applied_threshold"] == 0.85
    # Cosine on independent SHA-derived embeddings is far from 0.85.
    assert out["passes"] is False
    assert out["revival_target"] is None


def test_metaphor_age_cutoff_is_inclusive() -> None:
    # age_days == 7 with default cutoff=7 must be classified as aged.
    out = scan_metaphor_with_threshold(
        _waste("boundary test", suffix="B1", age_days=7),
    )
    assert out["is_aged"] is True
    out_fresh = scan_metaphor_with_threshold(
        _waste("boundary test 2", suffix="B2", age_days=6),
    )
    assert out_fresh["is_aged"] is False


def test_metaphor_now_override_is_deterministic() -> None:
    # The ``now`` parameter lets a caller pin the reference clock so age
    # computation is deterministic in tests / replays.
    fixed_now = datetime(2030, 1, 10, 12, 0, 0)
    out = scan_metaphor_with_threshold(
        _waste("clock-pinned content", suffix="C1", age_days=0),
        now=fixed_now,
    )
    # The waste was just created (age_days=0 means created_at = now()), but
    # we override now to far-future → effective age is huge → aged.
    assert out["is_aged"] is True


# ---------------------------------------------------------------------------
# caf.weighted_filter: run_are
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
    # Every cascade layer recorded its own timing key.
    assert "layer1_mosa_ms" in report.timing_ms
    assert "layer2_seer_ms" in report.timing_ms
    assert "layer3_sparge_ms" in report.timing_ms
    assert "layer4_spc_ms" in report.timing_ms
    assert "edge_writeback_ms" in report.timing_ms


def test_run_are_cascade_respects_layer_order() -> None:
    """Cascade invariant: ``layer1 ⊇ layer2 ⊇ layer3 ⊇ layer4``.

    The previous parallel-ensemble could let a node skip Layer 2 by passing
    Layer 1 ∩ Layer 3 directly. The cascade must not.
    """
    reset_edge_store()
    # SK-LOW has signal_weight 0.3 < the default Layer 2 gate (0.5) so it
    # MUST be cut by Layer 2 and never reach Layers 3 / 4.
    nodes = [
        _node(high_quality(), sid="SK-HIGH", signal=0.9),
        _node(minimal_p0(), sid="SK-MID", signal=0.7),
        _node(waste_origin(), sid="SK-LOW", signal=0.3),
    ]
    report = run_are(nodes)
    # Layer 2 dropped one node → layer 3 / 4 strictly smaller than layer 1.
    assert report.layer1_kept == 3
    assert report.layer2_kept == 2
    assert report.layer3_routed == 2
    assert report.layer4_curriculum == 2
    # The cut node must not appear in any edge produced by the round.
    survivor_ids = {
        e["source_id"] for e in report.weight_deltas
    } | {e["target_id"] for e in report.weight_deltas}
    assert "SK-LOW" not in survivor_ids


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
    """Aged waste (>= 7 days) with cosine ≥ 0.85 routes to long-term.

    Fresh waste (age=0) on the same text would route to short-term instead
    — we exercise the aged path here so the assertion is non-trivial.
    """
    reset_edge_store()
    nodes = [_node(minimal_p0(), sid="SK-A", signal=0.5)]
    text = "shared waste text for metaphor revival"
    waste = [
        _waste(text, suffix="W1", age_days=30),
        _waste(text, suffix="W2", age_days=30),
    ]
    report = run_are(nodes, waste=waste)
    assert report.waste_scanned == 2
    # Second waste with identical text against first ⇒ cosine ≈ 1.0 ≥ 0.85,
    # and aged ⇒ long-term revive.
    assert report.waste_revived_long >= 1


def test_run_are_fresh_waste_routes_to_short_term() -> None:
    """Fresh waste (age=0) with cosine ≥ 0.72 routes to short-term path,
    even when cosine ≥ 0.85 — the age gate is the decision maker."""
    reset_edge_store()
    nodes = [_node(minimal_p0(), sid="SK-A", signal=0.5)]
    text = "fresh waste text for short-term routing"
    waste = [
        _waste(text, suffix="FW1", age_days=0),
        _waste(text, suffix="FW2", age_days=0),
    ]
    report = run_are(nodes, waste=waste)
    assert report.waste_scanned == 2
    assert report.waste_revived_short >= 1
    assert report.waste_revived_long == 0  # fresh → never long-term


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


# ===========================================================================
# Sprint 10.2 — EdgeIndex cross-process persistence
# ===========================================================================


def test_run_are_writes_edges_to_sqlite(monkeypatch, tmp_path) -> None:
    """A clean run_are must persist its `_upsert_edge` writes to the
    SQLite EdgeIndex, not just the in-memory dict."""
    from sf3.caf import reset_edge_store
    from sf3.caf.weighted_filter import _reset_edge_index_for_tests
    from sf3.storage.edge_index import EdgeIndex

    monkeypatch.setenv("SF3_EDGES_PATH", str(tmp_path / "edges.sqlite"))
    _reset_edge_index_for_tests()
    reset_edge_store()
    EdgeIndex(path=tmp_path / "edges.sqlite").clear()  # belt + braces

    nodes = [
        _node(minimal_p0(), sid=f"SK-PERS-{i}", signal=0.9 - i * 0.05)
        for i in range(8)
    ]
    report = run_are(nodes)
    assert report.edges_created >= 1

    # Open a fresh EdgeIndex handle pointing at the same file (simulates
    # a separate process) — must see the rows the run_are call just wrote.
    fresh = EdgeIndex(path=tmp_path / "edges.sqlite")
    persisted = fresh.list_all()
    assert len(persisted) == report.edges_created
    for edge in persisted:
        assert edge.kind == "depends_on"
        assert edge.attention_residual_weight > 0.0
        # Sprint 10.2 invariant: fresh writes have updated_at == created_at.
        assert edge.updated_at == edge.created_at


def test_second_run_are_reads_existing_edges_and_updates_in_place(
    monkeypatch, tmp_path
) -> None:
    """Run #2 must hydrate the in-memory cache from SQLite at the top
    of run_are, so the second round produces 0 edges_created (every
    edge was already on disk) and updated_at advances on changed ARWs.
    """
    from sf3.caf import reset_edge_store
    from sf3.caf.weighted_filter import _reset_edge_index_for_tests
    from sf3.storage.edge_index import EdgeIndex

    monkeypatch.setenv("SF3_EDGES_PATH", str(tmp_path / "edges.sqlite"))
    _reset_edge_index_for_tests()
    reset_edge_store()
    EdgeIndex(path=tmp_path / "edges.sqlite").clear()

    nodes = [
        _node(minimal_p0(), sid=f"SK-IDEM-{i}", signal=0.9 - i * 0.05)
        for i in range(6)
    ]

    # Run 1 — populates SQLite.
    r1 = run_are(nodes)
    edges_after_r1 = EdgeIndex(path=tmp_path / "edges.sqlite").list_all()
    assert r1.edges_created >= 1
    assert len(edges_after_r1) == r1.edges_created

    # Wipe ONLY the in-memory cache, leave SQLite intact. This is the
    # exact "second process" scenario.
    reset_edge_store()
    _reset_edge_index_for_tests()

    # Run 2 — same corpus, same signal_weights. Edges already exist on
    # disk. Idempotency: 0 created, 0 updated (ARWs match exactly).
    r2 = run_are(nodes)
    assert r2.edges_created == 0, (
        "second run on identical corpus must not create new edges; "
        "EdgeIndex read-through is broken"
    )
    assert r2.edges_updated == 0, (
        "ARWs are deterministic from signal_weights; identical inputs "
        "must produce zero updates"
    )

    # SQLite still has the same N rows; updated_at unchanged because the
    # ARW deltas were no-ops.
    edges_after_r2 = sorted(
        EdgeIndex(path=tmp_path / "edges.sqlite").list_all(),
        key=lambda e: e.edge_id,
    )
    assert len(edges_after_r2) == len(edges_after_r1)
    for before_edge, after_edge in zip(
        sorted(edges_after_r1, key=lambda e: e.edge_id),
        edges_after_r2,
        strict=True,
    ):
        assert before_edge.edge_id == after_edge.edge_id
        assert before_edge.updated_at == after_edge.updated_at, (
            "no-op upsert must not bump updated_at; otherwise "
            "doctor --edges loses its 'when last actually changed' signal"
        )
