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
from sf3.schema.skill_node import SkillStatus


def status_for_score(score: float) -> SkillStatus:
    """Map a validation score to a lifecycle status.

    Step 13.1 — extracted from :meth:`LifecycleOrchestrator.verify` so
    the monotonicity invariant can be property-tested independently.

    Monotone: ``s₁ \u2264 s₂  \u21d2  rank(status_for_score(s₁)) \u2264 rank(status_for_score(s₂))``
    where ``quarantined < draft < active``.
    """
    if score >= 0.85:
        return "active"
    if score >= 0.5:
        return "draft"
    return "quarantined"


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
        """Run the neuro-symbolic verifier and update SymbolicLogic in place.

        Step 12.3 — also settles ``node.status`` based on the freshly
        computed ``validation_score``:

        * ``score >= 0.85`` → ``active``
        * ``score >= 0.5``  → ``draft``
        * below             → ``quarantined``

        The thresholds match the user-locked 12.3 acceptance line
        (`validation_score ≥ 0.85 才进 active 状态`).
        """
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
        # Status gate — delegated to module-level status_for_score (13.1).
        node.status = status_for_score(node.validation_score)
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
        import time as _time

        _t0 = _time.perf_counter()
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
                        "duration_ms": p.duration_ms,
                        "note": p.note,
                    }
                    for p in opt_report.proposals_applied
                ]
                optimize_improvement = opt_report.improvement

            # 3. Optional ARE round.
            if run_are:
                # Late import to keep `lifecycle` importable in pure-schema
                # environments (CAF has a heavier transitive surface).
                from sf3.caf import run_are as _run_are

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

        # 3.5. Optional τ adaptation (Sprint 14, env-gated).
        tau_before: float | None = None
        tau_after: float | None = None
        if not shallow and _os.environ.get("SF3_TAU_ADAPT", "").strip() in (
            "1", "true", "yes"
        ):
            import math as _math

            from sf3.caf.tau_adapter import adapt_tau as _adapt_tau

            tau_before = node.time_decay_tau
            # Build a synthetic history from the current signal weight at
            # integer time offsets.  The true τ adapter needs a real history
            # store (future sprint); for now we use the node's own weight
            # at t=0..4 as a minimal bootstrap.
            _sw = node.signal_weight
            _history = [
                (t, _sw * _math.exp(-t / max(1, node.time_decay_tau)))
                for t in range(1, 5)
            ]
            tau_after = _adapt_tau(
                node.time_decay_tau, _history, w0=_sw, lr=0.01, n_steps=3
            )
            node.time_decay_tau = tau_after
            notes.append(
                f"tau_adapt: {tau_before:.2f} -> {tau_after:.2f}"
            )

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

        elapsed_ms = (_time.perf_counter() - _t0) * 1000.0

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
            reflect_duration_ms=round(elapsed_ms, 3),
        )

    # ─── Sprint 9 Step 3.5 — batch reflect (`sf3 skill reflect --all`) ──
    def reflect_batch(
        self,
        corpus: Iterable[SkillNode],
        *,
        shallow: bool = False,
        deep_llm: bool = False,
        run_are: bool = True,
        are_waste: Iterable[WasteCorpusEntry] | None = None,
        limit: int = 0,
        order: str = "desc",
        continue_on_error: bool = True,
    ) -> dict[str, Any]:
        """Reflect every SkillNode in ``corpus`` (signal-weight-DESC)
        sequentially, reusing the per-node :meth:`reflect` and aggregating
        the reports + errors into a single dict suitable for persisting
        as ``summary.json`` / rendering as ``summary.md``.

        Semantics
        ---------

        * **Shared ARE corpus snapshot.** ``corpus`` is materialised once
          (and ``--limit`` cap applied) at the start of the batch — every
          per-node ``reflect`` call sees the SAME corpus. This keeps the
          ARE input deterministic across the batch but means SkillNode
          mutations from earlier reports are NOT visible to later ones'
          ARE stage. Re-run the batch to propagate.

        * **Edge store accumulates.** The in-process edge store is reset
          ONCE at the start of the batch (so ARW from previous unrelated
          rounds doesn't leak in) and otherwise accumulates throughout.
          Each per-node ARE call upserts in place, so duplicate edges
          across reports become deterministic noops.

        * **Errors are caught when ``continue_on_error=True``** (default).
          The exception type + str are recorded under ``errors`` and the
          batch keeps going. Set to False to fast-fail on the first node
          that raises.
        """
        import time as _time
        from datetime import datetime as _dt

        # Late import to avoid the heavy CAF transitive surface unless we
        # actually batch-reflect with ARE on.
        from sf3.caf import reset_edge_store

        # Canonical values + legacy aliases (desc == signal_desc,
        # asc == signal_asc from the first cut of --order).
        _alias = {"desc": "signal_desc", "asc": "signal_asc"}
        canonical = _alias.get(order, order)
        valid = {
            "signal_desc",
            "signal_asc",
            "score_desc",
            "score_asc",
            "topo_asc",
            "topo_desc",
        }
        if canonical not in valid:
            raise ValueError(
                f"order must be one of {sorted(valid | set(_alias))}, got {order!r}"
            )
        order = canonical

        materialised = list(corpus)
        # Stable sort for non-topo strategies: id is always the tie-break.
        # Primary key flips sign based on the ordering the caller requested.
        if order == "signal_desc":
            materialised.sort(key=lambda n: (-n.signal_weight, n.id))
            ordering_source = "signal_desc"
        elif order == "signal_asc":
            materialised.sort(key=lambda n: (n.signal_weight, n.id))
            ordering_source = "signal_asc"
        elif order == "score_desc":
            materialised.sort(key=lambda n: (-n.validation_score, n.id))
            ordering_source = "score_desc"
        elif order == "score_asc":
            materialised.sort(key=lambda n: (n.validation_score, n.id))
            ordering_source = "score_asc"
        else:  # topo_asc / topo_desc — Sprint 11.1
            # Apply --limit BEFORE topo resolution using the signal_desc
            # tie-break, so the topological sort only orders nodes the
            # batch will actually reflect. Using signal_desc for the cap
            # is deliberate: it matches what a cycle / no-edges fallback
            # would select, making the limited-corpus identical across
            # success and fallback paths.
            from sf3.factory.topological_order import resolve_topological_order
            from sf3.storage.edge_index import EdgeIndex

            if limit > 0:
                materialised.sort(key=lambda n: (-n.signal_weight, n.id))
                materialised = materialised[:limit]

            direction = "asc" if order == "topo_asc" else "desc"
            edges_in_store = EdgeIndex().list_by_kind("depends_on")
            materialised, ordering_source = resolve_topological_order(
                materialised, edges_in_store, direction=direction
            )
            # resolve_topological_order already returns an ordered list.
            # The limit cap above has already been applied — skip the
            # post-sort `materialised[:limit]` below.
            limit = 0

        if limit > 0:
            materialised = materialised[:limit]

        # We freeze the corpus reference here so every per-node reflect
        # call gets the exact same list — even though `reflect` may
        # mutate individual nodes in place.
        snapshot_for_are = list(materialised)
        materialised_waste = list(are_waste) if are_waste is not None else None

        if run_are and not shallow:
            reset_edge_store()

        started_at = _dt.utcnow()
        t0 = _time.perf_counter()

        reports: list[ReflectReport] = []
        errors: list[dict[str, str]] = []

        for node in materialised:
            try:
                report = self.reflect(
                    node,
                    shallow=shallow,
                    deep_llm=deep_llm,
                    run_are=run_are,
                    are_corpus=snapshot_for_are,
                    are_waste=materialised_waste,
                )
                reports.append(report)
            except Exception as exc:  # noqa: BLE001
                errors.append(
                    {
                        "skill_id": node.id,
                        "exception_type": type(exc).__name__,
                        "exception": str(exc),
                    }
                )
                if not continue_on_error:
                    raise

        finished_at = _dt.utcnow()
        total_duration_ms = round((_time.perf_counter() - t0) * 1000.0, 3)

        # Aggregates — denormalised so summary.md can render without
        # walking the embedded reports list.
        delta_score_total = sum(r.improvement for r in reports)
        rollback_total = sum(1 for r in reports if r.rollback_triggered)
        r9_total = sum(r.r9_applied for r in reports)
        edges_total = sum(r.are_edges_written for r in reports)

        return {
            "batch_id": started_at.strftime("%Y%m%dT%H%M%S"),
            "started_at": started_at.isoformat(),
            "finished_at": finished_at.isoformat(),
            "total_duration_ms": total_duration_ms,
            "node_count": len(reports),
            "limit": limit,
            "shallow": shallow,
            "deep_llm": deep_llm,
            "run_are": run_are,
            "ordering": order,
            "ordering_source": ordering_source,
            "are_corpus_size": len(snapshot_for_are),
            "errors": errors,
            "reports": [r.model_dump(mode="json") for r in reports],
            "aggregates": {
                "delta_score_total": round(delta_score_total, 6),
                "rollback_total": rollback_total,
                "r9_applied_total": r9_total,
                "are_edges_written_total": edges_total,
            },
        }
