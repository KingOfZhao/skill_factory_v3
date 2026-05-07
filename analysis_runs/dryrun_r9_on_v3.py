"""Sprint 9 Step 2.5 — R9 dry-run on every SkillNode currently in the index.

Reads every SkillNode out of ``~/.skill_factory/index.sqlite``, re-runs the
deep optimizer with ``SF3_LLM_REWRITE=1`` (R9 active), captures the
patches applied by the hill-climb, and writes:

* ``analysis_runs/r9_dryrun/r9-dryrun-<ISO>.json`` — machine-readable
  dump containing **before / after** for every accepted patch.
* ``analysis_runs/r9_dryrun/r9-dryrun-<ISO>.md``   — human-readable diff
  for the user to review.

The script never persists. It only mutates an in-memory copy and prints.
The user must then either (a) re-run with ``--apply`` to commit the
patches back to the SQLite index + shards, or (b) edit / drop them.
"""

from __future__ import annotations

import argparse
import copy
import json
import os
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sf3.factory import LifecycleOrchestrator  # noqa: E402
from sf3.factory.content_optimizer import (  # noqa: E402
    DEFAULT_RULES,
    LLM_REWRITE_RULES,
    ContentOptimizer,
)
from sf3.schema import SkillNode  # noqa: E402
from sf3.storage.sqlite_index import SQLiteIndex  # noqa: E402

REPORT_DIR = ROOT / "analysis_runs" / "r9_dryrun"


def _load_all_nodes() -> list[SkillNode]:
    idx = SQLiteIndex()
    with sqlite3.connect(idx.path) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT payload_json FROM skill_nodes ORDER BY signal_weight DESC"
        ).fetchall()
    return [SkillNode(**json.loads(r["payload_json"])) for r in rows]


def _diff_summary(before: object, after: object, *, max_chars: int = 240) -> str:
    """Compact one-line summary suitable for the markdown report."""
    bs = json.dumps(before, ensure_ascii=False) if not isinstance(before, str) else before
    as_ = json.dumps(after, ensure_ascii=False) if not isinstance(after, str) else after
    if len(bs) > max_chars:
        bs = bs[: max_chars - 1] + "…"
    if len(as_) > max_chars:
        as_ = as_[: max_chars - 1] + "…"
    return f"  before: {bs}\n  after : {as_}"


def _process(node: SkillNode) -> dict:
    """Run the deep optimizer with R9 on a copy of ``node`` and capture
    everything for the dry-run report."""
    before_score = node.validation_score
    before_signal = node.signal_weight
    snapshot = node.model_dump(mode="json")  # ISO-stringify datetimes

    # Run the verify pass first so symbolic_logic.causality_integrity
    # mirrors what `optimize` will see in the live pipeline.
    LifecycleOrchestrator().verify(node)

    rules = DEFAULT_RULES + LLM_REWRITE_RULES
    report = ContentOptimizer(rules=rules).optimize(node)

    patches: list[dict] = []
    # The PatchProposal records its before/after at apply time, so we just
    # surface them directly (truncated for the markdown report; full payload
    # in the JSON file).
    for p in report.proposals_applied:
        patches.append(
            {
                "rule": p.rule,
                "field": p.field,
                "delta_score": p.delta_score,
                "note": p.note,
                "before": p.before,
                "after": p.after,
            }
        )

    return {
        "id": node.id,
        "before_validation_score": before_score,
        "after_validation_score": node.validation_score,
        "before_signal_weight": before_signal,
        "after_signal_weight": node.signal_weight,
        "iterations": report.iterations,
        "patches": patches,
        "snapshot_before": snapshot,
        "snapshot_after": node.model_dump(mode="json"),
    }


def _r9_only(patches: list[dict]) -> list[dict]:
    return [p for p in patches if p["rule"].startswith("R9_")]


def _write_md(report: dict, path: Path) -> None:
    lines: list[str] = [
        f"# R9 dry-run report ({report['ran_at']})",
        "",
        f"- nodes processed : **{len(report['nodes'])}**",
        f"- total patches   : {report['totals']['total_patches']}",
        f"- R9 patches      : {report['totals']['r9_patches']}",
        f"- score Δ (sum)   : {report['totals']['validation_score_delta']:+.4f}",
        "",
    ]
    for n in report["nodes"]:
        r9 = _r9_only(n["patches"])
        if not r9:
            lines.extend(
                [
                    f"## {n['id']} — no R9 patches",
                    f"- score: {n['before_validation_score']:.3f} → "
                    f"{n['after_validation_score']:.3f}",
                    "",
                ]
            )
            continue
        lines.append(f"## {n['id']}")
        lines.append(
            f"- score: **{n['before_validation_score']:.3f} → "
            f"{n['after_validation_score']:.3f}** "
            f"(Δ {n['after_validation_score'] - n['before_validation_score']:+.3f})"
        )
        lines.append(f"- R9 patches: {len(r9)}")
        lines.append("")
        for i, p in enumerate(r9, 1):
            lines.append(
                f"### {i}. `{p['rule']}` on `{p['field']}` "
                f"(Δ {p['delta_score']:+.4f})"
            )
            lines.append(_diff_summary(p["before"], p["after"]))
            lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--limit",
        type=int,
        default=0,
        help="Cap the number of SkillNodes processed (0 = no cap).",
    )
    args = parser.parse_args()

    if not os.environ.get("DEEPSEEK_API_KEY"):
        print(
            "[!] DEEPSEEK_API_KEY is unset — R9 will fall back to the mock "
            "provider and produce no rewrites. Source ~/.skill_factory/deepseek.env first."
        )
    os.environ["SF3_LLM_REWRITE"] = "1"

    REPORT_DIR.mkdir(parents=True, exist_ok=True)

    nodes = _load_all_nodes()
    if args.limit > 0:
        nodes = nodes[: args.limit]
    print(f"[i] loaded {len(nodes)} SkillNode(s) for R9 dry-run")

    results: list[dict] = []
    total_patches = 0
    r9_patches = 0
    score_delta_sum = 0.0
    for node in nodes:
        # Mutate a deep copy so the original SQLite-loaded SkillNode is
        # untouched (this is what makes the run a dry-run).
        n_copy = SkillNode(**copy.deepcopy(node.model_dump()))
        out = _process(n_copy)
        results.append(out)
        total_patches += len(out["patches"])
        r9_patches += len(_r9_only(out["patches"]))
        score_delta_sum += (
            out["after_validation_score"] - out["before_validation_score"]
        )
        print(
            f"  {out['id']:34s}  score "
            f"{out['before_validation_score']:.3f} → "
            f"{out['after_validation_score']:.3f}   "
            f"R9 patches: {len(_r9_only(out['patches']))}"
        )

    iso = datetime.utcnow().strftime("%Y%m%dT%H%M%S")
    json_path = REPORT_DIR / f"r9-dryrun-{iso}.json"
    md_path = REPORT_DIR / f"r9-dryrun-{iso}.md"
    payload = {
        "ran_at": datetime.utcnow().isoformat() + "Z",
        "totals": {
            "nodes": len(results),
            "total_patches": total_patches,
            "r9_patches": r9_patches,
            "validation_score_delta": score_delta_sum,
        },
        "nodes": results,
    }
    def _json_default(obj):
        if isinstance(obj, datetime):
            return obj.isoformat() + "Z"
        raise TypeError(f"not JSON serialisable: {type(obj).__name__}")

    json_path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False, default=_json_default),
        encoding="utf-8",
    )
    _write_md(payload, md_path)
    print(f"\n[✓] JSON report -> {json_path}")
    print(f"[✓] MD   report -> {md_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
