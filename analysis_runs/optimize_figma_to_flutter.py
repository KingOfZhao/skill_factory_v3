#!/usr/bin/env python3
"""analysis_runs/optimize_figma_to_flutter.py

Run the v3 ContentOptimizer on the SkillNode produced by
``analyze_figma_to_flutter.py``. Produces two artefacts:

  1. ``figma_to_flutter_skill_node_optimized.json`` — post-optimization node
  2. ``factory_optimize_report.json``                — per-patch deltas

Run:
    cd ~/Desktop/skill_factory/skill_factory_v3
    .venv/bin/python analysis_runs/optimize_figma_to_flutter.py
"""

from __future__ import annotations

import json
import sys
import time
from copy import deepcopy
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from sf3.factory import ContentOptimizer, LifecycleOrchestrator  # noqa: E402
from sf3.schema import SkillNode  # noqa: E402

OUT_DIR = ROOT / "analysis_runs"
IN_JSON = OUT_DIR / "figma_to_flutter_skill_node.json"
OUT_JSON = OUT_DIR / "figma_to_flutter_skill_node_optimized.json"
REPORT_JSON = OUT_DIR / "factory_optimize_report.json"


def _load_skill() -> SkillNode:
    if not IN_JSON.exists():
        raise SystemExit(
            f"[!] {IN_JSON} not found — run analyze_figma_to_flutter.py first."
        )
    blob = json.loads(IN_JSON.read_text(encoding="utf-8"))
    # Stored payload = full analysis; the SkillNode sits under ``skill_node``.
    sk_payload = blob.get("skill_node", blob)
    return SkillNode(**sk_payload)


def main() -> int:
    skill = _load_skill()

    before_snapshot = {
        "id": skill.id,
        "validation_score": skill.validation_score,
        "signal_weight": skill.signal_weight,
        "description": skill.description,
        "description_len": len(skill.description),
        "trigger_keywords": list(skill.trigger_keywords),
        "tags": list(skill.tags),
        "collision_candidates": list(skill.collision_candidates),
        "content_has_quant_marker": any(
            m in skill.content.lower()
            for m in ("psnr", "ssim", "≥", ">=", "阈值", "threshold", "ms")
        ),
        "verification_log": skill.symbolic_logic.verification_log,
        "pre_keys": list(skill.symbolic_logic.pre.keys()),
        "post_keys": list(skill.symbolic_logic.post.keys()),
    }

    # Run the factory's deep optimizer (content + signal).
    orch = LifecycleOrchestrator()
    started = time.perf_counter()
    orch.optimize(skill, deep=True)
    elapsed_ms = (time.perf_counter() - started) * 1000.0
    report = skill.__dict__.pop("last_optimization_report", None)

    after_snapshot = {
        "id": skill.id,
        "validation_score": skill.validation_score,
        "signal_weight": skill.signal_weight,
        "description": skill.description,
        "description_len": len(skill.description),
        "trigger_keywords": list(skill.trigger_keywords),
        "tags": list(skill.tags),
        "collision_candidates": list(skill.collision_candidates),
        "content_has_quant_marker": any(
            m in skill.content.lower()
            for m in ("psnr", "ssim", "≥", ">=", "阈值", "threshold", "ms")
        ),
        "verification_log": skill.symbolic_logic.verification_log,
        "pre_keys": list(skill.symbolic_logic.pre.keys()),
        "post_keys": list(skill.symbolic_logic.post.keys()),
    }

    OUT_JSON.write_text(
        json.dumps(json.loads(skill.model_dump_json()), indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    payload = {
        "elapsed_ms": elapsed_ms,
        "before": before_snapshot,
        "after": after_snapshot,
        "optimizer": report.to_dict() if report else None,
    }
    REPORT_JSON.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False, default=str),
        encoding="utf-8",
    )

    # ── console pretty-print ─────────────────────────────────────────────
    print("═" * 70)
    print(f"  ContentOptimizer  —  {skill.id}")
    print("═" * 70)
    print(f"  elapsed          : {elapsed_ms:.2f} ms")
    if report:
        print(f"  patches applied  : {len(report.proposals_applied)}")
        print(f"  validation_score : {report.before_score:.4f} → {report.after_score:.4f}   "
              f"(Δ {report.improvement:+.4f})")
        print(f"  iterations       : {report.iterations}")
        print("─" * 70)
        for i, p in enumerate(report.proposals_applied, 1):
            before = str(p.before)
            after  = str(p.after)
            if len(before) > 50:
                before = before[:47] + "..."
            if len(after) > 50:
                after = after[:47] + "..."
            print(f"  #{i:02d}  {p.rule:32s} field={p.field:22s} Δ={p.delta_score:+.4f}")
            print(f"         note: {p.note}")
            print(f"         before: {before}")
            print(f"         after : {after}")
    print("─" * 70)
    print(f"  saved: {OUT_JSON.relative_to(ROOT)}")
    print(f"  saved: {REPORT_JSON.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
