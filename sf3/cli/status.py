"""sf3.cli.status — Global dashboard (Sprint 8 stub)."""

from __future__ import annotations

import typer

from sf3.cli.ui import info

app = typer.Typer(
    name="status",
    help="Global dashboard (Sprint 8).",
    invoke_without_command=True,
    no_args_is_help=False,
)


@app.callback(invoke_without_command=True)
def status() -> None:
    """Show a one-screen overview of skills / wastes / collisions (Sprint 8)."""
    info("status → Sprint 8 (orchestrator dashboard).")
