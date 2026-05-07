"""sf3.cli.doctor — Self-check (Sprint 8 stub, with Sprint 1 skeleton).

Plan §8.0: four sub-modes
  --nas        connectivity + dual-backend health
  --llm        provider balance + reachability
  --rvf        RVF extraction failure rate (>30% triggers alert)
  --go-no-go   14-metric automated check (Sprint 8 ship gate)

Sprint 1 ships only the CLI surface plus a basic env-sanity probe.
"""

from __future__ import annotations

import sys

import typer

from sf3 import __version__
from sf3.cli.ui import banner, info, ok, warn

app = typer.Typer(name="doctor", help="Self-check (Sprint 8).", no_args_is_help=False, invoke_without_command=True)


@app.callback(invoke_without_command=True)
def doctor(
    ctx: typer.Context,
    nas: bool = typer.Option(False, "--nas", help="Check NAS dual backend (Sprint 7)."),
    llm: bool = typer.Option(False, "--llm", help="Check LLM provider balance (Sprint 8)."),
    rvf: bool = typer.Option(False, "--rvf", help="Check RVF extraction failure rate (Sprint 8)."),
    go_no_go: bool = typer.Option(False, "--go-no-go", help="14-metric Go/No-Go check (Sprint 8)."),
    as_json: bool = typer.Option(False, "--json", help="Emit JSON output."),  # noqa: ARG001
) -> None:
    """Run self-check. With no flags, prints a basic environment summary."""
    if ctx.invoked_subcommand is not None:
        return

    if nas:
        _run_nas_check(json_out=as_json)
        return
    if llm:
        _run_llm_check(json_out=as_json)
        return
    if rvf:
        _run_rvf_check(json_out=as_json)
        return
    if go_no_go:
        _run_go_no_go(json_out=as_json)
        return

    # Default: basic environment summary (Sprint 1).
    banner("sf3 doctor", "Sprint 1 environment summary")
    ok(f"sf3 version  : {__version__}")
    ok(f"python       : {sys.version.split()[0]} ({sys.executable})")
    try:
        import pydantic  # noqa: F401
        ok("pydantic     : installed")
    except ImportError:
        warn("pydantic     : not installed — run `uv pip install -e .[dev]`")
    try:
        import typer  # noqa: F401, F811
        ok("typer        : installed")
    except ImportError:
        warn("typer        : not installed")


# ---------------------------------------------------------------------------
# Sprint 7+8 implementations (called by the callback above)
# ---------------------------------------------------------------------------


def _run_nas_check(*, json_out: bool) -> None:
    """``sf3 doctor --nas`` — health for fnos / smb / local buffer (plan §8.0)."""
    import json as _json

    from sf3.storage.nas_fnos import FnosBackend
    from sf3.storage.nas_smb import SMBBackend
    from sf3.storage.router import NASRouter

    router = NASRouter(primary=FnosBackend(), fallback=SMBBackend())
    reports = router.report()
    if json_out:
        print(_json.dumps({k: v.model_dump() for k, v in reports.items()}, indent=2))
        return
    banner("sf3 doctor --nas", "primary=fnos  fallback=smb  buffer=local")
    for name, rep in reports.items():
        line = (
            f"  {name:7s}  healthy={rep.healthy!s:5s}  "
            f"latency={rep.latency_ms:6.1f}ms  free={rep.free_bytes // 1024 // 1024} MiB"
        )
        if rep.healthy:
            ok(line)
        else:
            warn(f"{line}  err={rep.error}")


def _run_llm_check(*, json_out: bool) -> None:
    """``sf3 doctor --llm`` — enumerate every provider's reachability + balance."""
    import json as _json

    from sf3.llm import list_providers
    from sf3.llm.registry import _build  # noqa: SLF001 — internal API

    rows: list[dict] = []
    for name in list_providers():
        try:
            p = _build(name)
            rows.append(
                {
                    "name": name,
                    "model": p.model,
                    "healthy": bool(p.health_check()),
                    "balance": p.balance(),
                }
            )
        except Exception as exc:  # noqa: BLE001
            rows.append({"name": name, "error": str(exc), "healthy": False})

    if json_out:
        print(_json.dumps(rows, indent=2, default=str))
        return
    banner("sf3 doctor --llm", "provider reachability + balance")
    for r in rows:
        if r.get("healthy"):
            ok(f"  {r['name']:9s}  model={r.get('model','?'):28s}  balance={r.get('balance','?')}")
        else:
            warn(f"  {r['name']:9s}  unhealthy  ({r.get('error','no API key')})")


def _run_rvf_check(*, json_out: bool) -> None:
    """``sf3 doctor --rvf`` — RVF extraction failure-rate snapshot (plan §14.1)."""
    import json as _json

    from sf3.storage.sqlite_index import SQLiteIndex

    idx = SQLiteIndex()
    waste_total = idx.waste_count()
    skill_total = idx.count()
    # Plan §14.1 alert when failure_rate > 30 %.
    if skill_total + waste_total == 0:
        rate = 0.0
    else:
        rate = waste_total / max(1, (skill_total + waste_total))
    payload = {
        "skill_count": skill_total,
        "waste_count": waste_total,
        "failure_rate": rate,
        "alert": rate > 0.30,
    }
    if json_out:
        print(_json.dumps(payload, indent=2))
        return
    banner("sf3 doctor --rvf", "RVF extraction failure-rate")
    line = (
        f"  skills={skill_total}  wastes={waste_total}  "
        f"failure_rate={rate:.2%}"
    )
    if payload["alert"]:
        warn(line + "  (above 30 % alert threshold)")
    else:
        ok(line)


def _run_go_no_go(*, json_out: bool) -> None:
    """``sf3 doctor --go-no-go`` — 14-metric Go/No-Go (plan §8.0 + §13)."""
    import json as _json

    from sf3.orchestrator.metrics import compute_metrics

    report = compute_metrics()
    if json_out:
        print(_json.dumps(report, indent=2))
        if not report["go"]:
            raise typer.Exit(code=1)
        return

    banner("sf3 doctor --go-no-go", f"{report['passed']} / {report['total']} metrics passed")
    for m in report["metrics"]:
        sign = "✓" if m["passed"] else "✗"
        line = f"  [{sign}] {m['name']:32s} actual={m['actual']:>10}  "\
               f"{'≤' if m['op']=='le' else '≥'} {m['threshold']}  ({m['unit']})"
        (ok if m["passed"] else warn)(line)

    if report["go"]:
        ok(f"verdict: GO  ({report['passed']}/{report['total']})")
    else:
        warn(f"verdict: NO-GO  ({report['passed']}/{report['total']}) — start Sprint 9 fix")
        raise typer.Exit(code=1)
