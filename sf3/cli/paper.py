"""sf3.cli.paper — Paper harvest commands (Sprint 2 live implementation).

Plan §7 + §7.4: weekly arxiv harvester pulls top-N cs.AI / cs.LG / cs.CL
papers, DeepSeek scores each, papers with score ≥ min_score enter the DB.
"""

from __future__ import annotations

import os
import sys

import typer

from sf3.cli.ui import banner, fail, info, ok, warn

app = typer.Typer(name="paper", help="Paper harvest (Sprint 2).", no_args_is_help=True)


@app.command("harvest")
def paper_harvest(
    top: int = typer.Option(50, "--top", help="Top N candidates per arxiv pull."),
    min_score: float = typer.Option(7.0, "--min-score", min=0.0, max=10.0),
    offline: bool = typer.Option(
        False,
        "--offline",
        help="Use bundled fixture papers + mock LLM (no network).",
    ),
) -> None:
    """Run one weekly harvest (plan §7)."""
    if offline:
        os.environ["SF3_HARVESTER_OFFLINE"] = "1"
        os.environ["SF3_LLM_MOCK"] = "1"

    # Lazy import — keeps `sf3 paper --help` snappy.
    from sf3.harvester.scheduler import HarvestScheduler

    banner("sf3 paper harvest", f"top={top}  min_score={min_score}  offline={offline}")
    sched = HarvestScheduler(top_n=top, min_score=min_score)
    report = sched.run_once()
    ok(
        f"harvested {report.kept}/{report.pulled}  "
        f"skills={report.skills_created}  wastes={report.wastes_created}  "
        f"dups={report.duplicate_arxiv_ids}  duration={report.duration_s:.1f}s"
    )
    if report.skill_ids:
        for sid in report.skill_ids[:5]:
            info(f"  + {sid}")
        if len(report.skill_ids) > 5:
            info(f"  ... and {len(report.skill_ids) - 5} more")


@app.command("verify")
def paper_verify(
    name: str = typer.Argument(
        ...,
        help="One of: neuro_symbolic | llm_program_synth | skill_graph | subgraph_collision.",
    ),
    output: str = typer.Option(
        "",
        "--output",
        help="Where to write the verification markdown (defaults to ./verification_<name>.md).",
    ),
    offline: bool = typer.Option(
        False, "--offline", help="Use bundled fixture papers + mock LLM."
    ),
) -> None:
    """Verify a phase-0 paper via arxiv (plan §7.4 — Sprint 2 day-1 MUST-DO)."""
    # Defer heavy imports
    from scripts.verify_paper import PHASE0_PAPERS, render_markdown, verify_one

    if name not in PHASE0_PAPERS:
        fail(
            "unknown phase-0 paper",
            reason=f"{name!r} not in {list(PHASE0_PAPERS)}",
            hint="see plan §7.4 for the canonical list.",
        )
        raise typer.Exit(code=2)

    if offline:
        os.environ["SF3_HARVESTER_OFFLINE"] = "1"
        os.environ["SF3_LLM_MOCK"] = "1"

    report = verify_one(name)
    out_path = output or f"verification_{name}.md"
    from pathlib import Path

    Path(out_path).write_text(render_markdown(report), encoding="utf-8")

    if report["arxiv_pass"]:
        ok(
            f"{name}: arxiv match score={report['best_score']:.3f} "
            f"(arxiv_id={report['arxiv_id']})"
        )
        info(f"   wrote {out_path}")
    else:
        warn(
            f"{name}: best score={report['best_score']:.3f} < threshold; "
            f"using fallback: {report['fallback']}"
        )
        info(f"   wrote {out_path}")


@app.command("list")
def paper_list(
    limit: int = typer.Option(20, "--limit", min=1, max=500),
) -> None:
    """List recently ingested papers."""
    from sf3.storage.sqlite_index import SQLiteIndex

    idx = SQLiteIndex()
    count = idx.count()
    waste_count = idx.waste_count()
    banner(
        "sf3 paper list",
        f"index={idx.path}  skills={count}  wastes={waste_count}",
    )
    # FTS5 search on common harvest tag
    ids = idx.search("paper_harvest", limit=limit)
    if not ids:
        warn("no harvested papers in the index yet (run `sf3 paper harvest --offline`).")
        sys.exit(0)
    for sid in ids:
        node = idx.get(sid)
        if node is None:
            continue
        info(f"  {sid}  signal={node.signal_weight:.2f}  {node.content[:80]}")
