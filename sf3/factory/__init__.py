"""sf3.factory — Skill generation pipeline (plan §6 Sprint 3).

Components
----------
- :func:`generate`               async neuro-symbolic generator (plan §6.5.1)
- :class:`LLMSynthesizer`        wraps `papers.llm_program_synth`
- :class:`SkillGraphBuilder`     wraps `papers.skill_graph`
- :class:`LifecycleOrchestrator` generate → check → opt → verify
- :func:`bridge_to_legacy_meta`  call into ``~/Desktop/skill_factory/.claude/skills/元/``
"""

from sf3.factory.bridge import bridge_to_legacy_meta
from sf3.factory.content_optimizer import (
    ContentOptimizer,
    OptimizationReport,
    PatchProposal,
)
from sf3.factory.lifecycle import LifecycleOrchestrator
from sf3.factory.llm_synth import LLMSynthesizer
from sf3.factory.neuro_symbolic_gen import NEURO_SYMBOLIC_CACHE_TTL_S, generate
from sf3.factory.skill_graph_build import build_centrality

__all__ = [
    "generate",
    "NEURO_SYMBOLIC_CACHE_TTL_S",
    "LLMSynthesizer",
    "LifecycleOrchestrator",
    "build_centrality",
    "bridge_to_legacy_meta",
    "ContentOptimizer",
    "OptimizationReport",
    "PatchProposal",
]
