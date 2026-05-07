"""sf3.cli.are — Attention-Residual-Engine round CLI (Sprint 9 Step 1).

Reads every SkillNode from the local SQLite index, optionally fetches the
WasteCorpusEntry rows, runs :func:`sf3.caf.are_pipeline.run_are`, prints a
human summary, and persists the resulting :class:`AREReport` to::

    analysis_runs/are_reports/are-<ISO>.json

Examples
--------
    # Full round on every indexed SkillNode + every waste entry.
    sf3 are run

    # Limit to top-50 by signal_weight (faster smoke test).
    sf3 are run --limit 50

    # Skip metaphor scan (CAF only, no waste revival).
    sf3 are run --no-waste
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import typer

from sf3.caf.are_pipeline import run_are
from sf3.cli.ui import banner, info, ok
from sf3.storage.sqlite_index import SQLiteIndex

app = typer.Typer(
    name="are",
    help="Attention-Residual-Engine round (Sprint 9).",
    no_args_is_help=True,
)


@app.command("run")
def are_run(
    limit: int = typer.Option(
        0,
        "--limit",
        help="Cap the number of SkillNodes processed (0 = no cap).",
    ),
    top_k: int = typer.Option(8, "--top-k", help="MoSA top-k."),
    threshold: float = typer.Option(
        0.5, "--threshold", help="SeerAttention gate threshold."
    ),
    channels: int = typer.Option(4, "--channels", help="SpargeAttn channels."),
    recall_cycle: int = typer.Option(
        100, "--recall-cycle", help="SPCNet recall cycle."
    ),
    no_waste: bool = typer.Option(
        False,
        "--no-waste",
        help="Skip the metaphor RVF threshold scan over WasteCorpus.",
    ),
    report_dir: Path = typer.Option(
        Path("analysis_runs/are_reports"),
        "--report-dir",
        help="Directory to write AREReport JSON files into.",
    ),
) -> None:
    """Run one ARE round against the local SQLiteIndex."""
    banner("sf3 are run", "ARE = MoSA × Seer × Sparge × SPCNet + metaphor revive")
    idx = SQLiteIndex()

    # Load every indexed SkillNode (FTS query "*" returns nothing, so list
    # all by reading every shard via list_skill_ids; here we go via SQLite
    # directly to stay self-contained).
    import sqlite3

    with sqlite3.connect(idx.path) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            "SELECT payload_json FROM skill_nodes ORDER BY signal_weight DESC"
        ).fetchall()
    from sf3.schema import SkillNode

    nodes = [SkillNode(**json.loads(r["payload_json"])) for r in rows]
    if limit > 0:
        nodes = nodes[:limit]
    info(f"loaded {len(nodes)} SkillNode(s) from {idx.path}")

    # Pull every waste entry unless --no-waste.
    waste = []
    if not no_waste:
        try:
            with sqlite3.connect(idx.path) as conn:
                conn.row_factory = sqlite3.Row
                w_rows = conn.execute(
                    "SELECT payload_json FROM waste_corpus"
                ).fetchall()
            from sf3.schema import WasteCorpusEntry

            waste = [WasteCorpusEntry(**json.loads(r["payload_json"])) for r in w_rows]
            info(f"loaded {len(waste)} WasteCorpusEntry from {idx.path}")
        except sqlite3.OperationalError:
            info("waste_corpus table not present yet — skipping metaphor scan")

    report = run_are(
        nodes,
        waste=waste,
        top_k=top_k,
        threshold=threshold,
        channels=channels,
        recall_cycle=recall_cycle,
    )

    # ── persist ───────────────────────────────────────────────────
    report_dir.mkdir(parents=True, exist_ok=True)
    iso = datetime.utcnow().strftime("%Y%m%dT%H%M%S")
    out_path = report_dir / f"are-{iso}.json"
    out_path.write_text(report.model_dump_json(indent=2), encoding="utf-8")

    # ── human summary ─────────────────────────────────────────────
    info(f"  inputs       : {report.inputs}")
    info(
        f"  layer1 (MoSA): {report.layer1_kept:3d}   "
        f"layer2 (Seer): {report.layer2_kept:3d}   "
        f"layer3 (Sparge): {report.layer3_routed:3d}   "
        f"layer4 (SPC): {report.layer4_curriculum:3d}"
    )
    info(
        f"  edges        : visited={report.edges_visited}  "
        f"created={report.edges_created}  updated={report.edges_updated}"
    )
    info(
        f"  waste        : scanned={report.waste_scanned}  "
        f"short≥0.72={report.waste_revived_short}  "
        f"long≥0.85={report.waste_revived_long}"
    )
    info(f"  timing(ms)   : {report.timing_ms}")
    ok(f"report -> {out_path}")
