"""sf3.cli.collide — Collision engine ops (Sprint 6 stub).

Plan §6.5.4: sharded SQLite locks (10 shards) + priority queue.
"""

from __future__ import annotations

import typer

from sf3.cli.ui import info

app = typer.Typer(name="collide", help="Collision engine (Sprint 6).", no_args_is_help=True)


@app.command("run")
def collide_run(
    priority: str = typer.Option("medium", "--priority", help="high | medium | low."),
) -> None:
    """Trigger one collision pass (Sprint 6)."""
    info(f"collide run --priority {priority} → Sprint 6.")


@app.command("audit")
def collide_audit() -> None:
    """Show collision audit trail (Sprint 6)."""
    info("collide audit → Sprint 6.")
