"""Sprint 9 Step 3 — LifecycleOrchestrator.reflect outer loop.

These tests cover the four behavioural axes of `reflect`:

1. **Shallow path** — only `verify` runs; optimize and ARE are skipped.
2. **Deep + ARE happy path** — verify → optimize(deep) → ARE round; the
   AREReport is embedded; rollback does not fire when the score holds.
3. **Rollback** — when the post-pipeline score regresses, the SkillNode
   is restored from the pre-pipeline JSON snapshot and the report
   records ``rollback_triggered=True``.
4. **deep_llm transient env** — the orchestrator sets
   ``SF3_LLM_REWRITE=1`` for the duration of the call and restores the
   prior value, regardless of how the call exited.
"""

from __future__ import annotations

import json
import os
from typing import Any

import pytest

from sf3.factory import LifecycleOrchestrator
from sf3.schema import ReflectReport, SkillNode
from tests.fixtures.mini_skill_nodes import minimal_p0


def _node(**over: Any) -> SkillNode:
    p = minimal_p0()
    p.update(over)
    return SkillNode(**p)


# ---------------------------------------------------------------------------
# 1. Shallow path
# ---------------------------------------------------------------------------


def test_reflect_shallow_runs_only_verify(monkeypatch: pytest.MonkeyPatch) -> None:
    """`shallow=True` short-circuits optimize and ARE entirely.

    We mock both heavy stages and assert they are never called.
    """
    n = _node()

    def _fail_optimize(*_a, **_kw):
        raise AssertionError("optimize must NOT run when shallow=True")

    def _fail_run_are(*_a, **_kw):
        raise AssertionError("run_are must NOT run when shallow=True")

    monkeypatch.setattr(LifecycleOrchestrator, "optimize", _fail_optimize)
    monkeypatch.setattr("sf3.caf.are_pipeline.run_are", _fail_run_are)

    report = LifecycleOrchestrator().reflect(n, shallow=True)
    assert isinstance(report, ReflectReport)
    assert report.shallow is True
    assert report.are_ran is False
    assert report.optimize_iterations == 0
    assert report.optimize_patches == []
    assert report.are_report is None
    assert report.rollback_triggered is False


# ---------------------------------------------------------------------------
# 2. Deep + ARE happy path
# ---------------------------------------------------------------------------


def test_reflect_deep_with_are_embeds_are_report(monkeypatch: pytest.MonkeyPatch) -> None:
    """Default `reflect` runs verify + optimize(deep) + ARE; the AREReport
    must be attached to the ReflectReport on a non-regression round."""
    n = _node()

    report = LifecycleOrchestrator().reflect(n, run_are=True)
    assert isinstance(report, ReflectReport)
    assert report.shallow is False
    assert report.are_ran is True
    assert report.are_report is not None
    # Single-node corpus: target must have made it through Layer 1 at least.
    assert report.are_report.inputs >= 1
    assert report.rollback_triggered is False
    # Convenience denormalisations: single-node corpus → 0 edges (need ≥2
    # ranked survivors to form a depends_on chain). deep_llm not requested → 0 R9.
    assert report.are_edges_written == 0
    assert report.r9_applied == 0
    # And these match the embedded AREReport.
    assert report.are_edges_written == (
        report.are_report.edges_created + report.are_report.edges_updated
    )


def test_reflect_deep_no_are_skips_are_round(monkeypatch: pytest.MonkeyPatch) -> None:
    """`run_are=False` keeps optimize but skips the ARE stage."""
    n = _node()

    def _fail_run_are(*_a, **_kw):
        raise AssertionError("run_are must NOT run when run_are=False")

    monkeypatch.setattr("sf3.caf.are_pipeline.run_are", _fail_run_are)

    report = LifecycleOrchestrator().reflect(n, run_are=False)
    assert report.are_ran is False
    assert report.are_report is None
    assert report.shallow is False


# ---------------------------------------------------------------------------
# 3. Rollback safety net
# ---------------------------------------------------------------------------


def test_reflect_rolls_back_on_score_regression(monkeypatch: pytest.MonkeyPatch) -> None:
    """If the final verify reports a strictly lower score than the baseline,
    the orchestrator restores the SkillNode from snapshot and flags it.

    `validate_causality` is `from`-imported into both `lifecycle.py` AND
    `content_optimizer.py`, so we patch each consumer binding directly —
    patching the source module would leave the local aliases unchanged.
    """
    n = _node()
    n.validation_score = 0.9
    pre_snapshot = n.model_dump_json()

    def forced(_payload: dict) -> dict:
        return {"score": 0.1, "conflict_free": False, "log": "forced regression"}

    monkeypatch.setattr("sf3.factory.lifecycle.validate_causality", forced)
    monkeypatch.setattr("sf3.factory.content_optimizer.validate_causality", forced)

    # Skip the ARE round so we isolate the verify→optimize→verify path.
    report = LifecycleOrchestrator().reflect(n, run_are=False)

    assert report.rollback_triggered is True
    assert report.rollback_reason
    # Snapshot restoration: validation_score must NOT have changed from
    # the pre-pipeline baseline.
    assert n.validation_score == pytest.approx(0.9)
    assert n.model_dump_json() == pre_snapshot
    # And the report mirrors the rolled-back score.
    assert report.before_validation_score == pytest.approx(0.9)
    assert report.after_validation_score == pytest.approx(0.9)


# ---------------------------------------------------------------------------
# 4. deep_llm env override is transient
# ---------------------------------------------------------------------------


def test_reflect_deep_llm_sets_and_restores_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """`deep_llm=True` must set SF3_LLM_REWRITE=1 *during* the optimize call
    and restore the prior value no matter how the call exits."""
    monkeypatch.delenv("SF3_LLM_REWRITE", raising=False)
    seen_env: list[str | None] = []

    real_optimize = LifecycleOrchestrator.optimize

    def _spy_optimize(self, node, *, deep=False):
        seen_env.append(os.environ.get("SF3_LLM_REWRITE"))
        return real_optimize(self, node, deep=deep)

    monkeypatch.setattr(LifecycleOrchestrator, "optimize", _spy_optimize)

    n = _node()
    LifecycleOrchestrator().reflect(n, deep_llm=True, run_are=False)

    assert seen_env == ["1"], (
        f"during optimize, SF3_LLM_REWRITE should be '1', saw {seen_env}"
    )
    # Restored after reflect returns.
    assert os.environ.get("SF3_LLM_REWRITE") is None


def test_reflect_deep_llm_restores_pre_existing_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """If SF3_LLM_REWRITE was already set, reflect must restore that exact
    value — not unconditionally clear it."""
    monkeypatch.setenv("SF3_LLM_REWRITE", "yes")
    n = _node()
    LifecycleOrchestrator().reflect(n, deep_llm=True, run_are=False)
    assert os.environ.get("SF3_LLM_REWRITE") == "yes"


# ---------------------------------------------------------------------------
# 5. ReflectReport JSON round-trip
# ---------------------------------------------------------------------------


def test_reflect_report_is_json_serialisable() -> None:
    """The ReflectReport must round-trip through JSON unchanged so it can
    be persisted to analysis_runs/reflect_reports/ without surprise."""
    n = _node()
    report = LifecycleOrchestrator().reflect(n, run_are=False)
    raw = report.model_dump_json()
    parsed = json.loads(raw)
    assert parsed["skill_id"] == n.id
    assert parsed["shallow"] is False
    assert "before_validation_score" in parsed
    assert "after_validation_score" in parsed
    assert "rollback_triggered" in parsed
    assert "reflect_duration_ms" in parsed
    assert parsed["reflect_duration_ms"] >= 0.0
    # And re-build into the model.
    rebuilt = ReflectReport.model_validate_json(raw)
    assert rebuilt.skill_id == report.skill_id
    assert rebuilt.rollback_triggered == report.rollback_triggered


# ===========================================================================
# Sprint 9 Step 3.5 — `sf3 skill reflect --all` (reflect_batch)
# ===========================================================================


def _multi_corpus(count: int) -> list[SkillNode]:
    """Build ``count`` SkillNodes with distinct ids + signal_weights."""
    out: list[SkillNode] = []
    for i in range(count):
        p = minimal_p0()
        p["id"] = f"SK-FIX-MULTI-{i:02d}"
        p["signal_weight"] = 0.9 - i * 0.05  # 0.9, 0.85, 0.8, ...
        out.append(SkillNode(**p))
    return out


def test_reflect_batch_happy_path_reports_and_aggregates() -> None:
    """`reflect_batch` returns one ReflectReport per node + correct aggregates."""
    nodes = _multi_corpus(3)
    summary = LifecycleOrchestrator().reflect_batch(nodes, run_are=True)

    assert summary["node_count"] == 3
    assert len(summary["reports"]) == 3
    # Reports are ordered by signal_weight DESC (which equals input order here).
    assert [r["skill_id"] for r in summary["reports"]] == [
        "SK-FIX-MULTI-00",
        "SK-FIX-MULTI-01",
        "SK-FIX-MULTI-02",
    ]
    assert summary["ordering"] == "signal_desc"
    assert summary["are_corpus_size"] == 3
    # Default order is signal_desc, and the synthesised corpus is already
    # DESC by signal_weight, so the first report is the strongest node.
    # Aggregates reach into the per-node ReflectReport totals.
    assert summary["aggregates"]["delta_score_total"] == pytest.approx(
        sum(r["after_validation_score"] - r["before_validation_score"]
            for r in summary["reports"]),
        rel=1e-6,
    )
    assert summary["aggregates"]["rollback_total"] == sum(
        1 for r in summary["reports"] if r["rollback_triggered"]
    )
    # Wall-clock fields populated.
    assert summary["total_duration_ms"] >= 0.0
    for r in summary["reports"]:
        assert r["reflect_duration_ms"] >= 0.0
    # Errors list defaults empty on the happy path.
    assert summary["errors"] == []


def test_reflect_batch_limit_caps_corpus_size() -> None:
    """`--limit N` truncates after the signal_weight DESC sort."""
    nodes = _multi_corpus(5)
    summary = LifecycleOrchestrator().reflect_batch(
        nodes, run_are=False, limit=2
    )
    assert summary["limit"] == 2
    assert summary["node_count"] == 2
    assert summary["are_corpus_size"] == 2
    # The two highest signal_weight nodes win (0.9 and 0.85).
    assert [r["skill_id"] for r in summary["reports"]] == [
        "SK-FIX-MULTI-00",
        "SK-FIX-MULTI-01",
    ]


def test_reflect_batch_signal_asc_picks_weakest_signal() -> None:
    """`order='signal_asc'` + `limit=2` picks the two weakest by signal_weight."""
    nodes = _multi_corpus(5)  # signal_weights 0.90, 0.85, 0.80, 0.75, 0.70
    summary = LifecycleOrchestrator().reflect_batch(
        nodes, run_are=False, limit=2, order="signal_asc"
    )
    assert summary["ordering"] == "signal_asc"
    assert summary["node_count"] == 2
    # Weakest two: signal_weight 0.70 (MULTI-04) then 0.75 (MULTI-03).
    assert [r["skill_id"] for r in summary["reports"]] == [
        "SK-FIX-MULTI-04",
        "SK-FIX-MULTI-03",
    ]


def test_reflect_batch_score_asc_picks_weakest_score() -> None:
    """`order='score_asc'` sorts by validation_score, not signal_weight."""
    nodes = _multi_corpus(4)
    # Rewrite validation_scores so the ASC-by-score order differs from
    # the ASC-by-signal_weight order.
    #   node  signal_weight  validation_score
    #   00    0.90           0.80  ← weakest score
    #   01    0.85           0.99
    #   02    0.80           0.90
    #   03    0.75           0.95
    nodes[0].validation_score = 0.80
    nodes[1].validation_score = 0.99
    nodes[2].validation_score = 0.90
    nodes[3].validation_score = 0.95

    summary = LifecycleOrchestrator().reflect_batch(
        nodes, run_are=False, limit=2, order="score_asc"
    )
    assert summary["ordering"] == "score_asc"
    # score_asc: 0.80, 0.90 → MULTI-00, MULTI-02
    assert [r["skill_id"] for r in summary["reports"]] == [
        "SK-FIX-MULTI-00",
        "SK-FIX-MULTI-02",
    ]


def test_reflect_batch_legacy_order_aliases_resolve() -> None:
    """`order='asc'` / `'desc'` remain accepted and surface as canonical."""
    nodes = _multi_corpus(3)
    s_asc = LifecycleOrchestrator().reflect_batch(
        nodes, run_are=False, order="asc"
    )
    assert s_asc["ordering"] == "signal_asc"
    s_desc = LifecycleOrchestrator().reflect_batch(
        nodes, run_are=False, order="desc"
    )
    assert s_desc["ordering"] == "signal_desc"


def test_reflect_batch_rejects_invalid_order() -> None:
    """Anything outside the allow-list is a hard error at the orchestrator."""
    with pytest.raises(ValueError, match="order must be"):
        LifecycleOrchestrator().reflect_batch(
            _multi_corpus(2), run_are=False, order="random"
        )


def test_reflect_batch_continue_on_error_swallows(monkeypatch: pytest.MonkeyPatch) -> None:
    """When `continue_on_error=True` (default), a failing node is recorded
    in `errors` but the batch keeps going."""
    nodes = _multi_corpus(3)

    real_reflect = LifecycleOrchestrator.reflect

    def _maybe_fail(self, node, **kwargs):
        if node.id == "SK-FIX-MULTI-01":
            raise RuntimeError("boom on the second node")
        return real_reflect(self, node, **kwargs)

    monkeypatch.setattr(LifecycleOrchestrator, "reflect", _maybe_fail)

    summary = LifecycleOrchestrator().reflect_batch(nodes, run_are=False)
    assert summary["node_count"] == 2  # only successful reports
    assert {r["skill_id"] for r in summary["reports"]} == {
        "SK-FIX-MULTI-00",
        "SK-FIX-MULTI-02",
    }
    assert len(summary["errors"]) == 1
    assert summary["errors"][0] == {
        "skill_id": "SK-FIX-MULTI-01",
        "exception_type": "RuntimeError",
        "exception": "boom on the second node",
    }


def test_reflect_batch_fail_fast_re_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    """`continue_on_error=False` re-raises the first per-node exception."""
    nodes = _multi_corpus(3)
    real_reflect = LifecycleOrchestrator.reflect

    def _always_fail(self, node, **kwargs):
        if node.id == "SK-FIX-MULTI-01":
            raise RuntimeError("boom")
        return real_reflect(self, node, **kwargs)

    monkeypatch.setattr(LifecycleOrchestrator, "reflect", _always_fail)
    with pytest.raises(RuntimeError, match="boom"):
        LifecycleOrchestrator().reflect_batch(
            nodes, run_are=False, continue_on_error=False
        )


def test_render_summary_md_contains_duration_and_caveat() -> None:
    """The markdown digest must include the duration column + the
    ARE-corpus-snapshot caveat the user explicitly requested."""
    from sf3.factory.reflect_summary import render_summary_md

    nodes = _multi_corpus(2)
    summary = LifecycleOrchestrator().reflect_batch(nodes, run_are=False)
    md = render_summary_md(summary)

    # Header + table column.
    assert "duration (ms)" in md, md
    # User-requested explicit caveat about the snapshot semantics.
    assert "batch-start snapshot" in md, md
    # Aggregates section + every per-node row.
    assert "Aggregates" in md
    for r in summary["reports"]:
        assert r["skill_id"] in md


# ---------------------------------------------------------------------------
# Sprint 10.1 — R9 timing section (per-rule total / avg / max)
# ---------------------------------------------------------------------------


def _summary_with(reports: list[dict]) -> dict:
    """Build the minimal summary shape `render_summary_md` consumes."""
    return {
        "batch_id": "test-batch",
        "started_at": "2026-05-08T00:00:00",
        "finished_at": "2026-05-08T00:00:01",
        "total_duration_ms": 1000.0,
        "node_count": len(reports),
        "shallow": False,
        "deep_llm": True,
        "run_are": False,
        "limit": None,
        "ordering": "signal_desc",
        "are_corpus_size": len(reports),
        "reports": reports,
        "errors": [],
        "aggregates": {
            "delta_score_total": 0.0,
            "rollback_total": 0,
            "r9_applied_total": sum(
                len([p for p in r.get("optimize_patches", []) if p["rule"].startswith("R9_")])
                for r in reports
            ),
            "are_edges_written_total": 0,
        },
    }


def test_render_summary_md_includes_r9_timing_when_patches_present() -> None:
    """A summary with R9 patches must surface the per-rule timing table."""
    from sf3.factory.reflect_summary import render_summary_md

    reports = [
        {
            "skill_id": "SK-A",
            "before_validation_score": 0.80,
            "after_validation_score": 0.81,
            "delta_score": 0.01,
            "rollback_triggered": False,
            "are_edges_written": 0,
            "r9_applied": 1,
            "reflect_duration_ms": 12_345.0,
            "optimize_patches": [
                {
                    "rule": "R9_llm_rewrite_content",
                    "field": "content",
                    "delta_score": 0.0,
                    "duration_ms": 1234.5,
                },
                {
                    "rule": "R9_llm_rewrite_pre_post",
                    "field": "symbolic_logic",
                    "delta_score": 0.01,
                    "duration_ms": 800.0,
                },
            ],
        },
        {
            "skill_id": "SK-B",
            "before_validation_score": 0.85,
            "after_validation_score": 0.85,
            "delta_score": 0.0,
            "rollback_triggered": False,
            "are_edges_written": 0,
            "r9_applied": 1,
            "reflect_duration_ms": 7_000.0,
            "optimize_patches": [
                {
                    "rule": "R9_llm_rewrite_content",
                    "field": "content",
                    "delta_score": 0.0,
                    "duration_ms": 1500.0,
                },
            ],
        },
    ]

    md = render_summary_md(_summary_with(reports))

    assert "## R9 timing" in md, md
    # Header is right.
    assert "| rule | calls | total (ms) | avg (ms) | max (ms) |" in md
    # Two rules → two body rows.
    assert "`R9_llm_rewrite_content`" in md
    assert "`R9_llm_rewrite_pre_post`" in md
    # content rule has 2 calls (1234.5 + 1500 = 2734.5; avg = 1367.2; max = 1500.0)
    assert "| `R9_llm_rewrite_content` | 2 | 2734.5 | 1367.2 | 1500.0 |" in md
    # pre_post rule has 1 call (800.0 / 800.0 / 800.0)
    assert "| `R9_llm_rewrite_pre_post` | 1 | 800.0 | 800.0 | 800.0 |" in md


def test_reflect_report_optimize_patches_always_carry_duration_ms_key() -> None:
    """Sprint 10.1 regression: lifecycle.py used to build optimize_patches
    dicts without the duration_ms field, which made the R9 timing section
    in summary.md silently fall back to 0.0 ms (the dict.get default).
    Every entry must now carry the key.
    """
    nodes = _multi_corpus(2)
    summary = LifecycleOrchestrator().reflect_batch(nodes, run_are=False)
    for r in summary["reports"]:
        for p in r["optimize_patches"]:
            assert "duration_ms" in p, (
                f"optimize_patches entry missing duration_ms: {p}"
            )


def test_render_summary_md_omits_r9_timing_when_no_r9_patches() -> None:
    """A summary with only R1-R8 patches must NOT add the R9 timing section."""
    from sf3.factory.reflect_summary import render_summary_md

    reports = [
        {
            "skill_id": "SK-X",
            "before_validation_score": 0.80,
            "after_validation_score": 0.81,
            "delta_score": 0.01,
            "rollback_triggered": False,
            "are_edges_written": 0,
            "r9_applied": 0,
            "reflect_duration_ms": 10.0,
            "optimize_patches": [
                {
                    "rule": "R4_dedupe_keywords",
                    "field": "trigger_keywords",
                    "delta_score": 0.0,
                    "duration_ms": 0.0,
                },
            ],
        },
    ]

    md = render_summary_md(_summary_with(reports))
    assert "## R9 timing" not in md, md


# ===========================================================================
# Sprint 11.1 — DAG-aware reflect ordering
# ===========================================================================


def _seed_edge(
    *,
    source: str,
    target: str,
    edge_id: str | None = None,
) -> None:
    """Insert a depends_on edge into the (sandboxed) live EdgeIndex.

    Conftest redirects SF3_EDGES_PATH to a session-scoped tmp file and
    wipes the table before every test, so this call is safe in
    isolation.
    """
    from datetime import datetime as _dt

    from sf3.schema.network_edge import NetworkEdge
    from sf3.storage.edge_index import EdgeIndex

    EdgeIndex().upsert(
        NetworkEdge(
            edge_id=edge_id or f"E-{source}-{target}",
            source_id=source,
            target_id=target,
            kind="depends_on",
            weight=1.0,
            attention_residual_weight=0.5,
            created_at=_dt.utcnow(),
        )
    )


def test_reflect_batch_topo_asc_orders_upstream_first() -> None:
    """5-node linear chain SK-...-00 → 01 → 02 → 03 → 04 (each depends_on
    the next). Upstream-first: 04 → 03 → 02 → 01 → 00."""
    nodes = _multi_corpus(5)
    for i in range(4):
        _seed_edge(
            source=f"SK-FIX-MULTI-{i:02d}",
            target=f"SK-FIX-MULTI-{i + 1:02d}",
        )

    summary = LifecycleOrchestrator().reflect_batch(
        nodes, run_are=False, order="topo_asc"
    )
    assert summary["ordering"] == "topo_asc"
    assert summary["ordering_source"] == "topo_asc", summary["ordering_source"]
    assert [r["skill_id"] for r in summary["reports"]] == [
        "SK-FIX-MULTI-04",
        "SK-FIX-MULTI-03",
        "SK-FIX-MULTI-02",
        "SK-FIX-MULTI-01",
        "SK-FIX-MULTI-00",
    ]


def test_reflect_batch_topo_desc_orders_downstream_first() -> None:
    nodes = _multi_corpus(3)
    _seed_edge(source="SK-FIX-MULTI-00", target="SK-FIX-MULTI-01")
    _seed_edge(source="SK-FIX-MULTI-01", target="SK-FIX-MULTI-02")

    summary = LifecycleOrchestrator().reflect_batch(
        nodes, run_are=False, order="topo_desc"
    )
    assert summary["ordering_source"] == "topo_desc"
    assert [r["skill_id"] for r in summary["reports"]] == [
        "SK-FIX-MULTI-00",
        "SK-FIX-MULTI-01",
        "SK-FIX-MULTI-02",
    ]


def test_reflect_batch_topo_asc_falls_back_to_signal_desc_on_no_edges() -> None:
    """No depends_on edges in the EdgeIndex (conftest wipes per-test).
    topo_asc must resolve to signal_desc_fallback_no_edges."""
    nodes = _multi_corpus(3)
    summary = LifecycleOrchestrator().reflect_batch(
        nodes, run_are=False, order="topo_asc"
    )
    assert summary["ordering"] == "topo_asc"
    assert summary["ordering_source"] == "signal_desc_fallback_no_edges"
    # Order matches what signal_desc would have produced.
    assert [r["skill_id"] for r in summary["reports"]] == [
        "SK-FIX-MULTI-00",
        "SK-FIX-MULTI-01",
        "SK-FIX-MULTI-02",
    ]


def test_reflect_batch_topo_asc_falls_back_to_signal_desc_on_cycle() -> None:
    """Cycle 00 → 01 → 02 → 00 forces the fallback marker."""
    nodes = _multi_corpus(3)
    _seed_edge(source="SK-FIX-MULTI-00", target="SK-FIX-MULTI-01")
    _seed_edge(source="SK-FIX-MULTI-01", target="SK-FIX-MULTI-02")
    _seed_edge(source="SK-FIX-MULTI-02", target="SK-FIX-MULTI-00")

    summary = LifecycleOrchestrator().reflect_batch(
        nodes, run_are=False, order="topo_asc"
    )
    assert summary["ordering_source"] == "signal_desc_fallback_cycle"
    # Order matches signal_desc on the (cycle-broken) corpus.
    assert [r["skill_id"] for r in summary["reports"]] == [
        "SK-FIX-MULTI-00",
        "SK-FIX-MULTI-01",
        "SK-FIX-MULTI-02",
    ]


def test_reflect_batch_invalid_order_raises_value_error() -> None:
    nodes = _multi_corpus(2)
    with pytest.raises(ValueError, match="order must be one of"):
        LifecycleOrchestrator().reflect_batch(
            nodes, run_are=False, order="garbage_strategy"
        )


def test_summary_md_renders_fallback_warning_badge() -> None:
    """When ordering_source != ordering, summary.md must visibly mark
    the fallback so the batch reader notices."""
    from sf3.factory.reflect_summary import render_summary_md

    fake_summary = _summary_with(
        [
            {
                "skill_id": "SK-X",
                "before_validation_score": 0.5,
                "after_validation_score": 0.5,
                "rollback_triggered": False,
                "r9_applied": 0,
                "are_edges_written": 0,
                "reflect_duration_ms": 0.0,
                "optimize_patches": [],
            }
        ]
    )
    fake_summary["ordering"] = "topo_asc"
    fake_summary["ordering_source"] = "signal_desc_fallback_cycle"

    md = render_summary_md(fake_summary)
    assert "topo_asc" in md
    assert "signal_desc_fallback_cycle" in md
    assert "fell back" in md, md
