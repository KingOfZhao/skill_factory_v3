"""factory/lifecycle.py — generate → check → optimize → verify (Sprint 3).

The user-facing CLI `sf3 skill new / check / opt / verify` (Sprint 1) hands
off here for the ARE-aware variant. Each step returns a SkillNode or a
WasteCorpusEntry — the validate_or_waste contract holds end-to-end.

Sprint 9 Step 3 adds :meth:`LifecycleOrchestrator.reflect`, a single-node
outer loop that wraps verify + optimize + ARE round with a snapshot-based
rollback safety net.
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterable
from typing import Any

from sf3.factory.neuro_symbolic_gen import generate
from sf3.papers.neuro_symbolic import validate_causality
from sf3.schema import (
    ReflectReport,
    SkillNode,
    SymbolicLogic,
    WasteCorpusEntry,
)


class LifecycleOrchestrator:
    """Run a full skill lifecycle synchronously by wrapping asyncio.run."""

    def generate(self, prompt: str) -> SkillNode | WasteCorpusEntry:
        return asyncio.run(generate(prompt))

    def check(self, node: SkillNode) -> dict[str, Any]:
        """Quick lint + verifier re-run (Sprint 1 24-rule lint extends later)."""
        causality = validate_causality(
            {"pre": node.symbolic_logic.pre, "post": node.symbolic_logic.post}
        )
        return {
            "id": node.id,
            "schema_version": node.schema_version,
            "validation_score": node.validation_score,
            "current_causality": causality["score"],
            "conflict_free": causality["conflict_free"],
            "delta_causality": causality["score"] - node.validation_score,
        }

    def optimize(
        self,
        node: SkillNode,
        *,
        deep: bool = False,
    ) -> SkillNode:
        """Optimize a SkillNode.

        * Signal-only (default): Sprint 3 behaviour — bump ``signal_weight``
          by ``boost_factor`` (plan §4.2 P1).
        * Deep (``deep=True``): additionally run the content-level
          :class:`ContentOptimizer` (v3.2 enhancement). The optimizer report
          is attached at ``node.__dict__["last_optimization_report"]`` —
          *not* persisted into the schema so that SQLiteIndex.upsert / shard
          writes stay unchanged.
        """
        import os

        from sf3.factory.content_optimizer import (
            DEFAULT_RULES,
            LLM_REWRITE_RULES,
            ContentOptimizer,
        )

        # Plan §4.2 P1: boost_factor 1.0 → 1.5 after 3 consecutive passes.
        new_signal = min(1.0, node.signal_weight * node.boost_factor)
        node.signal_weight = new_signal

        if deep:
            # Sprint 9 Step 2.3 — env-gated R9 LLM rewrite. Off by default so
            # the deterministic R1-R8 hill-climb stays the well-trodden path.
            rules = DEFAULT_RULES
            if os.environ.get("SF3_LLM_REWRITE", "").strip() in ("1", "true", "yes"):
                rules = DEFAULT_RULES + LLM_REWRITE_RULES
            report = ContentOptimizer(rules=rules).optimize(node)
            node.__dict__["last_optimization_report"] = report
        return node

    def verify(self, node: SkillNode) -> dict[str, Any]:
        """Run the neuro-symbolic verifier and update SymbolicLogic in place."""
        causality = validate_causality(
            {"pre": node.symbolic_logic.pre, "post": node.symbolic_logic.post}
        )
        # Update the P1 fields async-style (here synchronously since we have
        # the result locally).
        node.symbolic_logic = SymbolicLogic(
            pre=node.symbolic_logic.pre,
            post=node.symbolic_logic.post,
            causality_integrity=causality["score"],
            conflict_free=causality["conflict_free"],
            verification_log=causality["log"],
        )
        node.validation_score = causality["score"]
        return causality

    # ─── Sprint 9 Step 3 — single-node outer loop ─────────────────────────
    def reflect(
        self,
        node: SkillNode,
        *,
        shallow: bool = False,
        deep_llm: bool = False,
        run_are: bool = True,
        are_corpus: Iterable[SkillNode] | None = None,
        are_waste: Iterable[WasteCorpusEntry] | None = None,
    ) -> ReflectReport:
        """End-to-end self-reflection on one SkillNode.

        Pipeline (each stage gated):

        1. ``verify`` — always.
        2. ``optimize(deep=True)`` — unless ``shallow=True``. R9 LLM rules
           are appended iff ``deep_llm=True`` (transient
           ``SF3_LLM_REWRITE=1`` env override, restored on the way out).
        3. One ARE round on ``are_corpus`` (defaults to ``[node]`` when
           caller did not supply a wider corpus). Skipped when
           ``shallow=True`` or ``run_are=False``.
        4. Final ``verify`` — always.
        5. **Rollback** — if the final ``validation_score`` regressed
           below the pre-pipeline baseline by more than 1e-6, the
           orchestrator restores ``node`` from a JSON snapshot taken at
           step 0 and the report records ``rollback_triggered=True``.

        The function mutates ``node`` in place — same contract as
        ``verify`` / ``optimize`` — and returns a :class:`ReflectReport`
        the caller is free to persist.
        """
        import os as _os

        before_score = node.validation_score
        snapshot_json = node.model_dump_json()

        notes: list[str] = []
        optimize_iterations = 0
        optimize_patches: list[dict[str, Any]] = []
        optimize_improvement = 0.0
        are_report_obj = None

        # 1. Always-on verify.
        self.verify(node)

        if not shallow:
            # 2. Optimize (deep) with optional R9 transient enable.
            prev_env = _os.environ.get("SF3_LLM_REWRITE")
            if deep_llm:
                _os.environ["SF3_LLM_REWRITE"] = "1"
            try:
                self.optimize(node, deep=True)
            finally:
                if deep_llm:
                    if prev_env is None:
                        _os.environ.pop("SF3_LLM_REWRITE", None)
                    else:
                        _os.environ["SF3_LLM_REWRITE"] = prev_env

            opt_report = node.__dict__.pop("last_optimization_report", None)
            if opt_report is not None:
                optimize_iterations = opt_report.iterations
                optimize_patches = [
                    {
                        "rule": p.rule,
                        "field": p.field,
                        "delta_score": p.delta_score,
                        "note": p.note,
                    }
                    for p in opt_report.proposals_applied
                ]
                optimize_improvement = opt_report.improvement

            # 3. Optional ARE round.
            if run_are:
                # Late import to keep `lifecycle` importable in pure-schema
                # environments (CAF has a heavier transitive surface).
                from sf3.caf.are_pipeline import run_are as _run_are

                corpus = list(are_corpus) if are_corpus is not None else [node]
                # Make sure the target node is in the corpus regardless of
                # what the caller passed in — reflecting on a node that is
                # not in its own ARE input would be silently degenerate.
                if not any(n.id == node.id for n in corpus):
                    corpus.append(node)
                are_report_obj = _run_are(
                    corpus,
                    waste=list(are_waste) if are_waste is not None else None,
                )
                notes.extend(are_report_obj.notes)

        # 4. Final verify (catches stale validation_score after ARE).
        self.verify(node)
        after_score = node.validation_score

        # 5. Rollback if the round regressed the score.
        rollback_triggered = False
        rollback_reason = ""
        if after_score < before_score - 1e-6:
            rollback_triggered = True
            rollback_reason = (
                f"final score {after_score:.4f} < baseline {before_score:.4f}; "
                "restored from pre-pipeline snapshot"
            )
            restored = SkillNode.model_validate_json(snapshot_json)
            for k, v in restored.model_dump().items():
                setattr(node, k, v)
            after_score = node.validation_score

        # Convenience denormalisations.
        are_edges_written = (
            (are_report_obj.edges_created + are_report_obj.edges_updated)
            if are_report_obj is not None
            else 0
        )
        r9_applied = sum(
            1 for p in optimize_patches if p["rule"].startswith("R9_")
        )

        return ReflectReport(
            skill_id=node.id,
            shallow=shallow,
            deep_llm=deep_llm,
            are_ran=are_report_obj is not None,
            before_validation_score=before_score,
            after_validation_score=after_score,
            optimize_iterations=optimize_iterations,
            optimize_patches=optimize_patches,
            optimize_improvement=optimize_improvement,
            are_report=are_report_obj,
            are_edges_written=are_edges_written,
            r9_applied=r9_applied,
            rollback_triggered=rollback_triggered,
            rollback_reason=rollback_reason,
            notes=notes,
        )
