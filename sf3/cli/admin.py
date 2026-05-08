"""sf3.cli.admin — administrative subcommands (Step 12.2+).

Currently exposes a single migration runner:

    sf3 admin migrate step12_2 [--dry-run]

Migrations are intentionally namespaced so this surface can grow as
the storage schema evolves. See
:mod:`sf3.storage.migrations` for the registry policy.
"""

from __future__ import annotations

import json
from pathlib import Path

import typer

from sf3.cli.ui import banner, info, ok, warn
from sf3.storage.edge_index import _resolve_default_path as _resolve_edges_path
from sf3.storage.migrations import step12_2_split_skill_god_object as step12_2
from sf3.storage.sqlite_index import _resolve_default_path as _resolve_index_path

app = typer.Typer(
    name="admin",
    help="Storage / schema administration (migrations, repair).",
    no_args_is_help=True,
)


@app.command("migrate")
def migrate(
    name: str = typer.Argument(
        ...,
        help="Migration name. Currently supported: step12_2",
    ),
    index_path: str = typer.Option(
        None,
        "--index",
        help="Override SQLite index.sqlite path (default: SF3_INDEX_PATH or ~/.skill_factory/index.sqlite).",
    ),
    edges_path: str = typer.Option(
        None,
        "--edges",
        help="Override edges.sqlite path (default: SF3_EDGES_PATH or ~/.skill_factory/edges.sqlite).",
    ),
    dry_run: bool = typer.Option(
        False,
        "--dry-run",
        help="Preview the migration: count rows + report extracted domain/lock tags, no writes, no backup.",
    ),
    json_out: bool = typer.Option(
        False,
        "--json",
        help="Emit the migration report as JSON instead of human-readable text.",
    ),
) -> None:
    """Run a one-shot SQLite migration.

    The migration is **idempotent**: rerunning produces the same
    end-state, no duplicate rows. A timestamped backup of both
    ``index.sqlite`` and ``edges.sqlite`` is taken before any writes
    (skipped on ``--dry-run``).
    """
    if name != "step12_2":
        warn(f"Unknown migration: {name!r}. Currently supported: step12_2")
        raise typer.Exit(2)

    idx = Path(index_path).expanduser() if index_path else Path(_resolve_index_path()).expanduser()
    edg = Path(edges_path).expanduser() if edges_path else Path(_resolve_edges_path()).expanduser()

    if not idx.exists():
        warn(f"index.sqlite not found at {idx} — nothing to migrate.")
        raise typer.Exit(2)

    if not json_out:
        banner(
            "sf3 admin migrate step12_2",
            "split SkillNode god row → 3 physical tables",
        )
        info(f"index : {idx}")
        info(f"edges : {edg}")
        if dry_run:
            info("dry-run: no backup, no writes")

    report = step12_2.migrate(
        index_path=idx,
        edges_path=edg,
        dry_run=dry_run,
    )

    if json_out:
        typer.echo(json.dumps(report.as_dict(), indent=2, default=str))
        return

    if report.is_idempotent_rerun:
        info("(detected prior run — idempotent rerun, no duplicates)")
    if report.backup_index:
        ok(f"backup index : {report.backup_index.name}")
    if report.backup_edges:
        ok(f"backup edges : {report.backup_edges.name}")
    info(f"rows migrated: {report.rows_migrated}")
    if report.domains_extracted:
        info("domains extracted from tags:")
        for d, n in sorted(report.domains_extracted.items()):
            typer.echo(f"  {d:30s} {n}")
    if report.lock_tags_extracted:
        info(f"lock tags moved to skill_metadata.lock_tags: {report.lock_tags_extracted}")
    ok("migration complete.")
