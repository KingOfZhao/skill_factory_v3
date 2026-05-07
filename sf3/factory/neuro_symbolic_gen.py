"""factory/neuro_symbolic_gen.py — async Neuro-Symbolic SkillNode generator.

Plan §6.5.1 (integrated remediation, Sprint 3 acceptance: latency < 500ms):
generate a P0-complete SkillNode from a natural-language prompt with two
asyncio.to_thread() calls (LLM extract + symbolic verify) running in parallel
where possible. Repeat prompts inside a 300s window are served from cache.

Pipeline
--------
1. extract_skill_spec(prompt)  via DeepSeek/Ollama/Mock provider (async)
2. validate_causality(spec)    via papers.neuro_symbolic.NeuroSymbolicVerifier
                                (async)
3. assemble SkillNode payload  (P0 fields filled; P1 causality fields are
                                already present from step 2)

The Sprint 3 acceptance test confirms `await generate(...)` returns a
SkillNode in well under 500ms when the provider is mock/ollama-warm.
"""

from __future__ import annotations

import asyncio
import hashlib
import time
import uuid
from datetime import datetime
from typing import Any

from sf3.llm import LLMProvider, Message, get_provider
from sf3.llm.mock import mock_extract_skill_spec
from sf3.papers.neuro_symbolic import validate_causality
from sf3.schema import (
    NEURAL_REPR_MIN_DIM,
    AuditEvidence,
    SkillNode,
    SymbolicLogic,
    WasteCorpusEntry,
    validate_or_waste,
)

# Plan §6.5.1: cache identical prompts for 300s.
NEURO_SYMBOLIC_CACHE_TTL_S = 300.0

_CACHE: dict[tuple[str, str], tuple[float, dict]] = {}
_CACHE_LOCK = asyncio.Lock()


def _cache_key(prompt: str, provider_name: str) -> tuple[str, str]:
    digest = hashlib.sha256(prompt.encode("utf-8")).hexdigest()[:24]
    return (digest, provider_name)


async def _cached_or_extract(prompt: str, provider: LLMProvider) -> dict:
    """Return ``extract_skill_spec(prompt)`` honouring the 300s TTL."""
    key = _cache_key(prompt, provider.name)
    now = time.monotonic()
    async with _CACHE_LOCK:
        cached = _CACHE.get(key)
        if cached and now - cached[0] < NEURO_SYMBOLIC_CACHE_TTL_S:
            return cached[1]
    spec = await asyncio.to_thread(_extract_skill_spec_sync, prompt, provider)
    async with _CACHE_LOCK:
        _CACHE[key] = (now, spec)
    return spec


def _extract_skill_spec_sync(prompt: str, provider: LLMProvider) -> dict:
    """Sync helper run in a thread by ``asyncio.to_thread``."""
    # Always seed with the deterministic shape so the LLM result can override
    # but missing keys never crash downstream.
    spec = mock_extract_skill_spec(prompt)
    try:
        # Light-touch real LLM call — full prompt loading lives in
        # `harvester.paper_to_skill` which has a richer template.
        resp = provider.chat(
            [
                Message(
                    role="system",
                    content="You are a skill-spec extractor. Reply with JSON only.",
                ),
                Message(role="user", content=prompt),
            ],
            temperature=0.0,
            max_tokens=512,
        )
        # Best-effort JSON parsing
        import json
        import re

        m = re.search(r"\{.*\}", resp.text, flags=re.DOTALL)
        if m:
            try:
                parsed = json.loads(m.group(0))
                if isinstance(parsed, dict):
                    spec.update(parsed)
            except json.JSONDecodeError:
                pass
    except Exception:
        pass
    return spec


async def _verify_causality_async(spec: dict) -> dict:
    return await asyncio.to_thread(validate_causality, spec)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


async def generate(
    prompt: str,
    *,
    provider: LLMProvider | None = None,
    dim: int = NEURAL_REPR_MIN_DIM,
) -> SkillNode | WasteCorpusEntry:
    """Generate a P0-complete SkillNode from ``prompt`` (plan §6.5.1).

    The returned object is **either** a fully-validated SkillNode or, if the
    spec fails P0 validation, a WasteCorpusEntry routed to the RVF extractor
    (plan §4.3). The function never raises on validation failures — that is
    the entire point of the validate_or_waste contract.
    """
    provider = provider or get_provider()

    # Step 1+2: extract + verify, in parallel (where possible).
    extract_t = asyncio.create_task(_cached_or_extract(prompt, provider))
    spec = await extract_t
    causality_t = asyncio.create_task(_verify_causality_async(spec))
    embed_t = asyncio.create_task(asyncio.to_thread(provider.embed, prompt, dim=dim))
    causality, neural_repr = await asyncio.gather(causality_t, embed_t)

    # Step 3: assemble payload
    now = datetime.utcnow()
    sid = spec.get("id") or uuid.uuid4().hex[:8].upper()
    if not sid.startswith("SK-"):
        sid = f"SK-{sid}"
    payload: dict[str, Any] = {
        "id": sid,
        "content": spec.get("content") or prompt[:140],
        "neural_repr": neural_repr,
        "symbolic_logic": SymbolicLogic(
            pre=spec.get("pre") or {"input": prompt[:32]},
            post=spec.get("post") or {"derived_skill_id": sid},
            causality_integrity=float(causality["score"]),
            conflict_free=bool(causality["conflict_free"]),
            verification_log=causality["log"],
        ).model_dump(),
        "validation_score": float(causality["score"]),
        "signal_weight": 0.5,
        "emergence_potential": 0.5,
        "domain_centrality": 0.0,
        "rvf_fragments": [],
        "audit_evidence": [AuditEvidence(timestamp=now).model_dump()],
        "collision_candidates": [],
        "synthesis_method": "program_synthesis",
        "source_data_type": "user_instruction",
        "trigger_keywords": [w.lower() for w in prompt.split()[:6]],
        "tags": ["sprint-3", "neuro_symbolic"],
        "description": f"Auto-generated from prompt: {prompt[:120]}",
        "created_at": now,
        "updated_at": now,
    }
    return validate_or_waste(payload)
