#!/usr/bin/env python3
"""analysis_runs/deepseek_v4_demo/demo.py

End-to-end DeepSeek-V4-flash smoke for sf3:
1. Confirm `DeepSeekProvider` is wired to deepseek-v4-flash.
2. Send a chat prompt; print the V4 reasoning_content + final content.
3. Score a relevance prompt (uses the V4-aware max_tokens=256 path).
4. Generate a SkillNode that uses the real provider for downstream LLM steps.
5. Verify + optimize (deep) and dump the artefact.

Run with:
  set -a; source ~/.skill_factory/deepseek.env; set +a
  .venv/bin/python analysis_runs/deepseek_v4_demo/demo.py
"""
from __future__ import annotations

import json
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from sf3.factory import LifecycleOrchestrator  # noqa: E402
from sf3.llm.base import Message  # noqa: E402
from sf3.llm.deepseek import DeepSeekProvider  # noqa: E402
from sf3.schema import (  # noqa: E402
    AuditEvidence,
    SymbolicLogic,
    validate_or_waste,
)

OUT = Path(__file__).resolve().parent


def section(title: str) -> None:
    print()
    print("─" * 72)
    print(f"  {title}")
    print("─" * 72)


def main() -> int:
    p = DeepSeekProvider()
    if p._mock is not None:
        print("[!] DEEPSEEK_API_KEY not set — provider falling back to mock.")
        return 1

    section(f"1. provider = deepseek model = {p.model}")
    print(f"  base_url      : {p.base_url}")
    print(f"  health_check  : {p.health_check()}")
    print(f"  balance (CNY) : {p.balance():.2f}")

    section("2. chat round-trip (V4 reasoning model)")
    t0 = time.perf_counter()
    r = p.chat(
        [
            Message(
                role="system",
                content="You are a terse engineer. Reply in <= 25 tokens.",
            ),
            Message(
                role="user",
                content=(
                    "What is the single biggest reason a SkillNode's "
                    "validation_score might cap at 0.91 in skill_factory_v3?"
                ),
            ),
        ],
        max_tokens=256,
    )
    elapsed = (time.perf_counter() - t0) * 1000
    print(f"  elapsed       : {elapsed:.0f} ms")
    print(f"  finish_reason : {r.finish_reason}")
    print(f"  prompt_tokens : {r.prompt_tokens}")
    print(f"  reply_tokens  : {r.completion_tokens}")
    print(f"  text          :")
    for line in r.text.splitlines() or [r.text]:
        print(f"    {line}")

    section("3. score prompt (V4-aware max_tokens=256 path)")
    t0 = time.perf_counter()
    s = p.score(
        "Rate this paper's relevance to skill_factory_v3 on a 0-10 scale: "
        "'Subgraph collision detection in agentic skill graphs'.",
        scale=(0.0, 10.0),
    )
    print(f"  score         : {s:.2f} / 10")
    print(f"  elapsed       : {(time.perf_counter()-t0)*1000:.0f} ms")

    section("4. generate a real SkillNode using real LLM")
    now = datetime.utcnow()
    payload = {
        "id": "SK-DEMO-DSV4FLASH",
        "content": (
            "Build a deepseek-v4-flash backed skill that ingests a paper "
            "abstract and emits a SkillNode with pre/post conditions."
        ),
        "neural_repr": p.embed(
            "deepseek-v4-flash backed paper-to-skill", dim=384
        ),
        "symbolic_logic": SymbolicLogic(
            pre={
                "input_text": "<paper abstract>",
                "max_input_tokens": 4096,
                "model": p.model,
            },
            post={
                "skill_node_pre_keys": ">=2",
                "skill_node_post_keys": ">=2",
                "validation_score": ">=0.85",
                "side_effects": "none",
            },
        ).model_dump(),
        "validation_score": 0.0,
        "signal_weight": 0.7,
        "emergence_potential": 0.6,
        "domain_centrality": 0.0,
        "rvf_fragments": [],
        "audit_evidence": [
            AuditEvidence(
                timestamp=now,
                routing_decision="deepseek_v4_flash_demo",
                feature_extraction_log=f"real LLM probe; balance={p.balance():.2f}",
                weight_computation=0.7,
            ).model_dump()
        ],
        "collision_candidates": [],
        "synthesis_method": "manual",
        "source_data_type": "user_instruction",
        "trigger_keywords": [
            "deepseek", "v4", "reasoning", "paper", "skill",
        ],
        "tags": ["atom", "deepseek-v4-flash", "real-llm-demo"],
        "description": "Demo SkillNode generated against the real DeepSeek-V4-flash API.",
        "created_at": now,
        "updated_at": now,
    }
    outcome = validate_or_waste(payload)
    if not hasattr(outcome, "id"):
        print("[!] payload demoted to waste:", outcome)
        return 2
    print(f"  built skill   : {outcome.id}")
    print(f"  pre keys      : {len(outcome.symbolic_logic.pre)}")
    print(f"  post keys     : {len(outcome.symbolic_logic.post)}")

    section("5. verify (real DeepSeek-V4 calls)")
    orch = LifecycleOrchestrator()
    causality = orch.verify(outcome)
    print(f"  causality     : {causality['score']:.4f}")
    print(f"  conflict_free : {causality['conflict_free']}")
    print(f"  log           : {causality['log']}")

    section("6. optimize --deep (factory ContentOptimizer + LLM)")
    before = outcome.validation_score
    orch.optimize(outcome, deep=True)
    rep = outcome.__dict__.pop("last_optimization_report", None)
    print(f"  validation    : {before:.4f} -> {outcome.validation_score:.4f}")
    if rep:
        print(f"  patches       : {len(rep.proposals_applied)}")
        for q in rep.proposals_applied:
            print(f"    · {q.rule:32s} field={q.field:20s} Δ={q.delta_score:+.4f}")

    out_path = OUT / "skill_node.json"
    out_path.write_text(outcome.model_dump_json(indent=2), encoding="utf-8")

    log_path = OUT / "demo_log.json"
    log_path.write_text(
        json.dumps(
            {
                "ran_at": datetime.utcnow().isoformat(timespec="seconds") + "Z",
                "model": p.model,
                "balance_cny": p.balance(),
                "skill_id": outcome.id,
                "validation_score": outcome.validation_score,
                "score_relevance_test": s,
                "chat_finish_reason": r.finish_reason,
                "chat_prompt_tokens": r.prompt_tokens,
                "chat_reply_tokens": r.completion_tokens,
            },
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    print()
    print(f"[+] wrote {out_path.relative_to(ROOT)}")
    print(f"[+] wrote {log_path.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
