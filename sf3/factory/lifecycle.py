"""factory/lifecycle.py — generate → check → optimize → verify (Sprint 3).

The user-facing CLI `sf3 skill new / check / opt / verify` (Sprint 1) hands
off here for the ARE-aware variant. Each step returns a SkillNode or a
WasteCorpusEntry — the validate_or_waste contract holds end-to-end.
"""

from __future__ import annotations

import asyncio
from typing import Any

from sf3.factory.neuro_symbolic_gen import generate
from sf3.papers.neuro_symbolic import validate_causality
from sf3.schema import SkillNode, SymbolicLogic, WasteCorpusEntry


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
