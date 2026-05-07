"""Sprint 9 Step 3 — reflect end-to-end smoke on SK-28A57450.

Validates four invariants the user listed before going to Step 3.5:

  1. ReflectReport field completeness
       - rollback_triggered, are_edges_written, r9_applied,
         optimize_patches present and well-typed
       - report file actually lands under analysis_runs/reflect_reports/
         (and inside that, payload round-trips through model_validate_json)

  2. attention_residual_weight stability
       - reflect writes ARW into the in-process edge store
       - subsequent run_are with the same corpus must NOT zero or
         otherwise dramatically rewrite those weights
       - max(|arw_after_reflect - arw_after_arerun|) printed

  3. Once-per-optimize gate intact inside reflect
       - reflect(deep_llm=True) → R9 LLM provider call count must be ≤ 2
         (one R9_llm_rewrite_content + one R9_llm_rewrite_pre_post,
         both gated by the once-per-optimize cap from Step 2)

  4. Rollback safety net (real SQLite SkillNode)
       - patch validate_causality to force a regression
       - reflect() must set rollback_triggered=True
       - the in-memory node is restored from snapshot
       - SQLite stays untouched (the CLI is what writes; reflect()
         only mutates the in-memory node)

This script is one-shot (kept under /tmp by intent). It backs up
~/.skill_factory before any operation and restores from the backup
between steps so each verification is hermetic.
"""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import sys
from pathlib import Path
from unittest.mock import patch

ROOT = Path("/Users/administruter/Desktop/skill_factory/skill_factory_v3")
sys.path.insert(0, str(ROOT))

from sf3.caf.are_pipeline import (  # noqa: E402
    get_edge_store,
    reset_edge_store,
    run_are,
)
from sf3.factory import LifecycleOrchestrator  # noqa: E402
from sf3.schema import SkillNode, WasteCorpusEntry  # noqa: E402


class _LLMResp:
    """Minimal stub matching the .text attr the rewriter consumes."""

    def __init__(self, text: str) -> None:
        self.text = text
from sf3.storage.shard_manager import ShardManager  # noqa: E402
from sf3.storage.sqlite_index import SQLiteIndex  # noqa: E402

TARGET_ID = "SK-28A57450"
HOME = Path.home() / ".skill_factory"
BACKUP_TAG = "preReflectSmoke"


def section(title: str) -> None:
    print("\n" + "=" * 70 + "\n" + title + "\n" + "=" * 70)


def take_backup() -> None:
    """Backup ~/.skill_factory/{index.sqlite,shards/} before mutating."""
    src_db = HOME / "index.sqlite"
    dst_db = HOME / f"index.sqlite.{BACKUP_TAG}.bak"
    if not dst_db.exists():
        shutil.copy2(src_db, dst_db)
    src_sh = HOME / "shards"
    dst_sh = HOME / f"shards.{BACKUP_TAG}.bak"
    if not dst_sh.exists():
        shutil.copytree(src_sh, dst_sh)


def restore_backup() -> None:
    """Restore from backup so each verification step is hermetic."""
    shutil.copy2(HOME / f"index.sqlite.{BACKUP_TAG}.bak", HOME / "index.sqlite")
    if (HOME / "shards").exists():
        shutil.rmtree(HOME / "shards")
    shutil.copytree(HOME / f"shards.{BACKUP_TAG}.bak", HOME / "shards")


def _load_corpus(idx: SQLiteIndex) -> tuple[list[SkillNode], list[WasteCorpusEntry]]:
    with sqlite3.connect(idx.path) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT payload_json FROM skill_nodes ORDER BY signal_weight DESC"
        ).fetchall()
        nodes = [SkillNode(**json.loads(r["payload_json"])) for r in rows]
        try:
            w_rows = conn.execute(
                "SELECT payload_json FROM waste_corpus"
            ).fetchall()
            waste = [
                WasteCorpusEntry(**json.loads(r["payload_json"])) for r in w_rows
            ]
        except sqlite3.OperationalError:
            waste = []
    return nodes, waste


# ── 0. Backup ──────────────────────────────────────────────────────────
take_backup()
print(f"[i] backup tag = {BACKUP_TAG}")
print(f"    {HOME}/index.sqlite.{BACKUP_TAG}.bak")
print(f"    {HOME}/shards.{BACKUP_TAG}.bak/")

idx = SQLiteIndex()
sm = ShardManager()
orch = LifecycleOrchestrator()
results: dict[str, bool] = {}


# =====================================================================
# 1. ReflectReport field completeness
# =====================================================================
section("1. ReflectReport field completeness")
restore_backup()
node = idx.get(TARGET_ID)
assert node is not None, f"{TARGET_ID} missing from SQLite — aborting smoke."
print(
    f"  node before: score={node.validation_score:.3f}, "
    f"pre={list(node.symbolic_logic.pre.keys())}"
)
corpus, waste = _load_corpus(idx)
reset_edge_store()
report = orch.reflect(node, deep_llm=False, run_are=True, are_corpus=corpus, are_waste=waste)
report_dict = report.model_dump()

expected = [
    "skill_id",
    "shallow",
    "deep_llm",
    "are_ran",
    "before_validation_score",
    "after_validation_score",
    "optimize_iterations",
    "optimize_patches",
    "optimize_improvement",
    "are_report",
    "are_edges_written",
    "r9_applied",
    "rollback_triggered",
    "rollback_reason",
    "notes",
]
missing = [f for f in expected if f not in report_dict]
print(f"  expected fields: {len(expected)}, missing: {missing}")
results["1.fields"] = not missing
print(f"  rollback_triggered  : {report.rollback_triggered}")
print(f"  are_edges_written   : {report.are_edges_written}")
print(f"  r9_applied          : {report.r9_applied}")
print(f"  optimize_patches    : {len(report.optimize_patches)} items")
print(f"  are_report.inputs   : {report.are_report.inputs if report.are_report else 'None'}")

# Round-trip persistence check.
report_dir = ROOT / "analysis_runs" / "reflect_reports"
report_dir.mkdir(parents=True, exist_ok=True)
out_path = report_dir / f"smoke-1-fields-{TARGET_ID}.json"
out_path.write_text(report.model_dump_json(indent=2), encoding="utf-8")
from sf3.schema import ReflectReport  # noqa: E402

reloaded = ReflectReport.model_validate_json(out_path.read_text(encoding="utf-8"))
print(f"  round-trip persist: {out_path.name} → re-loaded OK")
results["1.persist"] = (
    reloaded.skill_id == report.skill_id
    and reloaded.rollback_triggered == report.rollback_triggered
    and reloaded.are_edges_written == report.are_edges_written
)


# =====================================================================
# 2. attention_residual_weight stability
# =====================================================================
section("2. attention_residual_weight stability")
restore_backup()
reset_edge_store()
corpus, waste = _load_corpus(idx)
node = idx.get(TARGET_ID)

# Step 2a: reflect with ARE round.
report = orch.reflect(node, run_are=True, are_corpus=corpus, are_waste=waste)
arw_after_reflect: dict[tuple[str, str], float] = {
    k: e.attention_residual_weight for k, e in get_edge_store().items()
}
print(f"  after reflect: {len(arw_after_reflect)} edges")

# Step 2b: same process, run another `run_are` over (a fresh load of) the
# corpus — this is the "reflect 后再跑 sf3 are run" smoke the user asked
# about. Edge store is NOT reset between the two calls.
corpus_v2, waste_v2 = _load_corpus(idx)
ar_round2 = run_are(corpus_v2, waste=waste_v2)
arw_after_arerun: dict[tuple[str, str], float] = {
    k: e.attention_residual_weight for k, e in get_edge_store().items()
}
print(
    f"  after follow-up run_are: {len(arw_after_arerun)} edges  "
    f"(visited={ar_round2.edges_visited}, "
    f"created={ar_round2.edges_created}, updated={ar_round2.edges_updated})"
)
common = set(arw_after_reflect) & set(arw_after_arerun)
disappeared = set(arw_after_reflect) - set(arw_after_arerun)
new_edges = set(arw_after_arerun) - set(arw_after_reflect)
zeroed = [k for k in common if arw_after_arerun[k] == 0.0]
max_diff = (
    max(abs(arw_after_reflect[k] - arw_after_arerun[k]) for k in common)
    if common
    else 0.0
)
print(f"  common edges: {len(common)}, disappeared: {len(disappeared)}, new: {len(new_edges)}")
print(f"  zeroed (= 0.0) common edges: {len(zeroed)}")
print(f"  max |arw_after_reflect - arw_after_arerun|: {max_diff:.6e}")
# Stability criterion: no edge was zeroed by the follow-up run_are, and
# the deterministic recomputation differs by less than 1e-6 (the
# bookkeeping noop threshold is 1e-9, so any difference would be
# numerical wobble well below 1e-6).
results["2.no_zeroed"] = not zeroed
results["2.bounded"] = max_diff < 1e-6
results["2.no_disappear"] = not disappeared


# =====================================================================
# 3. Once-per-optimize gate intact inside reflect
# =====================================================================
section("3. R9 once-per-optimize gate intact inside reflect")
restore_backup()
reset_edge_store()
corpus, waste = _load_corpus(idx)
node = idx.get(TARGET_ID)

call_count = {"n": 0}


class _CountingProvider:
    """Counts every chat() invocation; returns canned strictly-additive payloads
    so the sanitiser accepts them without R9 falling back to None."""

    def chat(self, _messages, **_kw):
        call_count["n"] += 1
        # Heuristically guess from the system prompt whether this is the
        # content rule or the pre/post rule. The pre/post system prompt
        # contains the substring "pre-condition" by construction.
        msg_blob = json.dumps(_messages, ensure_ascii=False)
        if "pre-condition" in msg_blob or "post-condition" in msg_blob:
            payload = {
                "pre": {**node.symbolic_logic.pre, "smoke_pre_added": True},
                "post": {**node.symbolic_logic.post, "smoke_post_added": True},
            }
        else:
            payload = {"content": node.content + "  // smoke-touched"}
        return _LLMResp(json.dumps(payload))


# Enable R9 transiently and patch the provider factory.
prev = os.environ.get("SF3_LLM_REWRITE")
os.environ["SF3_LLM_REWRITE"] = "1"
try:
    with patch(
        "sf3.factory.llm_rewriter.get_provider", lambda: _CountingProvider()
    ):
        report = orch.reflect(
            node, deep_llm=True, run_are=False, are_corpus=corpus
        )
finally:
    if prev is None:
        os.environ.pop("SF3_LLM_REWRITE", None)
    else:
        os.environ["SF3_LLM_REWRITE"] = prev

print(f"  R9 LLM .chat() invocations: {call_count['n']}")
print(f"  R9 patches in report      : {report.r9_applied}")
results["3.cap2"] = call_count["n"] <= 2


# =====================================================================
# 4. Rollback when reverify regresses
# =====================================================================
section("4. Rollback when reverify regresses")
restore_backup()
node = idx.get(TARGET_ID)
before_score = node.validation_score
before_payload = node.model_dump_json()
print(f"  before: score={before_score:.3f}")


def _forced_low(_payload):
    return {
        "score": 0.05,
        "conflict_free": False,
        "log": "smoke-injected forced regression",
    }


with (
    patch("sf3.factory.lifecycle.validate_causality", _forced_low),
    patch("sf3.factory.content_optimizer.validate_causality", _forced_low),
):
    node = idx.get(TARGET_ID)  # re-load to start clean
    report = orch.reflect(node, run_are=False)

print(f"  rollback_triggered: {report.rollback_triggered}")
print(f"  rollback_reason   : {report.rollback_reason}")
print(f"  in-memory node score after rollback: {node.validation_score:.3f}")
print(f"  in-memory node matches snapshot: {node.model_dump_json() == before_payload}")
results["4.rollback_triggered"] = report.rollback_triggered
results["4.in_memory_restored"] = node.model_dump_json() == before_payload

# SQLite stays untouched because reflect() does NOT persist — the CLI
# is what writes, and the CLI guard `if not report.rollback_triggered`
# would have skipped the upsert. We confirm this by re-loading from disk.
sqlite_node = SQLiteIndex().get(TARGET_ID)
results["4.sqlite_untouched"] = (
    sqlite_node.model_dump_json() == before_payload
)
print(f"  SQLite SkillNode untouched: {results['4.sqlite_untouched']}")


# =====================================================================
# Final summary
# =====================================================================
section("Smoke result")
ok = True
for key, passed in results.items():
    glyph = "[\u2713]" if passed else "[X]"
    print(f"  {glyph} {key}")
    ok = ok and passed
print()
print(f"[{'PASS' if ok else 'FAIL'}] all four checkpoints {'green' if ok else 'failed'}")
restore_backup()
print("[i] restored ~/.skill_factory from backup; environment is clean.")
sys.exit(0 if ok else 1)
