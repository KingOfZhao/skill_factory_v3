"""sf3.cli.main — top-level typer app (Sprint 1).

Plan §8: a single binary `sf3` (short) / `skill_factory_v3` (long) routes to a
small, well-named set of subcommands. Sprint 1 wires every subcommand stub so
``sf3 --help`` already shows the full Apple-HIG-style menu — concrete logic
lands in later sprints.

Implementation status by subcommand
-----------------------------------
- ``sf3 skill new``                — Sprint 1 ✅ (live: generates a SkillNode)
- ``sf3 skill check / opt / verify`` — Sprint 1 stub
- ``sf3 paper *``                  — Sprint 2 stub
- ``sf3 caf *``                    — Sprint 4 stub
- ``sf3 rvf *``                    — Sprint 5 stub
- ``sf3 collide *``                — Sprint 6 stub
- ``sf3 nas *``                    — Sprint 2 / 7 stub
- ``sf3 doctor *``                 — Sprint 8 stub (skeleton)
- ``sf3 status``                   — Sprint 8 stub
- ``sf3 bench``                    — Sprint 8 stub
- ``sf3 --full-run``               — Sprint 8 stub (orchestrator)

Run ``sf3 --help`` to see the full surface.
"""

from __future__ import annotations

import typer

from sf3 import __version__
from sf3.cli import (
    admin as admin_cli,
)
from sf3.cli import (
    are as are_cli,
)
from sf3.cli import (
    bench as bench_cli,
)
from sf3.cli import (
    caf as caf_cli,
)
from sf3.cli import (
    collide as collide_cli,
)
from sf3.cli import (
    doctor as doctor_cli,
)
from sf3.cli import (
    nas as nas_cli,
)
from sf3.cli import (
    paper as paper_cli,
)
from sf3.cli import (
    rvf as rvf_cli,
)
from sf3.cli import (
    skill as skill_cli,
)
from sf3.cli import (
    status as status_cli,
)
from sf3.cli.ui import banner, info, ok

# ---------------------------------------------------------------------------
# Root app
# ---------------------------------------------------------------------------

app = typer.Typer(
    name="sf3",
    help=(
        "SKILL_factory v3 — AGI cognitive self-consistency operating system.\n\n"
        "Usage examples:\n"
        "  sf3 skill new --topic 'attention residuals'\n"
        "  sf3 paper harvest --top 50\n"
        "  sf3 doctor --go-no-go\n"
        "  sf3 --full-run"
    ),
    no_args_is_help=True,
    rich_markup_mode="rich",
    context_settings={"help_option_names": ["-h", "--help"]},
)

# ---------------------------------------------------------------------------
# Subcommand groups — each child file owns its `app = typer.Typer(...)`
# ---------------------------------------------------------------------------

app.add_typer(skill_cli.app, name="skill", help="Skill lifecycle: new / check / opt / verify.")
app.add_typer(paper_cli.app, name="paper", help="Paper harvest: arxiv → SkillNode (Sprint 2).")
app.add_typer(caf_cli.app, name="caf", help="Corpus Attention Filter inspection (Sprint 4).")
app.add_typer(are_cli.app, name="are", help="Attention-Residual-Engine round (Sprint 9).")
app.add_typer(rvf_cli.app, name="rvf", help="Residual Valid Fragment ops (Sprint 5).")
app.add_typer(collide_cli.app, name="collide", help="Collision engine ops (Sprint 6).")
app.add_typer(nas_cli.app, name="nas", help="NAS push / pull / status / test (Sprint 2 / 7).")
app.add_typer(doctor_cli.app, name="doctor", help="Self-check: --nas / --llm / --rvf / --go-no-go (Sprint 8).")
app.add_typer(status_cli.app, name="status", help="Global dashboard (Sprint 8).")
app.add_typer(bench_cli.app, name="bench", help="Benchmarks: SWE-bench / GAIA subset (Sprint 8).")
app.add_typer(admin_cli.app, name="admin", help="Storage / schema administration (migrations).")


# ---------------------------------------------------------------------------
# Top-level callback (handles --version + --full-run flag)
# ---------------------------------------------------------------------------


def _print_version(value: bool) -> None:
    if value:
        info(f"sf3 (skill_factory_v3) {__version__}")
        raise typer.Exit(0)


@app.callback(invoke_without_command=True)
def _root(
    ctx: typer.Context,
    version: bool = typer.Option(  # noqa: B008 — typer pattern
        False,
        "--version",
        callback=_print_version,
        is_eager=True,
        help="Print sf3 version and exit.",
    ),
    full_run: bool = typer.Option(  # noqa: B008 — typer pattern
        False,
        "--full-run",
        help="One-shot pipeline: harvest → CAF → RVF → collide → ARE → reflect → metrics.",
    ),
    offline: bool = typer.Option(  # noqa: B008 — typer pattern
        False,
        "--offline",
        help="Run in offline mode (mock harvester + LLM).",
    ),
    report_path: str = typer.Option(  # noqa: B008 — typer pattern
        "metrics.json",
        "--report-path",
        help="Path to write the pipeline metrics JSON.",
    ),
) -> None:
    """Top-level callback. Invoked even when no subcommand is given."""
    if full_run:
        banner(
            "sf3 --full-run",
            "harvest → CAF → RVF → collide → ARE → reflect → metrics",
        )
        from sf3.orchestrator.pipeline import run_full_pipeline_sync

        result = run_full_pipeline_sync(
            output_path=report_path,
            offline=offline,
        )
        harvest = result.get("harvest", {})
        info(f"  harvest     : pulled={harvest.get('pulled', 0)}  kept={harvest.get('kept', 0)}")
        info(f"  rvf         : recovered={result.get('rvf_recovered', 0)}")
        info(f"  collisions  : detected={result.get('collisions_detected', 0)}")
        are = result.get("are", {})
        if are:
            info(
                f"  ARE         : mode={are.get('edge_mode', 'n/a')}  "
                f"edges_created={are.get('edges_created', 0)}"
            )
        reflect = result.get("reflect", {})
        if reflect:
            agg = reflect.get("aggregates", {})
            info(
                f"  reflect     : nodes={reflect.get('node_count', 0)}  "
                f"Δscore={agg.get('delta_score_total', 0):.4f}"
            )
        ok(f"report → {report_path}")
        raise typer.Exit(0)

    # When no subcommand is provided typer auto-prints --help (no_args_is_help).
    if ctx.invoked_subcommand is None and not version:
        # `--help` is already auto-shown by typer; nothing else to do.
        pass


# Convenience entry-point so `python -m sf3` also works.
def main() -> None:  # pragma: no cover
    app()


if __name__ == "__main__":  # pragma: no cover
    main()
