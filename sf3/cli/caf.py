"""sf3.cli.caf — Corpus Attention Filter inspection (Sprint 4 stub).

Plan §6.5.2: 4-layer pipeline (MoSA, SeerAttention, SpargeAttn, SPCNet) with
layers 1-3 in parallel via `asyncio.gather` and layer 4 serial post.
"""

from __future__ import annotations

import typer

from sf3.cli.ui import info

app = typer.Typer(name="caf", help="CAF inspection (Sprint 4).", no_args_is_help=True)


@app.command("inspect")
def caf_inspect(skill_id: str = typer.Argument(..., help="SkillNode id.")) -> None:
    """Show CAF weight breakdown for a SkillNode (Sprint 4)."""
    info(f"caf inspect {skill_id} → Sprint 4.")


@app.command("explain")
def caf_explain(skill_id: str = typer.Argument(..., help="SkillNode id.")) -> None:
    """Explain how `signal_weight` was computed (Sprint 4)."""
    info(f"caf explain {skill_id} → Sprint 4.")
