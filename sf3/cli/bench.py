"""sf3.cli.bench — Benchmarks (Sprint 8 stub)."""

from __future__ import annotations

import typer

from sf3.cli.ui import info

app = typer.Typer(name="bench", help="Benchmarks (Sprint 8).", no_args_is_help=True)


@app.command("run")
def bench_run(
    suite: str = typer.Argument("swe-bench", help="One of: swe-bench | gaia | custom."),
) -> None:
    """Run a benchmark suite (Sprint 8)."""
    info(f"bench run {suite} → Sprint 8 (sf3 bench harness).")
