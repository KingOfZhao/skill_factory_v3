"""Sprint 8 — orchestrator DAG + 14 metrics + run_full_pipeline + ELL."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from sf3.lifelong import ELLController
from sf3.orchestrator import (
    GO_NO_GO_THRESHOLDS,
    DAGNode,
    build_default_dag,
    compute_metrics,
)
from sf3.orchestrator.dag import topological_sort
from sf3.orchestrator.pipeline import run_full_pipeline_sync
from sf3.schema import SkillNode
from tests.fixtures.mini_skill_nodes import minimal_p0


@pytest.fixture(autouse=True)
def force_offline(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("SF3_HARVESTER_OFFLINE", "1")
    monkeypatch.setenv("SF3_LLM_MOCK", "1")
    monkeypatch.setenv("SF3_LOCAL_ROOT", str(tmp_path / "sf3_root"))


# ---------------------------------------------------------------------------
# DAG topological sort
# ---------------------------------------------------------------------------


def test_topological_sort_orders_dependencies() -> None:
    async def _stub() -> dict:
        return {}

    nodes = [
        DAGNode("c", _stub, depends_on=["b"]),
        DAGNode("a", _stub),
        DAGNode("b", _stub, depends_on=["a"]),
    ]
    out = topological_sort(nodes)
    assert [n.name for n in out] == ["a", "b", "c"]


def test_topological_sort_detects_cycle() -> None:
    async def _stub() -> dict:
        return {}

    a = DAGNode("a", _stub, depends_on=["b"])
    b = DAGNode("b", _stub, depends_on=["a"])
    with pytest.raises(ValueError, match="cycle"):
        topological_sort([a, b])


def test_build_default_dag_chain_order() -> None:
    async def _stub() -> dict:
        return {}

    steps = dict.fromkeys(("harvest", "gen", "metrics"), _stub)
    nodes = build_default_dag(steps)
    sorted_nodes = topological_sort(nodes)
    assert [n.name for n in sorted_nodes] == ["harvest", "gen", "metrics"]


# ---------------------------------------------------------------------------
# 14 metrics evaluator
# ---------------------------------------------------------------------------


def test_metrics_default_no_skills_returns_failures() -> None:
    report = compute_metrics()
    assert report["total"] == 14
    # Without overrides the harvest count is 0 → metric #13 fails.
    assert report["go"] is False


def test_metrics_with_full_overrides_passes_go() -> None:
    overrides = {
        name: thresh
        for name, thresh, _op, _unit in GO_NO_GO_THRESHOLDS
    }
    # Adjust ``le`` metrics to satisfy the inequality.
    overrides["compute_overhead"] = 0.0
    overrides["invalid_skill_rate"] = 0.0
    overrides["generation_latency_p95_ms"] = 100.0
    overrides["nas_sync_latency_s"] = 10.0
    report = compute_metrics(overrides=overrides)
    assert report["go"] is True
    assert report["passed"] == 14


def test_metrics_with_skills_computes_accuracy_proxy() -> None:
    nodes: list[SkillNode] = []
    for i in range(3):
        p = minimal_p0()
        p["id"] = f"SK-M{i}"
        p["validation_score"] = 0.95
        nodes.append(SkillNode(**p))
    report = compute_metrics(skills=nodes)
    accuracy = next(
        m for m in report["metrics"] if m["name"] == "skill_generation_accuracy"
    )
    assert accuracy["actual"] == pytest.approx(0.95)
    assert accuracy["passed"] is True


# ---------------------------------------------------------------------------
# ELL controller — wraps papers/ell
# ---------------------------------------------------------------------------


def test_ell_controller_observes_mean_signal() -> None:
    nodes: list[SkillNode] = []
    for i in range(4):
        p = minimal_p0()
        p["id"] = f"SK-E{i}"
        p["signal_weight"] = 0.5 + 0.1 * i
        nodes.append(SkillNode(**p))
    out = ELLController().observe(nodes)
    assert 0.0 <= out["mean_signal"] <= 1.0
    assert "delta" in out and "threshold_delta" in out


# ---------------------------------------------------------------------------
# Full pipeline — Sprint 8 acceptance: writes a metrics.json report
# ---------------------------------------------------------------------------


def test_run_full_pipeline_writes_metrics_json(tmp_path: Path) -> None:
    out_path = tmp_path / "metrics.json"
    payload = run_full_pipeline_sync(
        output_path=str(out_path),
        offline=True,
        harvest_top_n=5,
        harvest_min_score=0.0,
    )
    assert out_path.exists()
    on_disk = json.loads(out_path.read_text(encoding="utf-8"))
    assert on_disk["metrics_report"]["total"] == 14
    assert "harvest" in on_disk
    assert "ell" in payload
    # Sprint 17: new pipeline stages produce output fields.
    assert "are" in payload
    assert "reflect" in payload
    assert "spectral" in payload
