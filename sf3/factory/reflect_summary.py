"""Render a `reflect --all` batch summary as markdown.

Kept separate from `lifecycle.py` so the orchestrator stays free of
presentation concerns. The rendering logic only consumes the dict
shape produced by :meth:`LifecycleOrchestrator.reflect_batch`.
"""

from __future__ import annotations

from typing import Any


def render_summary_md(summary: dict[str, Any]) -> str:
    """Return a human-readable markdown report for one batch."""
    bid = summary["batch_id"]
    started = summary["started_at"]
    finished = summary["finished_at"]
    total_s = summary["total_duration_ms"] / 1000.0
    n = summary["node_count"]

    mode_bits: list[str] = []
    if summary["shallow"]:
        mode_bits.append("shallow")
    else:
        mode_bits.append("deep")
        if summary["run_are"]:
            mode_bits.append("ARE")
        if summary["deep_llm"]:
            mode_bits.append("R9")
    mode = " + ".join(mode_bits)

    lines: list[str] = []
    lines.append(f"# `sf3 skill reflect --all` — batch `{bid}`")
    lines.append("")
    lines.append(f"- **Started**:  {started}")
    lines.append(f"- **Finished**: {finished}")
    lines.append(f"- **Duration**: {total_s:.2f} s ({summary['total_duration_ms']:.0f} ms)")
    lines.append(f"- **Mode**:     {mode}")
    lines.append(f"- **Ordering**: {summary['ordering']}")
    lines.append(
        f"- **Corpus**:   {summary['are_corpus_size']} SkillNode(s) "
        f"(limit={summary['limit'] or 'none'})"
    )
    lines.append(f"- **Reports**:  {n}  /  Errors: {len(summary['errors'])}")
    lines.append("")
    lines.append(
        "> **ARE corpus = batch-start snapshot.** SkillNode mutations from "
        "earlier reports inside this batch are NOT visible to later reports' "
        "ARE stage. ARW deltas across the batch are therefore deterministic "
        "but propagate one batch later than the optimize/score deltas. "
        "Re-run `--all` to fold this batch's writes into the next ARE round."
    )
    lines.append("")

    # Per-node table.
    lines.append("## Per-node")
    lines.append("")
    lines.append(
        "| # | skill_id | score (before → after) | Δ score | rollback | r9 | "
        "edges | duration (ms) |"
    )
    lines.append(
        "|---:|---|---|---:|:---:|---:|---:|---:|"
    )
    for i, r in enumerate(summary["reports"], 1):
        rb = "✅" if r["rollback_triggered"] else " "
        before = r["before_validation_score"]
        after = r["after_validation_score"]
        delta = after - before
        lines.append(
            f"| {i} | `{r['skill_id']}` | {before:.3f} → {after:.3f} | "
            f"{delta:+.4f} | {rb} | {r['r9_applied']} | "
            f"{r['are_edges_written']} | {r['reflect_duration_ms']:.1f} |"
        )
    lines.append("")

    # Aggregates.
    agg = summary["aggregates"]
    lines.append("## Aggregates")
    lines.append("")
    lines.append(f"- nodes processed:  **{n}**")
    lines.append(f"- Σ Δ score:        **{agg['delta_score_total']:+.4f}**")
    lines.append(f"- rollbacks fired:  **{agg['rollback_total']}**")
    lines.append(f"- R9 patches kept:  **{agg['r9_applied_total']}**")
    lines.append(f"- ARE edges written:**{agg['are_edges_written_total']}**")
    lines.append("")

    # Errors.
    lines.append("## Errors")
    lines.append("")
    if not summary["errors"]:
        lines.append("(none)")
    else:
        for e in summary["errors"]:
            lines.append(
                f"- `{e['skill_id']}` — **{e['exception_type']}**: {e['exception']}"
            )
    lines.append("")

    return "\n".join(lines)
