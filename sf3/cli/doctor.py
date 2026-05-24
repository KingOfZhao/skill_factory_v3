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
    graph: bool = typer.Option(
        False,
        "--graph",
        help=(
            "Spectral analysis of the ARE edge network (Sprint 14). "
            "Reports connected components, algebraic connectivity "
            "(Fiedler value), and top-K nodes by heat-diffusion influence."
        ),
    ),
    edges: bool = typer.Option(
        False,
        "--edges",
        help=(
            "Inspect the persisted ARE edge store (Sprint 10.3). Writes a "
            "Graphviz DOT + JSON snapshot to analysis_runs/edge_graphs/ "
            "and prints the top-K edges by attention_residual_weight."
        ),
    ),
    top_k: int = typer.Option(
        10, "--top-k", help="With --edges or --node: how many rows to print."
    ),
    min_arw: float = typer.Option(
        0.0,
        "--min-arw",
        help=(
            "With --edges: drop edges whose attention_residual_weight is "
            "below this threshold from BOTH the DOT output and the table."
        ),
    ),
    dot: str = typer.Option(
        "",
        "--dot",
        help=(
            "With --edges: explicit DOT output path. Defaults to "
            "analysis_runs/edge_graphs/edges-<ISO>.dot."
        ),
    ),
    diff: bool = typer.Option(
        False,
        "--diff",
        help=(
            "With --edges: also compare the current edge store against "
            "the most recent prior snapshot in "
            "analysis_runs/edge_graphs/ (Sprint 11.3)."
        ),
    ),
    show_unchanged: bool = typer.Option(
        False,
        "--show-unchanged",
        help="With --edges --diff: list unchanged edges instead of summarising.",
    ),
    node: str = typer.Option(
        "",
        "--node",
        help=(
            "Inspect one SkillNode's neighbourhood: in-edges (upstream) "
            "and out-edges (downstream), top-K by ARW desc. Sprint 11.3."
        ),
    ),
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
    if node:
        _run_node_check(node_id=node, top_k=top_k, json_out=as_json)
        return
    if graph:
        _run_graph_check(top_k=top_k, json_out=as_json)
        return
    if edges:
        _run_edges_check(
            top_k=top_k,
            min_arw=min_arw,
            dot_path=dot,
            json_out=as_json,
            diff=diff,
            show_unchanged=show_unchanged,
        )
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


def _run_edges_check(
    *,
    top_k: int,
    min_arw: float,
    dot_path: str,
    json_out: bool,
    diff: bool = False,
    show_unchanged: bool = False,
) -> None:
    """``sf3 doctor --edges`` — Sprint 10.3 / 11.3 ARE edge store inspector.

    Reads the persisted :class:`~sf3.storage.edge_index.EdgeIndex` plus
    the SkillNode :class:`~sf3.storage.sqlite_index.SQLiteIndex`,
    drops everything below ``min_arw``, writes a Graphviz DOT to
    ``--dot`` (default ``analysis_runs/edge_graphs/edges-<ISO>.dot``),
    a sibling JSON snapshot, and prints the top-``--top-k`` edges by
    ARW. With ``--diff``, also compares the current edge store against
    the most recent prior snapshot.
    """
    import json as _json
    import os as _os
    from datetime import datetime as _dt
    from pathlib import Path as _Path

    from sf3.factory.edge_doctor import (
        diff_edges,
        find_latest_snapshot,
        load_snapshot,
        render_diff_terminal,
        render_edges_dot,
        snapshot_to_dict,
        top_k_arw_table,
    )
    from sf3.storage.edge_index import EdgeIndex
    from sf3.storage.sqlite_index import SQLiteIndex

    edge_idx = EdgeIndex()
    edges = edge_idx.list_all()
    nodes = SQLiteIndex().list_all()

    surviving = [e for e in edges if e.attention_residual_weight >= min_arw]

    # Resolve the DOT path early so the JSON output can reference it.
    if dot_path:
        out_path = _Path(dot_path).expanduser().resolve()
    else:
        # Millisecond precision so two invocations within the same
        # wall-clock second don't collide on the same path and overwrite
        # each other's snapshots.
        now = _dt.utcnow()
        ts = now.strftime("%Y%m%dT%H%M%S") + f"{now.microsecond // 1000:03d}"
        out_path = (
            _Path("analysis_runs/edge_graphs") / f"edges-{ts}.dot"
        ).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    snapshot_path = out_path.with_suffix(".json")

    # If --diff was requested, locate the latest *prior* snapshot
    # before we write a new one (so we don't compare against ourself).
    diff_rows: list[dict] = []
    prior_snapshot_path: _Path | None = None
    if diff:
        prior_snapshot_path = find_latest_snapshot(
            out_path.parent, exclude=snapshot_path
        )
        prev_snap = (
            load_snapshot(prior_snapshot_path)
            if prior_snapshot_path is not None
            else None
        )
        diff_rows = diff_edges(prev_snap, edges)

    dot = render_edges_dot(edges, nodes, min_arw=min_arw)
    out_path.write_text(dot, encoding="utf-8")
    snapshot_path.write_text(
        _json.dumps(snapshot_to_dict(edges), indent=2),
        encoding="utf-8",
    )

    table = top_k_arw_table(edges, top_k=top_k, min_arw=min_arw)

    if json_out:
        payload: dict = {
            "edge_count_total": len(edges),
            "edge_count_after_filter": len(surviving),
            "min_arw": min_arw,
            "top_k": top_k,
            "dot_path": str(out_path),
            "snapshot_path": str(snapshot_path),
            "top_edges": table,
        }
        if diff:
            payload["diff"] = {
                "prior_snapshot": (
                    str(prior_snapshot_path)
                    if prior_snapshot_path
                    else None
                ),
                "rows": diff_rows,
            }
        print(_json.dumps(payload, indent=2))
        return

    banner(
        "sf3 doctor --edges",
        f"{len(surviving)} / {len(edges)} edges (≥ ARW {min_arw:.2f})",
    )
    ok(f"DOT written      : {out_path}")
    ok(f"JSON snapshot    : {snapshot_path}")
    info(f"render with      : dot -Tpng {out_path.name} -o edges.png")
    info(
        f"node count       : "
        f"{len({sid for e in surviving for sid in (e.source_id, e.target_id)})}"
    )
    info(f"top-{top_k}           :")
    if not table:
        warn("  (no edges survived the filter)")
    else:
        for i, row in enumerate(table, 1):
            info(
                f"  {i:>2}. arw={row['arw']:.4f}  "
                f"{row['source']:<32s} -> {row['target']:<32s}  "
                f"updated={row['updated_at']}  ({row['kind']})"
            )

    if diff:
        print()
        if prior_snapshot_path is None:
            warn(
                "diff: no prior snapshot found in "
                f"{out_path.parent}/edges-*.json — this run is the "
                "baseline; re-run --edges --diff after the next ARE "
                "round to see real changes."
            )
            return
        info(f"diff vs          : {prior_snapshot_path.name}")
        # Colour iff stdout is a TTY and NO_COLOR is unset.
        use_color = sys.stdout.isatty() and not _os.environ.get("NO_COLOR")
        print(
            render_diff_terminal(
                diff_rows, color=use_color, show_unchanged=show_unchanged
            ),
            end="",
        )


def _run_graph_check(
    *,
    top_k: int,
    json_out: bool,
) -> None:
    """``sf3 doctor --graph`` — Sprint 14 spectral analysis of the ARE edge network.

    Uses :class:`~sf3.caf.spectral.SpectralAnalyzer` to compute:
    * Connected components (count + sizes)
    * Algebraic connectivity (Fiedler value λ₂)
    * Top-K influential nodes per component (heat diffusion)
    """
    import json as _json

    from sf3.caf.spectral import SpectralAnalyzer
    from sf3.storage.edge_index import EdgeIndex

    edges = EdgeIndex().list_all()
    sa = SpectralAnalyzer(edges)
    comps = sa.connected_components()
    fiedler = sa.algebraic_connectivity(max_iter=200)

    # For each component, find the most influential node via heat diffusion.
    comp_details: list[dict] = []
    for comp in comps:
        seed = sorted(comp)[0]
        ranking = sa.influence_ranking(seed, steps=15, alpha=0.08)
        # Keep only nodes in this component.
        comp_ranking = [(nid, score) for nid, score in ranking if nid in comp]
        comp_details.append({
            "size": len(comp),
            "seed": seed,
            "top_nodes": [
                {"id": nid, "influence": round(score, 6)}
                for nid, score in comp_ranking[:top_k]
            ],
        })

    payload = {
        "num_nodes": sa.num_nodes,
        "num_edges": sa.num_edges,
        "num_components": len(comps),
        "algebraic_connectivity": round(fiedler, 6),
        "components": comp_details,
    }

    if json_out:
        print(_json.dumps(payload, indent=2))
        return

    banner("sf3 doctor --graph", f"{sa.num_nodes} nodes, {sa.num_edges} edges")
    ok(f"connected components : {len(comps)}")
    ok(f"algebraic connectivity (λ₂) : {fiedler:.6f}")
    for i, cd in enumerate(comp_details, 1):
        info(f"\n  component {i} — {cd['size']} nodes (seed: {cd['seed']})")
        for j, nd in enumerate(cd["top_nodes"], 1):
            info(f"    {j:>2}. {nd['id']:<36s}  influence={nd['influence']:.6f}")


def _run_node_check(
    *,
    node_id: str,
    top_k: int,
    json_out: bool,
) -> None:
    """``sf3 doctor --node SK-X`` — single-SkillNode neighbourhood view.

    Loads the SkillNode + every edge whose source or target is the
    node, sorts by ARW desc, caps at ``--top-k`` (default 10) per
    direction, and prints both blocks.
    """
    import json as _json

    from sf3.factory.node_inspector import (
        inspect_node,
        render_node_inspection,
        to_dict,
    )
    from sf3.storage.edge_index import EdgeIndex
    from sf3.storage.sqlite_index import SQLiteIndex

    nodes = SQLiteIndex().list_all()
    edges = EdgeIndex().list_all()

    inspection = inspect_node(node_id, nodes, edges, top_k=top_k)

    if inspection is None:
        if json_out:
            print(_json.dumps({"error": f"unknown node_id: {node_id}"}))
        else:
            warn(f"unknown SkillNode id: {node_id}")
        raise typer.Exit(code=1)

    if json_out:
        print(_json.dumps(to_dict(inspection), indent=2))
        return

    banner(
        "sf3 doctor --node",
        f"{node_id}  (top-{top_k} per direction)",
    )
    print(render_node_inspection(inspection), end="")
