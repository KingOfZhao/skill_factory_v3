"""sf3.cli.rvf — Residual Valid Fragment ops (Sprint 5 stub).

Plan §6.5.3: 3 RVF types (structural / contrastive / metaphor) with
`@retry(max=3, base=2s)` and graceful failure (waste pool fallback).
"""

from __future__ import annotations

import typer

from sf3.cli.ui import info

app = typer.Typer(name="rvf", help="RVF ops (Sprint 5).", no_args_is_help=True)


@app.command("list")
def rvf_list(
    rvf_type: str = typer.Option("", "--type", help="structural | contrastive | metaphor."),
) -> None:
    """List RVF fragments (Sprint 5)."""
    info(f"rvf list --type={rvf_type or 'all'} → Sprint 5.")


@app.command("replay")
def rvf_replay(
    waste_id: str = typer.Option(..., "--waste-id", help="WasteCorpusEntry id."),
) -> None:
    """Replay RVF extraction for a single waste (Sprint 5)."""
    info(f"rvf replay --waste-id {waste_id} → Sprint 5.")


@app.command("activate")
def rvf_activate(
    embed_file: str = typer.Argument(..., help="Path to a metaphor embedding file."),
) -> None:
    """Activate a metaphor RVF fragment in the FAISS index (Sprint 5)."""
    info(f"rvf activate {embed_file} → Sprint 5.")
