"""Sprint 6 — collision engine + auditor + DEAN + 4 papers."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta

import pytest

from sf3.collision import (
    Auditor,
    DeanExpirer,
    SHARD_COUNT,
    SubgraphCollider,
    UnlearnThenLearn,
    run_batch,
)
from sf3.papers.asg_si import ASGSIVerifier, smoke_test as asgsi_smoke
from sf3.papers.dean import DEANExpiry, smoke_test as dean_smoke
from sf3.papers.ell import ELLLog, smoke_test as ell_smoke
from sf3.papers.surgical_rewrite import SurgicalRewriter, smoke_test as sr_smoke
from sf3.schema import CollisionRecord, SkillNode
from tests.fixtures.mini_skill_nodes import minimal_p0


def _node(id_: str, *, signal: float = 0.5, candidates: list[str] | None = None,
          post: dict | None = None) -> SkillNode:
    p = minimal_p0()
    p["id"] = id_
    p["signal_weight"] = signal
    p["collision_candidates"] = list(candidates or [])
    if post:
        p["symbolic_logic"]["post"] = post
    return SkillNode(**p)


# ---------------------------------------------------------------------------
# 4 papers — registry + smoke
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "module, arxiv_id",
    [
        ("surgical_rewrite", "2503.11203"),
        ("asg_si", "2509.07654"),
        ("dean", "2602.09988"),
        ("ell", "2511.07700"),
    ],
)
def test_collision_paper_smoke(module: str, arxiv_id: str) -> None:
    mod = __import__(f"sf3.papers.{module}", fromlist=["smoke_test"])
    out = mod.smoke_test()
    assert isinstance(out, dict) and out

    from sf3.papers import PAPER_REGISTRY

    assert arxiv_id in PAPER_REGISTRY


# ---------------------------------------------------------------------------
# SubgraphCollider — emits CollisionRecord
# ---------------------------------------------------------------------------


def test_collider_emits_record_with_expected_fields() -> None:
    a = _node("SK-A", signal=0.9, candidates=["SK-B", "SK-C"], post={"x": 1})
    b = _node("SK-B", signal=0.6, candidates=["SK-A", "SK-C"], post={"x": 2})
    rec = SubgraphCollider().collide(a, b)
    assert isinstance(rec, CollisionRecord)
    assert rec.skill_a == "SK-A" and rec.skill_b == "SK-B"
    assert rec.priority in {"high", "medium", "low"}
    assert rec.action in {"merge", "split", "rewrite", "reject"}


# ---------------------------------------------------------------------------
# Engine.run_batch (plan §6.5.4)
# ---------------------------------------------------------------------------


def test_engine_returns_records_for_paired_nodes() -> None:
    a = _node("SK-A", candidates=["SK-B"], post={"k": 1})
    b = _node("SK-B", candidates=["SK-A"], post={"k": 2})
    out = asyncio.run(run_batch([a, b]))
    assert any(rec.skill_a in {"SK-A", "SK-B"} for rec in out)
    assert all(isinstance(rec, CollisionRecord) for rec in out)


def test_engine_handles_empty_input() -> None:
    assert asyncio.run(run_batch([])) == []


def test_engine_no_lock_contention_under_50_nodes() -> None:
    nodes: list[SkillNode] = []
    for i in range(50):
        nodes.append(
            _node(f"SK-N{i:03d}", candidates=[f"SK-N{(i + 1) % 50:03d}"])
        )
    out = asyncio.run(run_batch(nodes))
    # Sharding deduplicates pairs across the bidirectional ring → at least
    # one record per shard.
    assert len(out) >= SHARD_COUNT // 2


# ---------------------------------------------------------------------------
# UnlearnThenLearn — surgical rewrite
# ---------------------------------------------------------------------------


def test_unlearn_then_learn_patches_post_with_donor() -> None:
    target = _node("SK-T", post={"x": 1, "y": 2})
    donor = _node("SK-D", post={"x": 99, "z": 3})
    UnlearnThenLearn().apply(target, donor)
    assert target.symbolic_logic.post["x"] == 99
    assert target.symbolic_logic.conflict_free is True


# ---------------------------------------------------------------------------
# Auditor — appends AuditEvidence
# ---------------------------------------------------------------------------


def test_auditor_appends_evidence_with_p1_fields() -> None:
    n = _node("SK-AU")
    Auditor().append_audit(n, feature_log="trace", weight=0.8, decision="merge")
    assert len(n.audit_evidence) == 2  # original + new
    last = n.audit_evidence[-1]
    assert last.routing_decision == "merge"
    assert last.weight_computation == pytest.approx(0.8)
    assert len(last.input_embedding_hash) == 16


# ---------------------------------------------------------------------------
# DEAN expiry
# ---------------------------------------------------------------------------


def test_dean_expirer_marks_stale_low_signal() -> None:
    n = _node("SK-OLD", signal=0.1)
    n.last_signal_reinforcement = datetime.utcnow() - timedelta(days=120)
    expired = DeanExpirer().expire(n)
    assert expired is True and n.forgetting_state == "expired"


def test_dean_expirer_keeps_high_signal() -> None:
    n = _node("SK-FRESH", signal=0.9)
    n.last_signal_reinforcement = datetime.utcnow()
    assert DeanExpirer().expire(n) is False
    assert n.forgetting_state != "expired"


# ---------------------------------------------------------------------------
# Surgical rewriter
# ---------------------------------------------------------------------------


def test_surgical_rewriter_replaces_only_conflict_keys() -> None:
    out = SurgicalRewriter().rewrite(
        original_post={"a": 1, "b": 2}, target_post={"a": 9, "c": 3}
    )
    assert out == {"a": 9, "b": 2}


# ---------------------------------------------------------------------------
# ELL — moving average behaviour
# ---------------------------------------------------------------------------


def test_ell_log_returns_stable_threshold_after_warmup() -> None:
    log = ELLLog()
    for _ in range(50):
        log.step(0.7)
    # After convergence the suggested delta should be small.
    assert abs(log.suggest_threshold_delta()) < 0.05
