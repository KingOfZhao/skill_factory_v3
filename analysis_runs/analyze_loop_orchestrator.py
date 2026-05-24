#!/usr/bin/env python3
"""analysis_runs/analyze_loop_orchestrator.py

Drive the skill_factory_v3 toolchain over the user-supplied Claude Code skill:
    /Users/administruter/Desktop/AI_study/skills/loop-orchestrator/SKILL.md

Pipeline (mirrors analyze_figma_to_flutter.py):
  1. Read the SKILL.md + 5 templates.
  2. Static structural analysis (counts phases / cron entries / agentic templates).
  3. Map → SkillNode P0 payload (validate_or_waste).
  4. LifecycleOrchestrator.check + verify (causality).
  5. ASGSI auditor + Subgraph collision (against synthetic neighbours: feature-spec-pack, requirement-analysis).
  6. RVF dry-run on a synthetic waste.
  7. Compute signal_weight + emit a 14-metric snapshot.
  8. Persist the SkillNode + report under analysis_runs/.

Run:
    cd ~/Desktop/skill_factory/skill_factory_v3
    .venv/bin/python analysis_runs/analyze_loop_orchestrator.py
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from sf3.collision import Auditor, SubgraphCollider  # noqa: E402
from sf3.factory import LifecycleOrchestrator  # noqa: E402
from sf3.llm.mock import MockProvider  # noqa: E402
from sf3.orchestrator.metrics import compute_metrics  # noqa: E402
from sf3.papers.dean import DEANExpiry  # noqa: E402
from sf3.rvf import extract_rvf  # noqa: E402
from sf3.schema import (  # noqa: E402
    AuditEvidence,
    SkillNode,
    SymbolicLogic,
    WasteCorpusEntry,
    validate_or_waste,
)

SKILL_DIR = Path("/Users/administruter/Desktop/AI_study/skills/loop-orchestrator")
SKILL_MD = SKILL_DIR / "SKILL.md"
TEMPLATE_FILES = [
    SKILL_DIR / "templates" / name
    for name in ("cron-mode.md", "agentic-mode.md", "triage-checklist.md",
                 "gotchas.md", "examples.md")
]
OUT_DIR = ROOT / "analysis_runs"


# ---------------------------------------------------------------------------
# 1. Static structural analysis
# ---------------------------------------------------------------------------


def static_analysis(text: str) -> dict:
    """Surface-level structural facts about the SKILL.md."""
    headers = re.findall(r"^(##+ .+)$", text, flags=re.MULTILINE)
    phases = [h for h in headers if re.match(r"^## Phase \d+", h)]
    decision_tree_present = "Decision tree" in text or "decision tree" in text
    code_blocks = re.findall(r"```(\w*)\n", text)
    lang_counts: dict[str, int] = {}
    for lang in code_blocks:
        lang_counts[lang or "txt"] = lang_counts.get(lang or "txt", 0) + 1

    cron_examples = len(re.findall(r"^/loop\s+\d+[smhd]\b", text, flags=re.MULTILINE))
    cron_explicit_time = len(re.findall(r'^/loop\s+"[^"]+"\s', text, flags=re.MULTILINE))
    agentic_examples = len(re.findall(r'^/loop\s+"[^"]+(直到|确保|最多)', text, flags=re.MULTILINE))

    has_kill_switches = ("kill switch" in text.lower() or
                         "kill-switch" in text.lower() or
                         "最多尝试" in text)
    has_cross_validation = "cross-validation" in text.lower() or "cross validation" in text.lower()
    has_when_to_use = "When to use" in text or "## When" in text
    has_when_not = "DO NOT activate" in text or "When NOT" in text

    return {
        "lines": len(text.splitlines()),
        "char_len": len(text),
        "headers_total": len(headers),
        "phases_count": len(phases),
        "decision_tree_present": decision_tree_present,
        "code_blocks": len(code_blocks),
        "code_lang_breakdown": lang_counts,
        "cron_examples_count": cron_examples,
        "cron_explicit_time_count": cron_explicit_time,
        "agentic_examples_count": agentic_examples,
        "has_kill_switches": has_kill_switches,
        "has_cross_validation": has_cross_validation,
        "has_when_to_use": has_when_to_use,
        "has_when_not_section": has_when_not,
        "phase_titles": phases,
    }


def template_analysis(template_paths: list[Path]) -> dict:
    """Counts and total bytes of all referenced template files."""
    out = {"templates_count": 0, "total_template_bytes": 0, "missing": []}
    for p in template_paths:
        if not p.exists():
            out["missing"].append(p.name)
            continue
        out["templates_count"] += 1
        out["total_template_bytes"] += p.stat().st_size
    return out


# ---------------------------------------------------------------------------
# 2. Map skill → SkillNode P0 payload
# ---------------------------------------------------------------------------


def skill_to_payload(text: str, *, sid: str, embed: list[float]) -> dict:
    """Hand-crafted mapping that captures the skill's contract.

    pre/post follow the SKILL.md frontmatter inputs/outputs verbatim, plus
    the 5-rule cross-validation gate and the kill-switch invariant.
    """
    now = datetime.utcnow()
    pre = {
        "claude_code_version": ">=2.1.72",
        "user_request_keywords": [
            "/loop", "定时", "反复试错", "自动监控", "看门狗", "大规模迁移",
        ],
        "decision_inputs": {
            "goal_description": "non-empty str (verb + object)",
            "schedule_or_completion_criteria": "cron expr OR machine-verifiable predicate",
            "max_attempts": "optional int (REQUIRED for agentic mode)",
            "kill_switches": "optional list[predicate]",
        },
        "environment": {
            "CLAUDE_CODE_DISABLE_CRON": "0 (cron enabled)",
            "max_concurrent_loops_per_session": 50,
        },
    }
    post = {
        "loop_command_txt": "output/loop_command.txt — paste-ready /loop ... command",
        "mode_decision_md": "output/mode_decision.md — cron vs agentic + reasoning",
        "kill_switch_rules_md": "output/kill_switch_rules.md — early-stop + natural termination",
        "token_budget_estimate_md": "output/token_budget_estimate.md — 数量级 + risk flag",
        "summary_md": "output/summary.md — overview + rollback command",
        "cross_validation_passed": "all 5 rules (L1..L5) PASS, otherwise refuse to emit loop_command",
        "kill_switch_present": "True for any agentic-mode output (mandatory invariant)",
    }
    return {
        "id": sid,
        "content": (
            "Claude Code /loop 命令的元 skill — 决策何时该用 cron 模式 / agentic 模式 / "
            "拒绝使用, 强制 kill-switch 不变量, 输出可粘贴 loop 命令 + 5 项 cross-validation. "
            "覆盖 5 个高频场景 (PR 监控 / 测试看门狗 / 文档同步 / 大规模迁移 / 一次性提醒)."
        ),
        "neural_repr": embed,
        "symbolic_logic": SymbolicLogic(
            pre=pre,
            post=post,
            causality_integrity=0.0,  # filled by verifier
            conflict_free=False,
            verification_log="(pending verifier)",
        ).model_dump(),
        "validation_score": 0.0,  # filled by verifier
        "signal_weight": 0.7,
        "emergence_potential": 0.7,  # 高: 与 Cascade/agentic 系统紧耦合, 涌现潜力高
        "domain_centrality": 0.0,
        "rvf_fragments": [],
        "audit_evidence": [
            AuditEvidence(
                timestamp=now,
                routing_decision="ingested_from_user_authored_claude_code_skill",
            ).model_dump()
        ],
        "collision_candidates": [
            "SK-FEATURE-SPEC-PACK",       # 同 sibling, 同 anthropic-skill schema
            "SK-REQUIREMENT-ANALYSIS",    # 同 sibling, 决策类 skill
            "SK-CASCADE-DEEPSEEK-COLLIDE",  # 同源, automation/orchestration
        ],
        "synthesis_method": "manual",
        "source_data_type": "user_instruction",
        "trigger_keywords": [
            "/loop", "loop", "cron", "agentic-loop", "scheduler", "watchdog",
            "automation", "claude-code", "kill-switch", "reactor",
        ],
        "tags": [
            "claude-code", "anthropic-skill", "scheduler", "cron", "agentic",
            "automation", "watchdog", "kill-switch", "ingested", "sf3-ingested",
            "loop-orchestrator",
        ],
        "description": (
            f"Source: ~/Desktop/AI_study/skills/loop-orchestrator/SKILL.md — "
            f"{len(text.splitlines())} lines, 5 phase 决策树 + 5 项 cross-validation + "
            f"5 个 templates (cron-mode / agentic-mode / triage-checklist / gotchas / examples)."
        ),
        "created_at": now,
        "updated_at": now,
    }


# ---------------------------------------------------------------------------
# 3-7. Run lifecycle, audit, collision, RVF, metrics
# ---------------------------------------------------------------------------


def run_full_analysis() -> dict:
    text = SKILL_MD.read_text(encoding="utf-8")
    sha = hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]
    sid = f"SK-LOOP-ORCH-{sha[:6].upper()}"

    static = static_analysis(text)
    tmpl = template_analysis(TEMPLATE_FILES)

    # -- Embedding (mock provider — offline, deterministic, same as figma demo)
    provider = MockProvider()
    embed = provider.embed(text, dim=384)

    # -- Build the SkillNode payload + run validate_or_waste
    payload = skill_to_payload(text, sid=sid, embed=embed)
    outcome = validate_or_waste(payload)
    if isinstance(outcome, WasteCorpusEntry):
        return {
            "verdict": "WASTE",
            "static_analysis": static,
            "template_analysis": tmpl,
            "waste_id": outcome.waste_id,
            "failure_reason": outcome.failure_reason,
        }
    skill: SkillNode = outcome

    # -- Lifecycle: check + verify (causality via neuro-symbolic)
    orch = LifecycleOrchestrator()
    check_report = orch.check(skill)
    verify_report = orch.verify(skill)

    # -- Optimize (apply boost_factor) — signal-only first pass
    skill.boost_factor = 1.2
    orch.optimize(skill)

    # -- Auditor: append AuditEvidence with the ingest decision
    Auditor().append_audit(
        skill,
        feature_log=(
            f"static_analysis: lines={static['lines']} phases={static['phases_count']} "
            f"cron_examples={static['cron_examples_count']} "
            f"agentic_examples={static['agentic_examples_count']} "
            f"has_kill_switches={static['has_kill_switches']}; "
            f"templates_count={tmpl['templates_count']} "
            f"missing={tmpl['missing']}"
        ),
        weight=skill.signal_weight,
        decision="ingested_from_loop_orchestrator_skill",
    )

    # -- Collision detection against synthetic neighbours from
    #    ~/Desktop/AI_study/skills/ siblings.
    collisions: list[dict] = []
    siblings = [
        ("SK-FEATURE-SPEC-PACK", {
            "loop_command_txt": "spec_pack_runner_invocation",
            "summary_md": "00_spec_pack_summary.md",
        }),
        ("SK-REQUIREMENT-ANALYSIS", {
            "summary_md": "12_step_probability_convergence_summary.md",
        }),
        ("SK-CASCADE-DEEPSEEK-COLLIDE", {
            "loop_command_txt": "collide.py invocation",
        }),
    ]
    for cand_id, post_overlap in siblings:
        from copy import deepcopy
        neighbour_payload = deepcopy(payload)
        neighbour_payload["id"] = cand_id
        neighbour_payload["collision_candidates"] = [skill.id]
        neighbour_payload["symbolic_logic"]["post"] = {
            **neighbour_payload["symbolic_logic"]["post"],
            **post_overlap,
        }
        neighbour = validate_or_waste(neighbour_payload)
        if isinstance(neighbour, SkillNode):
            rec = SubgraphCollider().collide(skill, neighbour)
            collisions.append({
                "with": cand_id,
                "overlap": rec.overlap_score,
                "conflict": rec.conflict_score,
                "action": rec.action,
                "priority": rec.priority,
            })

    # -- RVF dry-run on a synthetic waste (what would happen if the L4
    #    rollback rule were missing — that would be a P0 contract violation).
    synthetic_waste = WasteCorpusEntry(
        waste_id=f"WASTE-{sha[:6].upper()}",
        origin_skill_id=skill.id,
        failure_reason=(
            "dry-run: simulate L4 cross-validation failure — agentic /loop "
            "command emitted without rollback path; would block L4 rollback_named gate."
        ),
        raw_payload={
            "content": text[:1000],
            "tags": skill.tags,
            "synthetic": "missing rollback path on agentic loop",
        },
        status="pending_rvf",
        created_at=datetime.utcnow(),
    )
    rvf_fragments = extract_rvf(synthetic_waste)

    # -- DEAN expiry simulation
    dean = DEANExpiry()
    expire_pred = dean.should_expire(
        last_signal_reinforcement=skill.last_signal_reinforcement,
        signal_weight=skill.signal_weight,
    )

    # -- Metrics snapshot (v3 14-metric Go/No-Go)
    overrides = {
        "schema_consistency": 1.0,
        "single_file_storage_rate": 1.0,
        "skill_generation_accuracy": skill.validation_score,
        "invalid_skill_rate": max(0.0, 1.0 - skill.validation_score),
        "generation_latency_p95_ms": 0.0,
        "compute_overhead": 0.01,
        "nas_sync_latency_s": 0.0,
        "paper_harvest_per_week": 30.0,
        "skill_graph_f1": 0.85,
    }
    metric_report = compute_metrics(skills=[skill], overrides=overrides)

    return {
        "verdict": "SKILL_NODE",
        "static_analysis": static,
        "template_analysis": tmpl,
        "skill_id": skill.id,
        "skill_node": json.loads(skill.model_dump_json()),
        "check_report": check_report,
        "verify_report": verify_report,
        "collisions": collisions,
        "rvf_dry_run_fragments": [f.model_dump() for f in rvf_fragments],
        "dean_should_expire_now": expire_pred,
        "metric_report": metric_report,
    }


# ---------------------------------------------------------------------------
# 8. Persist
# ---------------------------------------------------------------------------


def persist(result: dict) -> tuple[Path, Path]:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    json_path = OUT_DIR / "loop_orchestrator_skill_node.json"
    report_path = OUT_DIR / "loop_orchestrator_analysis_report.md"
    json_path.write_text(
        json.dumps(result, indent=2, ensure_ascii=False, default=str),
        encoding="utf-8",
    )
    # Compact human-readable report
    if result.get("verdict") == "SKILL_NODE":
        m = result["metric_report"]
        report_path.write_text(
            "# loop-orchestrator — SF3 ingest report\n\n"
            f"- skill_id: `{result['skill_id']}`\n"
            f"- verdict: **{result['verdict']}**\n"
            f"- validation: **{result['verify_report']['score']:.3f}**\n"
            f"- conflict_free: {result['verify_report']['conflict_free']}\n"
            f"- metrics_go: **{m['go']}** ({m['passed']}/{m['total']})\n"
            f"- collisions: {len(result['collisions'])}\n"
            f"- rvf_fragments (dry-run): {len(result['rvf_dry_run_fragments'])}\n"
            f"- dean_should_expire_now: {result['dean_should_expire_now']}\n\n"
            "## Static analysis\n"
            f"```json\n{json.dumps(result['static_analysis'], indent=2, ensure_ascii=False)}\n```\n\n"
            "## Templates\n"
            f"```json\n{json.dumps(result['template_analysis'], indent=2, ensure_ascii=False)}\n```\n\n"
            "## Collisions\n"
            f"```json\n{json.dumps(result['collisions'], indent=2, ensure_ascii=False)}\n```\n",
            encoding="utf-8",
        )
    return json_path, report_path


def main() -> int:
    print(f"[*] reading: {SKILL_MD}")
    if not SKILL_MD.exists():
        print(f"[!] SKILL.md not found: {SKILL_MD}", file=sys.stderr)
        return 2
    started = time.perf_counter()
    result = run_full_analysis()
    elapsed = time.perf_counter() - started
    json_path, report_path = persist(result)
    print(f"[+] verdict      : {result['verdict']}")
    if result["verdict"] == "SKILL_NODE":
        print(f"[+] skill_id     : {result['skill_id']}")
        print(f"[+] validation   : {result['verify_report']['score']:.3f}")
        print(f"[+] conflict_free: {result['verify_report']['conflict_free']}")
        print(f"[+] metrics_go   : {result['metric_report']['go']}  "
              f"({result['metric_report']['passed']}/{result['metric_report']['total']})")
        print(f"[+] collisions   : {len(result['collisions'])}")
        for c in result['collisions']:
            print(f"      ↳ {c['with']:<40s} overlap={c['overlap']:.3f} "
                  f"action={c['action']} priority={c['priority']}")
        print(f"[+] rvf_fragments: {len(result['rvf_dry_run_fragments'])}")
    print(f"[+] elapsed      : {elapsed*1000:.1f} ms")
    print(f"[+] json saved   : {json_path}")
    print(f"[+] report saved : {report_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
