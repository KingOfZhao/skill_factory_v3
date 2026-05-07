"""sf3.harvester.paper_to_skill — convert one ArxivCandidate to a SkillNode.

Plan §7.2 + §7 prompt template (`llm/prompts/paper_to_skill.md`). When the LLM
returns malformed JSON, we still produce a deterministic SkillNode payload
from the abstract + title (mock-style fallback) so the harvester never blocks.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import uuid
from datetime import datetime
from pathlib import Path

from sf3.harvester.arxiv_client import ArxivCandidate
from sf3.llm import LLMProvider, Message, get_provider

log = logging.getLogger(__name__)

PROMPT_PATH = Path(__file__).resolve().parent.parent / "llm" / "prompts" / "paper_to_skill.md"


# ---------------------------------------------------------------------------
# Prompt rendering
# ---------------------------------------------------------------------------


def _render_prompt(c: ArxivCandidate, *, method: str = "") -> str:
    template = PROMPT_PATH.read_text(encoding="utf-8")
    return (
        template.replace("{title}", c.title)
        .replace("{arxiv_id}", c.arxiv_id)
        .replace("{venue}", "arxiv")
        .replace("{abstract}", c.abstract[:2000])
        .replace("{method}", (method or c.abstract[:1500]))
    )


# ---------------------------------------------------------------------------
# JSON extraction (LLMs sometimes wrap output in ```json fences)
# ---------------------------------------------------------------------------

_JSON_FENCE_RE = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.DOTALL)


def _extract_json(text: str) -> dict | None:
    if not text:
        return None
    m = _JSON_FENCE_RE.search(text)
    candidate = m.group(1) if m else text
    # Slice from first '{' to last '}' to handle preface text.
    start, end = candidate.find("{"), candidate.rfind("}")
    if start < 0 or end <= start:
        return None
    blob = candidate[start : end + 1]
    try:
        return json.loads(blob)
    except json.JSONDecodeError:
        return None


# ---------------------------------------------------------------------------
# Deterministic fallback (used when LLM returns garbage)
# ---------------------------------------------------------------------------


def _deterministic_payload(c: ArxivCandidate) -> dict:
    digest = hashlib.sha256(c.arxiv_id.encode("utf-8")).hexdigest()
    return {
        "id": digest[:8].upper(),
        "content": f"Reuse the technique from arXiv {c.arxiv_id}: {c.title[:80]}",
        "neural_repr_seed": c.title[:32],
        "pre": {"context_required": "ai_agent_pipeline"},
        "post": {"produced_artifact": f"derived_skill_from_{c.arxiv_id}"},
        "validation_score": 0.6,
        "signal_weight": 0.6,
        "emergence_potential": 0.5,
        "domain_centrality": 0.0,
        "trigger_keywords": [w.lower() for w in c.title.split()[:6]],
        "synthesis_method": "paper_harvest",
        "source_data_type": "paper_harvest",
        "rationale": "deterministic fallback (LLM unparseable)",
    }


# ---------------------------------------------------------------------------
# Public surface
# ---------------------------------------------------------------------------


def paper_to_skill(
    candidate: ArxivCandidate,
    *,
    provider: LLMProvider | None = None,
    score: float = 7.0,
    method_text: str = "",
) -> dict:
    """Return a P0-complete SkillNode payload (suitable for validate_or_waste)."""
    provider = provider or get_provider()
    prompt = _render_prompt(candidate, method=method_text)
    try:
        resp = provider.chat(
            [Message(role="user", content=prompt)],
            temperature=0.2,
            max_tokens=1024,
        )
        parsed = _extract_json(resp.text)
    except Exception as exc:  # noqa: BLE001
        log.warning("[paper_to_skill] LLM call failed for %s: %s", candidate.arxiv_id, exc)
        parsed = None

    spec = parsed if parsed is not None else _deterministic_payload(candidate)

    # Ensure required scalar fields are present + within ranges.
    spec.setdefault("validation_score", min(1.0, max(0.0, score / 10.0)))
    spec.setdefault("signal_weight", 0.6)
    spec.setdefault("emergence_potential", 0.5)
    spec.setdefault("domain_centrality", 0.0)
    spec.setdefault("trigger_keywords", [])
    spec.setdefault("synthesis_method", "paper_harvest")
    spec.setdefault("source_data_type", "paper_harvest")
    spec.setdefault("pre", {"context_required": "paper_derivative"})
    spec.setdefault("post", {"produced_artifact": f"skill_from_{candidate.arxiv_id}"})

    # Build the full SkillNode-shaped dict (P0 + minimal P1/P2).
    now = datetime.utcnow()
    nid = spec.get("id") or hashlib.sha256(candidate.arxiv_id.encode()).hexdigest()[:8].upper()
    if not nid.startswith("SK-"):
        nid = f"SK-{nid}"
    payload = {
        "id": nid,
        "content": spec["content"],
        "neural_repr": provider.embed(
            spec.get("neural_repr_seed") or spec["content"], dim=384
        ),
        "symbolic_logic": {
            "pre": spec["pre"] or {"context_required": "paper_derivative"},
            "post": spec["post"] or {"produced_artifact": "derivative"},
        },
        "validation_score": float(spec["validation_score"]),
        "signal_weight": float(spec["signal_weight"]),
        "emergence_potential": float(spec["emergence_potential"]),
        "domain_centrality": float(spec["domain_centrality"]),
        "rvf_fragments": [],
        "audit_evidence": [{"timestamp": now}],
        "collision_candidates": [],
        "synthesis_method": spec["synthesis_method"],
        "source_data_type": spec["source_data_type"],
        "trigger_keywords": list(spec["trigger_keywords"]),
        "tags": ["paper_harvest", candidate.arxiv_id],
        "description": f"From arXiv {candidate.arxiv_id} — {candidate.title[:120]}",
        "created_at": now,
        "updated_at": now,
    }
    return payload
