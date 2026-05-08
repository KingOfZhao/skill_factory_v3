"""sf3.cli.skill — Skill lifecycle (new / check / opt / verify).

Sprint 1 status
---------------
- ``sf3 skill new``     ✅  generates a minimal valid SkillNode and routes any
                          P0 failure to the WasteCorpusEntry path
                          (validate_or_waste, plan §4.3).
- ``sf3 skill check``   stub — full lint suite arrives in Sprint 8.
- ``sf3 skill opt``     stub — LLM-driven optimizer arrives in Sprint 3.
- ``sf3 skill verify``  stub — neuro-symbolic verifier arrives in Sprint 3.

Implementation notes for ``new``
--------------------------------
Sprint 1 must produce a SkillNode without depending on any external LLM /
embedding service (those land in Sprint 2). To keep the command deterministic
and offline we derive ``neural_repr`` from ``hashlib.sha256(topic)`` — the
ordering and magnitudes are stable but obviously *not* semantically
meaningful. Sprint 2 swaps this for a real sentence-transformer call.
"""

from __future__ import annotations

import hashlib
import json
import struct
import uuid
from datetime import datetime
from pathlib import Path

import typer

from sf3.cli.ui import console, fail, info, ok, warn
from sf3.schema import (
    NEURAL_REPR_MAX_DIM,
    NEURAL_REPR_MIN_DIM,
    AuditEvidence,
    SkillNode,
    SymbolicLogic,
    WasteCorpusEntry,
    validate_or_waste,
)

app = typer.Typer(
    name="skill",
    help="Skill lifecycle commands.",
    no_args_is_help=True,
    rich_markup_mode="rich",
)


# ---------------------------------------------------------------------------
# Helpers (deterministic placeholder — Sprint 2 replaces with real LLM call)
# ---------------------------------------------------------------------------


def _derive_neural_repr(topic: str, dim: int) -> list[float]:
    """Return a deterministic placeholder embedding of length ``dim``.

    Plan §4.2.1: ``neural_repr`` accepts 384..768. We hash the topic with
    SHA-256, then expand the digest by repeated re-hashing until we have
    ``dim * 4`` bytes, then unpack as little-endian float32 mapped into
    [-1, 1]. This is deterministic and offline-safe.

    .. warning::
        This is a Sprint 1 stand-in. Sprint 2 swaps this for a real
        sentence-transformer / DeepSeek-embed call.
    """
    if dim < NEURAL_REPR_MIN_DIM or dim > NEURAL_REPR_MAX_DIM:
        raise typer.BadParameter(
            f"--dim must be in [{NEURAL_REPR_MIN_DIM}, {NEURAL_REPR_MAX_DIM}], got {dim}"
        )

    needed_bytes = dim * 4
    chunks: list[bytes] = []
    counter = 0
    seed = topic.encode("utf-8")
    while sum(len(c) for c in chunks) < needed_bytes:
        digest = hashlib.sha256(seed + counter.to_bytes(4, "little")).digest()
        chunks.append(digest)
        counter += 1
    blob = b"".join(chunks)[:needed_bytes]

    floats: list[float] = []
    for i in range(dim):
        # struct unpacks IEEE 754; we re-map any NaN / inf into [-1,1] safely.
        (raw,) = struct.unpack_from("<f", blob, i * 4)
        if raw != raw or raw in (float("inf"), float("-inf")):  # NaN / inf guard
            raw = 0.0
        # squash via tanh-like: x / (1 + |x|)  →  guaranteed (-1, 1)
        floats.append(raw / (1.0 + abs(raw)))
    return floats


def _new_skill_id() -> str:
    """Mint a fresh ``SK-XXXXXX`` id (uppercase hex prefix)."""
    return f"SK-{uuid.uuid4().hex[:8].upper()}"


def _build_default_payload(topic: str, content: str, dim: int) -> dict:
    """Build a P0-complete dict suitable for :func:`validate_or_waste`.

    All P0 fields are populated with conservative defaults so the validator
    succeeds; any value the user provides via flags overrides the default.
    """
    now = datetime.utcnow()
    return {
        "id": _new_skill_id(),
        "content": content or topic,
        "neural_repr": _derive_neural_repr(topic, dim),
        "symbolic_logic": SymbolicLogic(
            pre={"input_topic": topic},
            post={"derived_skill": True},
        ).model_dump(),
        "validation_score": 0.0,        # filled by Sprint 3 verifier
        "signal_weight": 0.5,            # neutral starting weight
        "emergence_potential": 0.5,      # neutral
        "domain_centrality": 0.0,        # filled by Sprint 6 SkillGraph
        "rvf_fragments": [],
        "audit_evidence": [
            AuditEvidence(timestamp=now).model_dump(),
        ],
        "collision_candidates": [],
        "created_at": now,
        "updated_at": now,
        "synthesis_method": "manual",
        "source_data_type": "user_instruction",
        "trigger_keywords": [topic.lower()],
        "tags": ["sprint-1", "stub-embedding"],
        "description": f"Auto-created from topic: {topic}",
    }


def _print_node_summary(node: SkillNode, *, as_json: bool) -> None:
    """Pretty-print a SkillNode (or dump full JSON when ``--json``)."""
    if as_json:
        console.print_json(node.model_dump_json(indent=2))
        return

    ok(f"created [id]{node.id}[/id]  [muted]({len(node.neural_repr)} dims)[/muted]")
    info(f"content       : {node.content}")
    info(f"validation    : {node.validation_score:.2f}")
    info(f"signal_weight : {node.signal_weight:.2f}")
    info(f"emergence     : {node.emergence_potential:.2f}")
    info(f"centrality    : {node.domain_centrality:.2f}")
    info(f"audit events  : {len(node.audit_evidence)}")


def _print_waste_diagnosis(waste: WasteCorpusEntry) -> None:
    """Show why the payload was demoted (Sprint 5 RVF pipeline picks it up)."""
    fail(
        cause=f"validation_failed → demoted to {waste.waste_id}",
        reason=waste.failure_reason.splitlines()[0] if waste.failure_reason else "unknown",
        hint="see `sf3 rvf list --waste-id ...` (Sprint 5) or fix P0 fields and retry.",
    )
    if waste.failure_reason:
        console.print()
        console.print("[muted]Full validation error:[/muted]")
        console.print(waste.failure_reason)


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------


@app.command("new")
def skill_new(
    topic: str = typer.Option(
        ...,
        "--topic",
        "-t",
        help="Seed topic used to derive a deterministic embedding (Sprint 1 placeholder).",
    ),
    content: str = typer.Option(
        "",
        "--content",
        "-c",
        help="Human-readable description; defaults to --topic when empty.",
    ),
    dim: int = typer.Option(
        NEURAL_REPR_MIN_DIM,
        "--dim",
        help=f"neural_repr dimension ({NEURAL_REPR_MIN_DIM}..{NEURAL_REPR_MAX_DIM}).",
        min=NEURAL_REPR_MIN_DIM,
        max=NEURAL_REPR_MAX_DIM,
    ),
    output: Path | None = typer.Option(
        None,
        "--output",
        "-o",
        help="Write the SkillNode to this path (JSON). When omitted, only print to stdout.",
    ),
    dry_run: bool = typer.Option(
        False,
        "--dry-run",
        help="Validate and print, but do not write to disk (overrides --output).",
    ),
    as_json: bool = typer.Option(
        False,
        "--json",
        help="Emit raw JSON to stdout (good for piping).",
    ),
) -> None:
    """Generate a new SkillNode and route P0 failures to the waste pool.

    Sprint 1 acceptance criteria (plan §6):
      1. ``sf3 skill new --topic X`` exits 0 and prints a SkillNode.
      2. P0 validation is enforced (try ``--dim 100`` to see the failure path).
    """
    payload = _build_default_payload(topic=topic, content=content, dim=dim)
    outcome = validate_or_waste(payload)

    # ── Failure path: P0 validation failed → WasteCorpusEntry ───────────
    if isinstance(outcome, WasteCorpusEntry):
        _print_waste_diagnosis(outcome)
        raise typer.Exit(code=1)

    # ── Happy path: SkillNode is valid ──────────────────────────────────
    _print_node_summary(outcome, as_json=as_json)

    if dry_run:
        warn("--dry-run set; SkillNode not written to disk.")
        raise typer.Exit(code=0)

    if output is not None:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(outcome.model_dump_json(indent=2), encoding="utf-8")
        ok(f"wrote [field]{output}[/field]")


@app.command("check")
def skill_check(
    path: Path = typer.Argument(..., help="Path to a SkillNode JSON file."),
) -> None:
    """Validate an existing SkillNode JSON file (Sprint 1 minimal version)."""
    if not path.exists():
        fail("file_not_found", reason=str(path), hint="check the path and retry.")
        raise typer.Exit(code=1)

    raw = json.loads(path.read_text(encoding="utf-8"))
    outcome = validate_or_waste(raw)
    if isinstance(outcome, WasteCorpusEntry):
        _print_waste_diagnosis(outcome)
        raise typer.Exit(code=1)

    ok(f"valid SkillNode: [id]{outcome.id}[/id]")


def _load_skill(skill_id: str, *, file: Path | None = None) -> SkillNode | None:
    """Load a SkillNode from --file (priority) or the SQLiteIndex."""
    if file is not None:
        if not file.exists():
            fail("file_not_found", reason=str(file))
            return None
        return SkillNode(**json.loads(file.read_text(encoding="utf-8")))
    from sf3.storage.sqlite_index import SQLiteIndex

    return SQLiteIndex().get(skill_id)


def _save_skill(node: SkillNode, *, file: Path | None = None) -> None:
    """Persist a SkillNode to --file (priority) and/or the SQLiteIndex + Shard."""
    if file is not None:
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(node.model_dump_json(indent=2), encoding="utf-8")
        ok(f"wrote [field]{file}[/field]")
        return
    from sf3.storage.shard_manager import ShardManager
    from sf3.storage.sqlite_index import SQLiteIndex

    SQLiteIndex().upsert(node)
    ShardManager().write(node)
    ok(f"persisted to SQLiteIndex + ShardManager: [id]{node.id}[/id]")


@app.command("opt")
def skill_opt(
    skill_id: str = typer.Argument(..., help="SkillNode id to optimize."),
    deep: bool = typer.Option(
        False,
        "--deep",
        help="Run the content-level ContentOptimizer (v3.2). Default: signal-only.",
    ),
    deep_llm: bool = typer.Option(
        False,
        "--deep-llm",
        help=(
            "Sprint 9 Step 2: implies --deep AND enables R9 LLM rewrites "
            "for this command (sets SF3_LLM_REWRITE=1 transiently)."
        ),
    ),
    file: Path | None = typer.Option(
        None,
        "--file",
        "-f",
        help="Load/save the SkillNode from this JSON file instead of SQLiteIndex.",
    ),
    dry_run: bool = typer.Option(
        False,
        "--dry-run",
        help="Compute optimizations and print, but do not persist.",
    ),
    as_json: bool = typer.Option(False, "--json", help="Emit JSON to stdout."),
) -> None:
    """Optimize a SkillNode (Sprint 3 signal + Sprint 3+ deep content).

    * default (signal-only): bumps ``signal_weight`` by ``boost_factor``
      (plan §4.2 P1).
    * ``--deep``: additionally runs ``ContentOptimizer`` (lint + hill-climb
      patches; plan §6.5.1 — never decreases the validation_score).
    """
    from sf3.factory import LifecycleOrchestrator

    node = _load_skill(skill_id, file=file)
    if node is None:
        fail("skill_not_found", reason=f"no SkillNode with id={skill_id}")
        raise typer.Exit(code=1)

    before_signal = node.signal_weight
    before_score = node.validation_score

    # --deep-llm is sugar for "--deep AND enable R9 for this run only".
    effective_deep = deep or deep_llm
    import os as _os
    prev_env = _os.environ.get("SF3_LLM_REWRITE")
    if deep_llm:
        _os.environ["SF3_LLM_REWRITE"] = "1"
    try:
        LifecycleOrchestrator().optimize(node, deep=effective_deep)
    finally:
        # Restore the env exactly as we found it.
        if deep_llm:
            if prev_env is None:
                _os.environ.pop("SF3_LLM_REWRITE", None)
            else:
                _os.environ["SF3_LLM_REWRITE"] = prev_env
    report = node.__dict__.pop("last_optimization_report", None)

    if as_json:
        out = {
            "id": node.id,
            "signal_weight": {"before": before_signal, "after": node.signal_weight},
            "validation_score": {"before": before_score, "after": node.validation_score},
            "deep": effective_deep,
            "deep_llm": deep_llm,
            "patches": [
                {
                    "rule": p.rule,
                    "field": p.field,
                    "delta_score": p.delta_score,
                    "note": p.note,
                }
                for p in (report.proposals_applied if report else [])
            ],
        }
        console.print_json(json.dumps(out))
    else:
        ok(f"optimized [id]{node.id}[/id] (deep={deep})")
        info(
            f"signal_weight    : {before_signal:.4f} → {node.signal_weight:.4f}  "
            f"(Δ {node.signal_weight - before_signal:+.4f})"
        )
        if deep and report is not None:
            info(
                f"validation_score : {before_score:.4f} → {node.validation_score:.4f}  "
                f"(Δ {report.improvement:+.4f})"
            )
            info(f"patches applied  : {len(report.proposals_applied)}")
            for p in report.proposals_applied:
                info(f"  · {p.rule:32s} field={p.field:22s} Δ={p.delta_score:+.4f}")
        elif deep:
            warn("deep=True but no optimizer report attached")

    if dry_run:
        warn("--dry-run set; changes not persisted.")
        raise typer.Exit(code=0)

    _save_skill(node, file=file)


@app.command("verify")
def skill_verify(
    skill_id: str = typer.Argument(..., help="SkillNode id to verify."),
    file: Path | None = typer.Option(None, "--file", "-f", help="Load from JSON file."),
    as_json: bool = typer.Option(False, "--json", help="Emit JSON to stdout."),
) -> None:
    """Neuro-symbolic verifier (papers/neuro_symbolic — Phase-0 #1)."""
    from sf3.factory import LifecycleOrchestrator

    node = _load_skill(skill_id, file=file)
    if node is None:
        fail("skill_not_found", reason=f"no SkillNode with id={skill_id}")
        raise typer.Exit(code=1)

    causality = LifecycleOrchestrator().verify(node)
    if as_json:
        console.print_json(json.dumps({"id": node.id, **causality}, default=str))
    else:
        ok(f"verified [id]{node.id}[/id]")
        info(f"causality_score : {causality['score']:.4f}")
        info(f"conflict_free   : {causality['conflict_free']}")
        info(f"log             : {causality['log']}")


@app.command("register-meta")
def skill_register_meta(
    force: bool = typer.Option(
        False,
        "--force",
        help=(
            "Re-register even when SK-SF3-META already exists in SQLite. "
            "Default behaviour errors out to protect an in-progress meta reflect."
        ),
    ),
    dry_run: bool = typer.Option(
        False,
        "--dry-run",
        help="Build and verify SK-SF3-META but do not persist to SQLite / shards.",
    ),
    as_json: bool = typer.Option(False, "--json", help="Emit JSON to stdout."),
) -> None:
    """Sprint 9 Step 4 — register `SK-SF3-META` (sf3 self-registration).

    The canonical payload lives in :mod:`sf3.factory.meta_skill`; this
    command only handles the on-disk side effects (SQLite + shard) and
    refuses to clobber an existing meta node without ``--force``.
    """
    from sf3.factory.meta_skill import META_SKILL_ID, build_sk_sf3_meta
    from sf3.storage.shard_manager import ShardManager
    from sf3.storage.sqlite_index import SQLiteIndex

    idx = SQLiteIndex()
    existing = idx.get(META_SKILL_ID)
    if existing is not None and not force:
        fail(
            "meta_already_registered",
            reason=(
                f"{META_SKILL_ID} is already in SQLite (score={existing.validation_score:.3f}). "
                "Pass --force to re-register."
            ),
        )
        raise typer.Exit(code=1)

    node = build_sk_sf3_meta()
    payload = {
        "id": node.id,
        "validation_score": node.validation_score,
        "conflict_free": node.symbolic_logic.conflict_free,
        "pre_keys": sorted(node.symbolic_logic.pre.keys()),
        "post_keys": sorted(node.symbolic_logic.post.keys()),
        "tags": list(node.tags),
        "force": force,
        "dry_run": dry_run,
        "was_existing": existing is not None,
    }

    if not dry_run:
        idx.upsert(node)
        ShardManager().write(node)

    if as_json:
        console.print_json(json.dumps(payload, default=str))
        return

    verb = "re-registered" if existing is not None else "registered"
    if dry_run:
        warn("--dry-run: SK-SF3-META built but NOT persisted.")
    else:
        ok(f"{verb} [id]{node.id}[/id]")
    info(f"validation_score : {node.validation_score:.4f}")
    info(f"conflict_free    : {node.symbolic_logic.conflict_free}")
    info(f"pre  keys        : {', '.join(payload['pre_keys'])}")
    info(f"post keys        : {', '.join(payload['post_keys'])}")
    info(f"tags             : {', '.join(payload['tags'])}")


@app.command("reflect")
def skill_reflect(
    skill_id: str | None = typer.Argument(
        None,
        help="SkillNode id to reflect on. Omit when using --all.",
    ),
    all_: bool = typer.Option(
        False,
        "--all",
        help="Reflect every SkillNode in SQLite (ordered by signal_weight DESC).",
    ),
    limit: int = typer.Option(
        0,
        "--limit",
        help="Cap the number of nodes processed when --all is set (0 = no cap).",
    ),
    order: str = typer.Option(
        "signal_desc",
        "--order",
        help=(
            "Sort corpus before --limit. One of: signal_desc (default), signal_asc, "
            "score_desc, score_asc, topo_asc, topo_desc. Aliases 'desc' / 'asc' map "
            "to signal_desc / signal_asc. topo_asc reflects upstream (depends_on "
            "target) nodes before downstream; topo_desc reverses that. Cycles or a "
            "corpus with no depends_on edges fall back to signal_desc automatically "
            "(see summary.ordering_source for the resolved strategy)."
        ),
    ),
    continue_on_error: bool = typer.Option(
        True,
        "--continue-on-error/--fail-fast",
        help="When --all is set, swallow per-node exceptions (default) or stop at the first.",
    ),
    shallow: bool = typer.Option(
        False,
        "--shallow",
        help="Only run verify (skip optimize and ARE). Mutually exclusive with --deep-llm.",
    ),
    no_are: bool = typer.Option(
        False,
        "--no-are",
        help="Skip the ARE round (CAF cascade + metaphor RVF revival).",
    ),
    deep_llm: bool = typer.Option(
        False,
        "--deep-llm",
        help="Enable R9 LLM rewrites during the optimize stage (sets SF3_LLM_REWRITE=1 transiently).",
    ),
    file: Path | None = typer.Option(
        None,
        "--file",
        "-f",
        help="Load/save the SkillNode from this JSON file instead of SQLiteIndex (single-node mode only).",
    ),
    dry_run: bool = typer.Option(
        False,
        "--dry-run",
        help="Run reflect and print the report, but do not persist node changes or write the report file.",
    ),
    as_json: bool = typer.Option(False, "--json", help="Emit JSON to stdout."),
    report_dir: Path = typer.Option(
        Path("analysis_runs/reflect_reports"),
        "--report-dir",
        help="Directory to write ReflectReport JSON files into.",
    ),
) -> None:
    """Sprint 9 Step 3 (single) / Step 3.5 (batch) outer loop.

    Single-node form (default):
        sf3 skill reflect <id> [--shallow|--no-are|--deep-llm]

    Batch form:
        sf3 skill reflect --all [--limit N] [--shallow|--no-are|--deep-llm]
                                [--continue-on-error/--fail-fast]

    The batch form runs `reflect_batch` over every SkillNode in SQLite
    (signal_weight DESC), shares the same ARE corpus snapshot across all
    per-node calls, and writes summary.{md,json} into a
    `<report-dir>/reflect-batch-<ISO>/` subdirectory along with the
    per-node JSON reports.
    """
    from sf3.factory import LifecycleOrchestrator

    # ── Argument validation (combinations across single / batch) ───────
    if shallow and deep_llm:
        fail(
            "incompatible_flags",
            reason="--shallow disables optimize, so --deep-llm has no effect.",
        )
        raise typer.Exit(code=2)
    if all_ and skill_id is not None:
        fail(
            "incompatible_flags",
            reason="Pass either a positional skill_id OR --all, not both.",
        )
        raise typer.Exit(code=2)
    if not all_ and skill_id is None:
        fail(
            "missing_argument",
            reason="Provide a SkillNode id, or pass --all to reflect every node.",
        )
        raise typer.Exit(code=2)
    if all_ and file is not None:
        fail(
            "incompatible_flags",
            reason="--file is not supported with --all; use SQLite-backed corpus.",
        )
        raise typer.Exit(code=2)
    if order not in (
        "signal_desc",
        "signal_asc",
        "score_desc",
        "score_asc",
        "topo_asc",
        "topo_desc",
        "desc",
        "asc",
    ):
        fail(
            "invalid_flag",
            reason=(
                f"--order must be one of signal_desc/signal_asc/score_desc/"
                f"score_asc/topo_asc/topo_desc, got {order!r}."
            ),
        )
        raise typer.Exit(code=2)

    # ── Batch path ─────────────────────────────────────────────────────
    if all_:
        _skill_reflect_batch(
            shallow=shallow,
            no_are=no_are,
            deep_llm=deep_llm,
            limit=limit,
            order=order,
            continue_on_error=continue_on_error,
            dry_run=dry_run,
            as_json=as_json,
            report_dir=report_dir,
        )
        return

    # ── Single-node path (Step 3) ──────────────────────────────────────
    assert skill_id is not None  # guaranteed by validation above
    node = _load_skill(skill_id, file=file)
    if node is None:
        fail("skill_not_found", reason=f"no SkillNode with id={skill_id}")
        raise typer.Exit(code=1)

    # Build the ARE corpus / waste set from SQLite when applicable. We
    # intentionally do this even when --file is used, so a one-off SkillNode
    # off-disk still gets reflected against the full live index.
    are_corpus: list[SkillNode] | None = None
    are_waste = None
    if not shallow and not no_are:
        import sqlite3

        from sf3.schema import WasteCorpusEntry
        from sf3.storage.sqlite_index import SQLiteIndex

        idx = SQLiteIndex()
        with sqlite3.connect(idx.path) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                "SELECT payload_json FROM skill_nodes ORDER BY signal_weight DESC"
            ).fetchall()
            are_corpus = [SkillNode(**json.loads(r["payload_json"])) for r in rows]
            try:
                w_rows = conn.execute(
                    "SELECT payload_json FROM waste_corpus"
                ).fetchall()
                are_waste = [
                    WasteCorpusEntry(**json.loads(r["payload_json"])) for r in w_rows
                ]
            except sqlite3.OperationalError:
                are_waste = None

    report = LifecycleOrchestrator().reflect(
        node,
        shallow=shallow,
        deep_llm=deep_llm,
        run_are=not no_are,
        are_corpus=are_corpus,
        are_waste=are_waste,
    )

    # ── Persist node changes (unless rollback fired or --dry-run) ──────
    if not dry_run and not report.rollback_triggered:
        _save_skill(node, file=file)
    elif dry_run:
        warn("--dry-run set; node changes not persisted.")

    # ── Persist ReflectReport (unless --dry-run) ───────────────────────
    if not dry_run:
        report_dir.mkdir(parents=True, exist_ok=True)
        iso = datetime.utcnow().strftime("%Y%m%dT%H%M%S")
        out_path = report_dir / f"reflect-{node.id}-{iso}.json"
        out_path.write_text(report.model_dump_json(indent=2), encoding="utf-8")

    if as_json:
        console.print_json(report.model_dump_json())
        return

    # ── Human summary ──────────────────────────────────────────────────
    ok(f"reflected [id]{node.id}[/id]")
    mode_bits = []
    if report.shallow:
        mode_bits.append("shallow")
    if report.deep_llm:
        mode_bits.append("deep-llm")
    if report.are_ran:
        mode_bits.append("are")
    info(f"mode           : {' + '.join(mode_bits) or 'verify+optimize'}")
    info(
        f"score          : {report.before_validation_score:.4f} → "
        f"{report.after_validation_score:.4f}  (Δ {report.improvement:+.4f})"
    )
    info(f"optimize iters : {report.optimize_iterations}")
    info(f"optimize patches: {len(report.optimize_patches)}")
    for p in report.optimize_patches[:8]:
        info(
            f"  · {p['rule']:32s} field={p['field']:22s} Δ={p['delta_score']:+.4f}"
        )
    if len(report.optimize_patches) > 8:
        info(f"  ... and {len(report.optimize_patches) - 8} more")
    if report.are_report is not None:
        ar = report.are_report
        info(
            f"ARE            : layer1={ar.layer1_kept} layer2={ar.layer2_kept} "
            f"layer3={ar.layer3_routed} layer4={ar.layer4_curriculum}  "
            f"edges +{ar.edges_created}/~{ar.edges_updated}"
        )
        if ar.waste_revived_short or ar.waste_revived_long:
            info(
                f"waste revivals : short={ar.waste_revived_short} "
                f"long={ar.waste_revived_long}"
            )
    if report.rollback_triggered:
        warn(f"rollback fired : {report.rollback_reason}")


def _skill_reflect_batch(
    *,
    shallow: bool,
    no_are: bool,
    deep_llm: bool,
    limit: int,
    order: str,
    continue_on_error: bool,
    dry_run: bool,
    as_json: bool,
    report_dir: Path,
) -> None:
    """`sf3 skill reflect --all` body. See ``skill_reflect`` for flag semantics."""
    import sqlite3

    from sf3.factory import LifecycleOrchestrator
    from sf3.factory.reflect_summary import render_summary_md
    from sf3.schema import WasteCorpusEntry
    from sf3.storage.shard_manager import ShardManager
    from sf3.storage.sqlite_index import SQLiteIndex

    idx = SQLiteIndex()
    sm = ShardManager()

    # Load full corpus + waste (single SQLite read, shared across the batch).
    #
    # Step 12.3 — read from the new `skills` table (post-12.2 canonical
    # source), JOINed against `skill_metadata` for the `signal_weight
    # DESC` ordering. Reading from the legacy `skill_nodes` table here
    # was the root of the soft drift recorded in step 12.2's close log:
    # legacy rows lack the post-12.2 `domain` field, so reconstructed
    # SkillNodes came back with `domain=None`, and the dual-write upsert
    # then overwrote the canonical `skills.payload_json` with the
    # drifted value.
    with sqlite3.connect(idx.path) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            """
            SELECT s.payload_json
            FROM skills s
            LEFT JOIN skill_metadata m ON s.skill_id = m.skill_id
            ORDER BY m.signal_weight DESC
            """
        ).fetchall()
        # Fallback for the (rare) bootstrap case where `skills` is empty
        # but the legacy shadow has rows — e.g. a freshly-restored
        # backup that was never run through `sf3 admin migrate`.
        if not rows:
            rows = conn.execute(
                "SELECT payload_json FROM skill_nodes ORDER BY signal_weight DESC"
            ).fetchall()
        nodes = [SkillNode(**json.loads(r["payload_json"])) for r in rows]
        try:
            w_rows = conn.execute(
                "SELECT payload_json FROM waste_corpus"
            ).fetchall()
            waste: list[WasteCorpusEntry] | None = [
                WasteCorpusEntry(**json.loads(r["payload_json"])) for r in w_rows
            ]
        except sqlite3.OperationalError:
            waste = None
    info(f"corpus loaded: {len(nodes)} SkillNode(s) (limit={limit or 'none'})")

    summary = LifecycleOrchestrator().reflect_batch(
        nodes,
        shallow=shallow,
        deep_llm=deep_llm,
        run_are=not no_are,
        are_waste=waste,
        limit=limit,
        order=order,
        continue_on_error=continue_on_error,
    )

    # ── Persist updated nodes (skip rollback victims, skip --dry-run) ──
    persisted = 0
    if not dry_run:
        # `reflect_batch` mutated each SkillNode instance in place — we
        # look them up by id so we don't depend on the corpus ordering.
        node_by_id: dict[str, SkillNode] = {n.id: n for n in nodes}
        for r in summary["reports"]:
            if r["rollback_triggered"]:
                continue
            n = node_by_id.get(r["skill_id"])
            if n is None:
                continue
            idx.upsert(n)
            sm.write(n)
            persisted += 1
        info(f"persisted {persisted} SkillNode(s) to SQLite + shards")
    else:
        warn("--dry-run set; node changes not persisted.")

    # ── Persist batch artefacts ────────────────────────────────────────
    batch_dir = report_dir / f"reflect-batch-{summary['batch_id']}"
    if not dry_run:
        batch_dir.mkdir(parents=True, exist_ok=True)
        # Per-node JSON reports.
        for r in summary["reports"]:
            (batch_dir / f"reflect-{r['skill_id']}.json").write_text(
                json.dumps(r, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        # summary.json keeps the full materialised batch dict.
        (batch_dir / "summary.json").write_text(
            json.dumps(summary, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        # summary.md is the human-readable digest.
        (batch_dir / "summary.md").write_text(
            render_summary_md(summary), encoding="utf-8"
        )
        ok(f"batch artefacts -> {batch_dir}")

    # ── Stdout ─────────────────────────────────────────────────────────
    if as_json:
        console.print_json(json.dumps(summary, ensure_ascii=False))
        return

    agg = summary["aggregates"]
    ok(f"reflected --all  ({summary['node_count']} nodes)")
    info(f"duration       : {summary['total_duration_ms'] / 1000:.2f} s")
    info(
        f"Σ Δ score      : {agg['delta_score_total']:+.4f}  "
        f"rollbacks: {agg['rollback_total']}  "
        f"R9: {agg['r9_applied_total']}  "
        f"ARE edges: {agg['are_edges_written_total']}"
    )
    if summary["errors"]:
        warn(f"errors: {len(summary['errors'])} (see summary.json)")
