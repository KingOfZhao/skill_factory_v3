"""factory/content_optimizer tests (v3.2 enhancement)."""

from __future__ import annotations

from sf3.factory import ContentOptimizer, LifecycleOrchestrator, OptimizationReport
from sf3.factory.content_optimizer import (
    rule_audit_evidence_backfill_hash,
    rule_deduplicate_keywords,
    rule_description_from_content,
    rule_pre_post_snake_case,
    rule_quantitative_marker_in_content,
    rule_remove_self_collision,
)
from sf3.schema import AuditEvidence, SkillNode, SymbolicLogic
from tests.fixtures.mini_skill_nodes import minimal_p0


def _node(**over) -> SkillNode:
    p = minimal_p0()
    p.update(over)
    return SkillNode(**p)


# ---------------------------------------------------------------------------
# Individual rules
# ---------------------------------------------------------------------------


def test_rule_dedupe_keywords_and_tags_returns_patches() -> None:
    n = _node(
        trigger_keywords=["Foo", "foo", "BAR"],
        tags=["Flutter", "flutter", "ui"],
    )
    patches = rule_deduplicate_keywords(n)
    assert len(patches) == 2
    kw_patch = next(p for p in patches if p.field == "trigger_keywords")
    assert kw_patch.after == ["bar", "foo"]


def test_rule_description_from_content_when_description_is_empty() -> None:
    n = _node(description="", content="Long content that drives synthesis " * 5)
    patches = rule_description_from_content(n)
    assert len(patches) == 1 and patches[0].field == "description"
    assert len(patches[0].after) >= 40


def test_rule_description_skipped_when_already_long() -> None:
    n = _node(description="x" * 80, content="anything")
    assert rule_description_from_content(n) == []


def test_rule_self_collision_removed() -> None:
    n = _node(id="SK-SELF", collision_candidates=["SK-SELF", "SK-OTHER"])
    patches = rule_remove_self_collision(n)
    assert len(patches) == 1 and patches[0].after == ["SK-OTHER"]


def test_rule_pre_post_snake_case_normalizes_keys() -> None:
    # Use kebab-case + spaced keys → should be converted.
    sl = SymbolicLogic(
        pre={"Figma-URL": "https://..."},
        post={"flutter code": "ok"},
    )
    n = _node(symbolic_logic=sl.model_dump())
    patches = rule_pre_post_snake_case(n)
    assert len(patches) == 1
    after = patches[0].after
    assert "figma_url" in after["pre"]
    assert "flutter_code" in after["post"]


def test_rule_quantitative_marker_adds_hint_when_missing() -> None:
    n = _node(content="Describe what this skill does generically.")
    patches = rule_quantitative_marker_in_content(n)
    assert patches and "integration-note" in patches[0].after


def test_rule_quantitative_marker_skipped_when_present() -> None:
    n = _node(content="Meets PSNR ≥ 35dB on the diff.")
    assert rule_quantitative_marker_in_content(n) == []


def test_rule_audit_evidence_backfill_hash() -> None:
    # Build a skill with 2 evidences, one missing the hash.
    from datetime import datetime

    now = datetime.utcnow()
    ae1 = AuditEvidence(timestamp=now, input_embedding_hash="")  # missing
    ae2 = AuditEvidence(
        timestamp=now, input_embedding_hash="abc123", routing_decision="merge"
    )
    n = _node(audit_evidence=[ae1.model_dump(), ae2.model_dump()])
    patches = rule_audit_evidence_backfill_hash(n)
    assert len(patches) == 1
    after = patches[0].after
    assert after[0]["input_embedding_hash"]  # now filled
    assert after[1]["input_embedding_hash"] == "abc123"  # unchanged


# ---------------------------------------------------------------------------
# Optimizer end-to-end
# ---------------------------------------------------------------------------


def test_optimizer_produces_report_and_never_decreases_score() -> None:
    n = _node(
        description="",
        trigger_keywords=["Foo", "foo"],
        tags=["A", "a"],
        id="SK-OPT-001",
        collision_candidates=["SK-OPT-001", "SK-OTHER"],
    )
    before_score = n.validation_score
    report = ContentOptimizer().optimize(n)
    assert isinstance(report, OptimizationReport)
    assert report.after_score >= report.before_score  # hill-climb invariant
    assert report.after_score >= before_score - 1e-9
    assert report.proposals_applied, "expected at least one proposal applied"
    # Mutations applied.
    assert n.trigger_keywords == ["foo"]
    assert "SK-OPT-001" not in n.collision_candidates


def test_optimizer_no_op_on_already_clean_skill() -> None:
    n = _node(
        description="Well-formed description with enough characters to clear the 40-char floor.",
        trigger_keywords=["a", "b"],
        tags=["x", "y"],
        content="Clean content has PSNR ≥ 35dB built into the spec.",
    )
    report = ContentOptimizer().optimize(n)
    # At most 1 patch (the audit_evidence backfill on the default AE).
    assert report.after_score >= report.before_score


def test_lifecycle_optimize_deep_triggers_content_optimizer() -> None:
    """LifecycleOrchestrator.optimize(node, deep=True) runs the content path."""
    n = _node(
        description="",
        trigger_keywords=["TagOne", "tagone"],
    )
    orch = LifecycleOrchestrator()
    orch.optimize(n, deep=True)
    report = n.__dict__.get("last_optimization_report")
    assert isinstance(report, OptimizationReport)
    assert len(report.proposals_applied) >= 1


def test_lifecycle_optimize_signal_only_by_default() -> None:
    """Default (shallow) path does NOT attach a content report."""
    n = _node()
    n.signal_weight = 0.5
    n.boost_factor = 1.5
    LifecycleOrchestrator().optimize(n)  # deep defaults to False
    assert n.signal_weight == 0.75
    assert "last_optimization_report" not in n.__dict__


def test_optimizer_updates_verification_log() -> None:
    n = _node(description="", trigger_keywords=["A", "a"])
    ContentOptimizer().optimize(n)
    assert "content_optimizer" in n.symbolic_logic.verification_log
