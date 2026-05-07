"""factory/content_optimizer.py — 工厂内容级优化器 (v3.2 Sprint 3+ 增强).

Plan §4.2 & §6.5.1 信号优化已由 ``LifecycleOrchestrator.optimize`` 覆盖.
本模块补齐 **内容级优化** 能力 (对应 plan §3 中的 "生成-检查-优化-验证" 闭环),
把一次工厂 check/verify 的 ``check_report`` 作为信号, 驱动 SkillNode
payload 的局部修补 (hill-climbing), 并在每轮结束后重跑 verify 累计 delta.

---

优化策略 (优先级从高到低):
  R1. `validation_score < threshold_high` 且 pre/post 键重叠 → 建议拆分
  R2. content 缺 "量化阈值" 关键词 → 插入占位 (用户审阅后落地真实阈值)
  R3. description 空或 < 40 字 → 由 content/tags 合成
  R4. trigger_keywords / tags 去重 + 小写归一
  R5. pre/post 键名非 snake_case → 规范化
  R6. symbolic_logic.post 中含 placeholder 文件名 → 标注 ``.md``
  R7. collision_candidates 非空但含自身 ID → 移除
  R8. ``audit_evidence`` 缺 input_embedding_hash → 补哈希 (P1 backfill)

每条规则返回一个 :class:`PatchProposal`. 优化器会应用, 重跑 verify, 记录 delta.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from sf3.papers.neuro_symbolic import validate_causality
from sf3.schema import AuditEvidence, SkillNode, SymbolicLogic

SNAKE_CASE_RE = re.compile(r"^[a-z][a-z0-9_]*$")
QUANTITATIVE_MARKERS = ("≥", ">=", "<=", "≤", "%", "阈值", "threshold", "psnr", "ssim", "ms")


# ---------------------------------------------------------------------------
# Patch proposal & rule types
# ---------------------------------------------------------------------------


@dataclass
class PatchProposal:
    rule: str
    field: str
    before: Any = None
    after: Any = None
    note: str = ""
    delta_score: float = 0.0  # filled in by optimizer
    duration_ms: float = 0.0  # wall-clock for the proposing call (Sprint 10.1)


@dataclass
class OptimizationReport:
    before_score: float
    after_score: float
    iterations: int
    proposals_applied: list[PatchProposal] = field(default_factory=list)

    @property
    def improvement(self) -> float:
        return self.after_score - self.before_score

    def to_dict(self) -> dict:
        return {
            "before_score": self.before_score,
            "after_score": self.after_score,
            "iterations": self.iterations,
            "improvement": self.improvement,
            "proposals_applied": [
                {
                    "rule": p.rule,
                    "field": p.field,
                    "before": p.before,
                    "after": p.after,
                    "note": p.note,
                    "delta_score": p.delta_score,
                    "duration_ms": p.duration_ms,
                }
                for p in self.proposals_applied
            ],
        }


RuleFn = Callable[[SkillNode], list[PatchProposal]]


# ---------------------------------------------------------------------------
# Individual rule implementations
# ---------------------------------------------------------------------------


def rule_deduplicate_keywords(node: SkillNode) -> list[PatchProposal]:
    props: list[PatchProposal] = []

    normalized_kw = sorted({k.lower().strip() for k in node.trigger_keywords if k.strip()})
    if normalized_kw != node.trigger_keywords:
        props.append(
            PatchProposal(
                rule="R4_dedupe_keywords",
                field="trigger_keywords",
                before=list(node.trigger_keywords),
                after=normalized_kw,
                note="小写归一 + 去重 + 排序",
            )
        )

    normalized_tags = sorted({t.lower().strip() for t in node.tags if t.strip()})
    if normalized_tags != node.tags:
        props.append(
            PatchProposal(
                rule="R4_dedupe_tags",
                field="tags",
                before=list(node.tags),
                after=normalized_tags,
                note="小写归一 + 去重 + 排序",
            )
        )
    return props


def rule_description_from_content(node: SkillNode) -> list[PatchProposal]:
    if len(node.description.strip()) >= 40:
        return []
    synth = node.content.strip()[:180]
    if node.tags:
        synth += f"  [tags: {', '.join(sorted(set(node.tags))[:5])}]"
    return [
        PatchProposal(
            rule="R3_synth_description",
            field="description",
            before=node.description,
            after=synth,
            note="由 content/tags 合成 (原 description 短于 40 字)",
        )
    ]


def rule_remove_self_collision(node: SkillNode) -> list[PatchProposal]:
    if node.id in node.collision_candidates:
        filtered = [c for c in node.collision_candidates if c != node.id]
        return [
            PatchProposal(
                rule="R7_remove_self_collision",
                field="collision_candidates",
                before=list(node.collision_candidates),
                after=filtered,
                note="移除 SkillNode 指向自身的 collision 候选",
            )
        ]
    return []


def rule_pre_post_snake_case(node: SkillNode) -> list[PatchProposal]:
    def _normalize(d: dict) -> tuple[dict, list[tuple[str, str]]]:
        changes: list[tuple[str, str]] = []
        new_d: dict = {}
        for k, v in d.items():
            if SNAKE_CASE_RE.fullmatch(k):
                new_d[k] = v
                continue
            nk = re.sub(r"[-\s]+", "_", k).lower()
            nk = re.sub(r"[^a-z0-9_]", "", nk) or k
            if nk and SNAKE_CASE_RE.fullmatch(nk) and nk != k:
                changes.append((k, nk))
                new_d[nk] = v
            else:
                new_d[k] = v
        return new_d, changes

    props: list[PatchProposal] = []
    new_pre, pre_changes = _normalize(node.symbolic_logic.pre)
    new_post, post_changes = _normalize(node.symbolic_logic.post)
    if pre_changes or post_changes:
        props.append(
            PatchProposal(
                rule="R5_snake_case_symbolic_logic",
                field="symbolic_logic",
                before={"pre": dict(node.symbolic_logic.pre), "post": dict(node.symbolic_logic.post)},
                after={"pre": new_pre, "post": new_post},
                note=f"规范 {len(pre_changes)} 个 pre 键 + {len(post_changes)} 个 post 键",
            )
        )
    return props


def rule_quantitative_marker_in_content(node: SkillNode) -> list[PatchProposal]:
    text = node.content.lower()
    if any(marker in text for marker in QUANTITATIVE_MARKERS):
        return []
    patch = (
        node.content.rstrip(".") + " "
        "[integration-note: 建议补充量化成功阈值 (如 PSNR ≥ 35dB / SSIM ≥ 0.95 / 延迟 ≤ 800ms)]"
    )
    return [
        PatchProposal(
            rule="R2_add_quantitative_hint",
            field="content",
            before=node.content,
            after=patch,
            note="content 中未检测到量化阈值关键词 → 追加 integration-note",
        )
    ]


def rule_audit_evidence_backfill_hash(node: SkillNode) -> list[PatchProposal]:
    """P1 backfill: 为任何缺 input_embedding_hash 的 AuditEvidence 补哈希."""
    hashable = hashlib.sha256(node.content.encode("utf-8")).hexdigest()[:16]
    fixed: list[dict] = []
    touched = 0
    for ev in node.audit_evidence:
        if not ev.input_embedding_hash:
            new_ev = AuditEvidence(
                timestamp=ev.timestamp,
                input_embedding_hash=hashable,
                feature_extraction_log=ev.feature_extraction_log,
                weight_computation=ev.weight_computation,
                routing_decision=ev.routing_decision or "backfilled",
            )
            fixed.append(new_ev.model_dump())
            touched += 1
        else:
            fixed.append(ev.model_dump())
    if touched == 0:
        return []
    return [
        PatchProposal(
            rule="R8_audit_evidence_backfill",
            field="audit_evidence",
            before=[ev.model_dump() for ev in node.audit_evidence],
            after=fixed,
            note=f"backfill {touched} 条 AuditEvidence 的 input_embedding_hash",
        )
    ]


def rule_llm_rewrite_content(node: SkillNode) -> list[PatchProposal]:
    """R9 — ask the active LLM provider to rewrite ``node.content``.

    No-op when ``SF3_LLM_REWRITE`` is unset, the node carries
    ``lock:content`` in its tags, or the provider call fails. The
    optimizer's hill-climb safety net rolls the patch back if the
    rewrite regresses the causal score.
    """
    import time as _time

    from sf3.factory.llm_rewriter import propose_content_rewrite

    t0 = _time.perf_counter()
    rewritten = propose_content_rewrite(node)
    elapsed_ms = (_time.perf_counter() - t0) * 1000.0
    if rewritten is None:
        return []
    return [
        PatchProposal(
            rule="R9_llm_rewrite_content",
            field="content",
            before=node.content,
            after=rewritten,
            note="DeepSeek-V4 rewrite (sanitised; outer hill-climb gates regression)",
            duration_ms=round(elapsed_ms, 3),
        )
    ]


def rule_llm_rewrite_pre_post(node: SkillNode) -> list[PatchProposal]:
    """R9 — ask the active LLM provider to tighten ``symbolic_logic.pre/.post``.

    Same env / lock / fallback semantics as
    :func:`rule_llm_rewrite_content`. Either ``lock:pre`` or
    ``lock:post`` short-circuits the entire round (the two halves
    share one LLM call).
    """
    import time as _time

    from sf3.factory.llm_rewriter import propose_pre_post_rewrite

    t0 = _time.perf_counter()
    result = propose_pre_post_rewrite(node)
    elapsed_ms = (_time.perf_counter() - t0) * 1000.0
    if result is None:
        return []
    new_pre, new_post = result
    return [
        PatchProposal(
            rule="R9_llm_rewrite_pre_post",
            field="symbolic_logic",
            before={
                "pre": dict(node.symbolic_logic.pre),
                "post": dict(node.symbolic_logic.post),
            },
            after={"pre": new_pre, "post": new_post},
            note="DeepSeek-V4 tighten (sanitised; outer hill-climb gates regression)",
            duration_ms=round(elapsed_ms, 3),
        )
    ]


DEFAULT_RULES: tuple[RuleFn, ...] = (
    rule_deduplicate_keywords,
    rule_description_from_content,
    rule_remove_self_collision,
    rule_pre_post_snake_case,
    rule_quantitative_marker_in_content,
    rule_audit_evidence_backfill_hash,
)


# Optional LLM-driven rules — explicitly opt-in (Sprint 9 Step 2). Append to
# DEFAULT_RULES (or pass directly to ``ContentOptimizer(rules=...)``) only
# when the caller wants R9 to fire and ``SF3_LLM_REWRITE=1`` is set.
LLM_REWRITE_RULES: tuple[RuleFn, ...] = (
    rule_llm_rewrite_content,
    rule_llm_rewrite_pre_post,
)

# Rules that must be invoked at most once per :meth:`ContentOptimizer.optimize`
# call. R1-R8 are deterministic + idempotent + cheap, so re-running them on
# every hill-climb iteration is fine. R9 is a remote LLM call, both expensive
# and non-idempotent (asking again returns a different rewrite), and the
# Sprint 9 dry-run showed this caused 4× the necessary HTTP traffic and the
# optimizer accumulating 3-4 redundant content rewrites per node. Membership
# check is by rule identity, not name, so callers may freely shadow these
# functions in tests.
ONCE_PER_OPTIMIZE_RULES: frozenset[RuleFn] = frozenset(
    {
        rule_llm_rewrite_content,
        rule_llm_rewrite_pre_post,
    }
)


# ---------------------------------------------------------------------------
# Optimizer
# ---------------------------------------------------------------------------


def _apply_patch(node: SkillNode, patch: PatchProposal) -> None:
    """In-place mutation — the optimizer re-verifies after each patch."""
    if patch.field == "trigger_keywords":
        node.trigger_keywords = list(patch.after)
    elif patch.field == "tags":
        node.tags = list(patch.after)
    elif patch.field == "description":
        node.description = str(patch.after)
    elif patch.field == "collision_candidates":
        node.collision_candidates = list(patch.after)
    elif patch.field == "symbolic_logic":
        node.symbolic_logic = SymbolicLogic(
            pre=patch.after["pre"],
            post=patch.after["post"],
            causality_integrity=node.symbolic_logic.causality_integrity,
            conflict_free=node.symbolic_logic.conflict_free,
            verification_log=node.symbolic_logic.verification_log,
        )
    elif patch.field == "content":
        node.content = str(patch.after)
    elif patch.field == "audit_evidence":
        node.audit_evidence = [AuditEvidence(**ev) for ev in patch.after]
    else:  # pragma: no cover — future rules may target new fields
        raise ValueError(f"unknown patch.field={patch.field}")
    node.updated_at = datetime.utcnow()


class ContentOptimizer:
    """Iterative hill-climbing optimizer that never decreases validation_score.

    Each round:
      1. Re-compute the causality score (baseline for the round).
      2. Collect every proposal from every rule.
      3. Apply them one-by-one; re-verify; accept if score did not go *down*
         (we keep strictly-improving-or-equal changes — ties resolved by
         "prefer applying" because these rules are lint-style and always
         safe).
      4. Stop when a full round produces no proposals.
    """

    def __init__(
        self,
        *,
        rules: tuple[RuleFn, ...] = DEFAULT_RULES,
        max_iterations: int = 4,
    ) -> None:
        self.rules = rules
        self.max_iterations = max_iterations

    def _score(self, node: SkillNode) -> float:
        out = validate_causality(
            {"pre": node.symbolic_logic.pre, "post": node.symbolic_logic.post}
        )
        return float(out["score"])

    def optimize(self, node: SkillNode) -> OptimizationReport:
        before = self._score(node)
        applied: list[PatchProposal] = []
        # Track once-per-optimize rules across iterations. We add a rule to
        # this set the first time we *invoke* it (whether or not it returned
        # a patch), so an LLM call that returns None still counts — we won't
        # retry it inside this optimize() call.
        called_once: set[RuleFn] = set()

        for _ in range(self.max_iterations):
            round_props: list[PatchProposal] = []
            for rule in self.rules:
                if rule in ONCE_PER_OPTIMIZE_RULES and rule in called_once:
                    continue
                round_props.extend(rule(node))
                if rule in ONCE_PER_OPTIMIZE_RULES:
                    called_once.add(rule)
            if not round_props:
                break
            for patch in round_props:
                pre_score = self._score(node)
                _apply_patch(node, patch)
                post_score = self._score(node)
                patch.delta_score = post_score - pre_score
                if post_score < pre_score - 1e-9:
                    # Safety: rollback on regression (rules are safe by design
                    # but we enforce it anyway — plan §6.5.1 "validate_or_waste
                    # never goes backwards").
                    # Revert by re-applying the old value.
                    inverse = PatchProposal(
                        rule=f"rollback_{patch.rule}",
                        field=patch.field,
                        before=patch.after,
                        after=patch.before,
                        note="auto-rollback: score regressed",
                    )
                    _apply_patch(node, inverse)
                    continue
                applied.append(patch)

        after = self._score(node)

        # Update the verification log to reflect post-optimization state
        node.symbolic_logic = SymbolicLogic(
            pre=node.symbolic_logic.pre,
            post=node.symbolic_logic.post,
            causality_integrity=after,
            conflict_free=after >= 0.5,
            verification_log=(
                f"content_optimizer: {len(applied)} patches applied; "
                f"score {before:.3f} → {after:.3f}"
            ),
        )
        node.validation_score = after
        return OptimizationReport(
            before_score=before,
            after_score=after,
            iterations=min(len(applied), self.max_iterations),
            proposals_applied=applied,
        )
