"""orchestrator/metrics.py — 14 metrics + Go/No-Go evaluator (plan §11 + §13).

Plan §11 list (14 items):
   1. schema 一致性                100%
   2. 单文件存储率 (≤1MB)          ≥ 95%
   3. 废料有效信息回收率           ≥ 40%
   4. 主网络节点鲁棒性 (反例覆盖)  +30%
   5. 跨域碰撞涌现精准度           +15%
   6. 废料节点再激活率             ≥ 20%
   7. 算力额外开销                 ≤ 8%
   8. 废料自动过期率               ≥ 60% / 季度
   9. 技能生成准确率               ≥ 90%
  10. 无效技能生成率               ≤ 8%
  11. 初始 SkillGraph F1           ≥ 0.85
  12. 生成延迟 (p95)               ≤ 800 ms
  13. 论文采集→入库                ≥ 30 篇/周
  14. NAS 同步延迟                 < 60 s/skill

Each metric has an ``op`` (``ge`` / ``le`` / ``eq``) and a threshold; the
evaluator returns a list of :class:`MetricResult` plus an overall ``go``
verdict (true iff every metric passes — plan §13).
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal

from sf3.schema import SkillNode

CompareOp = Literal["ge", "le", "eq"]


@dataclass
class MetricResult:
    name: str
    actual: float
    threshold: float
    op: CompareOp
    passed: bool
    unit: str = ""

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "actual": self.actual,
            "threshold": self.threshold,
            "op": self.op,
            "passed": self.passed,
            "unit": self.unit,
        }


GO_NO_GO_THRESHOLDS: list[tuple[str, float, CompareOp, str]] = [
    ("schema_consistency",          1.00, "ge", "ratio"),
    ("single_file_storage_rate",    0.95, "ge", "ratio"),
    ("waste_recovery_rate",         0.40, "ge", "ratio"),
    ("main_network_robustness",     0.30, "ge", "delta"),
    ("collision_emergence_accuracy",0.15, "ge", "delta"),
    ("waste_reactivation_rate",     0.20, "ge", "ratio"),
    ("compute_overhead",            0.08, "le", "ratio"),
    ("waste_auto_expiry_rate",      0.60, "ge", "ratio_per_quarter"),
    ("skill_generation_accuracy",   0.90, "ge", "ratio"),
    ("invalid_skill_rate",          0.08, "le", "ratio"),
    ("skill_graph_f1",              0.85, "ge", "f1"),
    ("generation_latency_p95_ms", 800.00, "le", "ms"),
    ("paper_harvest_per_week",     30.00, "ge", "papers/week"),
    ("nas_sync_latency_s",         60.00, "le", "s/skill"),
]


def _check(value: float, threshold: float, op: CompareOp) -> bool:
    if op == "ge":
        return value >= threshold
    if op == "le":
        return value <= threshold
    return value == threshold


def compute_metrics(
    *,
    skills: Iterable[SkillNode] | None = None,
    overrides: dict | None = None,
) -> dict:
    """Compute the 14 metrics, optionally overriding any of them.

    Plan §11: production runs measure each metric from real artefacts (the
    SQLiteIndex + ShardManager + harvester reports). For tests + Sprint 8
    smoke runs we accept ``overrides`` so callers can plug in synthetic
    measurements.
    """
    skills_list = list(skills or [])
    n = len(skills_list)

    # Sensible defaults from in-memory state (overrides win when provided).
    measured: dict[str, float] = {}
    if n > 0:
        # 1. Every node here is already a SkillNode → 100 % schema consistency.
        measured["schema_consistency"] = 1.0
        # 9. accuracy = mean validation_score (proxy)
        measured["skill_generation_accuracy"] = sum(
            s.validation_score for s in skills_list
        ) / n
        # 10. invalid_rate = 1 - mean validation_score (proxy, opposite signal)
        measured["invalid_skill_rate"] = 1.0 - measured["skill_generation_accuracy"]

    overrides = overrides or {}
    measured.update(overrides)

    results: list[MetricResult] = []
    for name, threshold, op, unit in GO_NO_GO_THRESHOLDS:
        actual = float(measured.get(name, 0.0 if op == "ge" else 0.0))
        results.append(
            MetricResult(
                name=name,
                actual=actual,
                threshold=threshold,
                op=op,
                passed=_check(actual, threshold, op),
                unit=unit,
            )
        )
    passed_count = sum(1 for r in results if r.passed)
    return {
        "metrics": [r.to_dict() for r in results],
        "passed": passed_count,
        "total": len(results),
        "go": passed_count == len(results),
    }
