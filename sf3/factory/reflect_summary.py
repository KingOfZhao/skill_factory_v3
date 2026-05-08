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
    ordering = summary["ordering"]
    # Sprint 11.1: ``ordering_source`` records the strategy that
    # actually ran. For non-topo orders it always equals ``ordering``;
    # for topo orders that fell back due to a cycle / no edges it
    # carries a marker like ``signal_desc_fallback_cycle``. Default to
    # ``ordering`` for old summaries that pre-date the field.
    ordering_source = summary.get("ordering_source", ordering)
    if ordering_source != ordering:
        lines.append(
            f"- **Ordering**: {ordering}  →  **{ordering_source}**  "
            f"⚠️  (topo request fell back; see ordering_source)"
        )
    else:
        lines.append(f"- **Ordering**: {ordering}")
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

    # R9 timing — only render when at least one R9 patch landed in the
    # batch. Each PatchProposal carries a `duration_ms` (Sprint 10.1) so
    # we can split content-rewrite from pre/post-rewrite latency without
    # grepping the DeepSeek log.
    r9_buckets: dict[str, list[float]] = {}
    for r in summary["reports"]:
        for p in r.get("optimize_patches", []):
            rule = p.get("rule", "")
            if not rule.startswith("R9_"):
                continue
            r9_buckets.setdefault(rule, []).append(float(p.get("duration_ms", 0.0)))
    if r9_buckets:
        lines.append("## R9 timing")
        lines.append("")
        lines.append("| rule | calls | total (ms) | avg (ms) | max (ms) |")
        lines.append("|---|---:|---:|---:|---:|")
        for rule in sorted(r9_buckets):
            samples = r9_buckets[rule]
            calls = len(samples)
            total = sum(samples)
            avg = total / calls if calls else 0.0
            mx = max(samples) if samples else 0.0
            lines.append(
                f"| `{rule}` | {calls} | {total:.1f} | {avg:.1f} | {mx:.1f} |"
            )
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
