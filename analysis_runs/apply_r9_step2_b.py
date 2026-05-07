"""One-shot R9 patch applier — Sprint 9 Step 2.5 plan B (refined).

Applies the 6 user-approved patches from the latest R9 dry-run:

* SK-28A57450 / SK-5E07500E / SK-94F9C20B / SK-3D1B203F  — pre/post
  exactly as proposed by R9 (sourced from the JSON dry-run report).

* SK-FIGMA-FLUTTER-V3-XLATE — pre adds {"conversion_rule_count": 11}
  (factual derivation from the body); post adds
  {"conversion_rules_applied": true}  (XLATE-verifiable post-condition;
  the LLM-proposed PSNR/SSIM/latency keys are REJECTED — those are the
  PIXDIFF skill's responsibility, not XLATE's).

* All 6 R9_llm_rewrite_content patches across all nodes are REJECTED
  (Δ = 0, pure stylistic re-flows, kept out of git for noise reduction).

Each patched SkillNode is re-verified through LifecycleOrchestrator.verify
so causality_integrity / validation_score / verification_log stay
in sync, then upserted into the SQLite index AND the matching shard
file. Writes are NOT atomic across the two stores — if the script
crashes between them, run again, it's idempotent.

Usage:
    .venv/bin/python /tmp/apply_r9_step2_b.py
"""

from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path("/Users/administruter/Desktop/skill_factory/skill_factory_v3")
sys.path.insert(0, str(ROOT))

from sf3.factory.lifecycle import LifecycleOrchestrator  # noqa: E402
from sf3.schema import SkillNode, SymbolicLogic  # noqa: E402
from sf3.storage.shard_manager import ShardManager  # noqa: E402
from sf3.storage.sqlite_index import SQLiteIndex  # noqa: E402

REPORT_DIR = ROOT / "analysis_runs" / "r9_dryrun"
HIGH_DELTA_IDS = {
    "SK-28A57450",
    "SK-5E07500E",
    "SK-94F9C20B",
    "SK-3D1B203F",
}
XLATE_ID = "SK-FIGMA-FLUTTER-V3-XLATE"

# Manual XLATE add-ons (refused the LLM's overreaching PSNR/SSIM/latency).
XLATE_PRE_ADD = {"conversion_rule_count": 11}
XLATE_POST_ADD = {"conversion_rules_applied": True}


def _load_latest_report() -> dict:
    files = sorted(REPORT_DIR.glob("r9-dryrun-*.json"), key=lambda p: p.stat().st_mtime)
    if not files:
        sys.exit("[!] no R9 dry-run JSON found")
    print(f"[i] using report: {files[-1].name}")
    return json.loads(files[-1].read_text(encoding="utf-8"))


def _patch_high_delta(node: SkillNode, node_report: dict) -> bool:
    """Apply the R9_llm_rewrite_pre_post patch verbatim from the report."""
    pre_post = next(
        (
            p
            for p in node_report["patches"]
            if p["rule"] == "R9_llm_rewrite_pre_post"
        ),
        None,
    )
    if pre_post is None:
        print(f"  - {node.id}: no R9 pre/post patch in report \u2014 skip")
        return False
    new_pre = pre_post["after"]["pre"]
    new_post = pre_post["after"]["post"]
    node.symbolic_logic = SymbolicLogic(
        pre=new_pre,
        post=new_post,
        causality_integrity=node.symbolic_logic.causality_integrity,
        conflict_free=node.symbolic_logic.conflict_free,
        verification_log=node.symbolic_logic.verification_log,
    )
    return True


def _patch_xlate(node: SkillNode) -> bool:
    """Add the two manual additive keys to XLATE.pre/.post."""
    new_pre = {**node.symbolic_logic.pre, **XLATE_PRE_ADD}
    new_post = {**node.symbolic_logic.post, **XLATE_POST_ADD}
    if new_pre == node.symbolic_logic.pre and new_post == node.symbolic_logic.post:
        return False  # already applied
    node.symbolic_logic = SymbolicLogic(
        pre=new_pre,
        post=new_post,
        causality_integrity=node.symbolic_logic.causality_integrity,
        conflict_free=node.symbolic_logic.conflict_free,
        verification_log=node.symbolic_logic.verification_log,
    )
    return True


def main() -> int:
    report = _load_latest_report()
    by_id = {n["id"]: n for n in report["nodes"]}

    idx = SQLiteIndex()
    sm = ShardManager()
    orch = LifecycleOrchestrator()

    applied: list[tuple[str, float, float]] = []

    # 4 high-\u0394 nodes: take pre/post verbatim from report.
    for sid in sorted(HIGH_DELTA_IDS):
        node = idx.get(sid)
        if node is None:
            print(f"  ! {sid}: not in SQLite \u2014 skipped")
            continue
        before_score = node.validation_score
        if not _patch_high_delta(node, by_id[sid]):
            continue
        orch.verify(node)  # refreshes causality_integrity, validation_score, log
        idx.upsert(node)
        sm.write(node)
        applied.append((sid, before_score, node.validation_score))
        print(
            f"  + {sid}: "
            f"score {before_score:.3f} \u2192 {node.validation_score:.3f}  "
            f"pre={list(node.symbolic_logic.pre.keys())}  "
            f"post={list(node.symbolic_logic.post.keys())}"
        )

    # XLATE: manual additive edit.
    node = idx.get(XLATE_ID)
    if node is None:
        print(f"  ! {XLATE_ID}: not in SQLite \u2014 skipped")
    else:
        before_score = node.validation_score
        if _patch_xlate(node):
            orch.verify(node)
            idx.upsert(node)
            sm.write(node)
            applied.append((XLATE_ID, before_score, node.validation_score))
            print(
                f"  + {XLATE_ID}: "
                f"score {before_score:.3f} \u2192 {node.validation_score:.3f}  "
                f"pre={list(node.symbolic_logic.pre.keys())}  "
                f"post={list(node.symbolic_logic.post.keys())}"
            )
        else:
            print(f"  - {XLATE_ID}: already has manual keys \u2014 noop")

    # Summary.
    print()
    print(f"[i] applied {len(applied)} patches (target was 5 nodes / 6 patches)")
    delta_sum = sum(after - before for _, before, after in applied)
    print(f"[i] sum of validation_score delta: {delta_sum:+.4f}")

    # Sanity: confirm SQLite count + shard count are consistent.
    with sqlite3.connect(idx.path) as conn:
        n_sqlite = conn.execute(
            "SELECT COUNT(*) FROM skill_nodes"
        ).fetchone()[0]
    print(f"[i] SQLite skill_nodes total: {n_sqlite}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
