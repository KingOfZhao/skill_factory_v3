"""sf3.orchestrator — full-flow DAG (plan §6 Sprint 8)."""

from sf3.orchestrator.dag import DAGNode, build_default_dag
from sf3.orchestrator.metrics import GO_NO_GO_THRESHOLDS, MetricResult, compute_metrics
from sf3.orchestrator.pipeline import run_full_pipeline

__all__ = [
    "DAGNode",
    "build_default_dag",
    "compute_metrics",
    "GO_NO_GO_THRESHOLDS",
    "MetricResult",
    "run_full_pipeline",
]
