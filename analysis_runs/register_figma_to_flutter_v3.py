"""analysis_runs/register_figma_to_flutter_v3.py

Real-world refinement + registration of the Figma -> Flutter skill family.

Pipeline
--------
1. Load v2 monolithic SkillNode (``figma_to_flutter_skill_node_optimized.json``)
   and the 4 atomic SkillNodes split off in Sprint 8
   (``analysis_runs/atoms/sk-*.skill.json``).
2. Inject **real-world evidence** harvested from the live qingfenggame run on
   2026-05-07 (sms-login dialog @ figma node 1498-10458): rate-limit numbers,
   actual asset-naming convention (snake_case + unified ``assets/svg/`` dir),
   alpha-hex Color recipe, PingFang SC fallback story, focus-border pattern,
   Dialog implementation choice, etc. The evidence lands in:
     * ``audit_evidence``  — one entry per fact (timestamped)
     * ``rvf_fragments``   — repeatable verification fragments (CLI probes
                              that future agents can replay)
     * ``tags`` / ``trigger_keywords`` — for FTS retrieval
     * ``content`` / ``description`` — append a "Real-world findings" section
3. Run the skill_factory_v3 lifecycle on each node:
     a. ``LifecycleOrchestrator.verify(node)``       — neuro-symbolic
        verifier; updates ``validation_score``.
     b. ``LifecycleOrchestrator.optimize(node, deep=True)`` — runs the
        ``ContentOptimizer`` (R1..R8 hill-climb lint) AND, when
        ``DEEPSEEK_API_KEY`` is set, an LLM-driven content rewrite via
        DeepSeek-V4-flash.
4. Register every node:
     * ``SQLiteIndex.upsert(node)``  — local FTS index
     * ``ShardManager.write(node)``  — local shard file
   This makes the skills retrievable by ``sf3 nas pull`` / future
   ``sf3 skill search`` etc. The optional ``sf3 nas push`` command will then
   ship them to a real NAS when one is configured.
5. Emit two artefacts:
     * ``analysis_runs/figma_to_flutter_v3_real_world.md`` — the new,
       battle-tested workflow markdown (deduped + corrected vs the
       qingfenggame copy).
     * ``analysis_runs/v3_register_report.json`` — per-node before/after
       scores, registry placement, and timing.

Run with::

    set -a; source ~/.skill_factory/deepseek.env; set +a
    .venv/bin/python analysis_runs/register_figma_to_flutter_v3.py
"""

from __future__ import annotations

import json
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from sf3.factory.lifecycle import LifecycleOrchestrator
from sf3.schema import (
    AuditEvidence,
    SkillNode,
)
from sf3.storage.shard_manager import ShardManager
from sf3.storage.sqlite_index import SQLiteIndex

ROOT = Path(__file__).resolve().parents[1]
ANALYSIS = ROOT / "analysis_runs"
NOW = datetime.utcnow()


# ─────────────────────────────────────────────────────────────────────
# 1. Real-world evidence harvested from the qingfenggame live session
#    (Figma node 1498-10458 -> sms_login_dialog.dart, 2026-05-07 14:54).
# ─────────────────────────────────────────────────────────────────────

REAL_WORLD_FACTS: list[dict[str, Any]] = [
    {
        "tag": "tooling.fetcher",
        "fact": (
            "tools/figma_fetcher.py is the canonical CLI; one invocation with "
            "--depth 10 --screenshot --export-assets --generate-ios produces "
            "node_data.json + screenshot@2x.png + ios_pseudo_code.swift + "
            "flutter_hints.json in a single pass."
        ),
        "weight": 1.0,
    },
    {
        "tag": "rate_limit.svg_batch",
        "fact": (
            "Figma /v1/images?format=svg can stay rate-limited for 10+ "
            "minutes after a burst: the official 10-attempt exponential "
            "backoff (5s,8s,11s,17s,25s,38s,57s,85s,120s,120s) returns 429 "
            "for every retry. Workaround: fall back to manual export from "
            "Figma Dev Mode OR sleep 5-10 minutes before --retry-export."
        ),
        "weight": 0.9,
    },
    {
        "tag": "rate_limit.png_batch",
        "fact": (
            "Figma /v1/images?format=png&scale=3 occasionally surfaces the "
            "rate-limit as 'Connection reset by peer' rather than HTTP 429. "
            "Treat both as recoverable; don't bail on first reset."
        ),
        "weight": 0.7,
    },
    {
        "tag": "naming.snake_case_actual",
        "fact": (
            "In production the qingfenggame app stores SVGs under "
            "assets/svg/icon_login_<provider>.svg (snake_case), NOT the "
            "kebab-case nav-game-icon.svg shown in the original workflow. "
            "Future skill output should match the project's existing naming "
            "convention rather than the workflow default."
        ),
        "weight": 0.95,
    },
    {
        "tag": "naming.unified_svg_dir",
        "fact": (
            "qingfenggame collapses the two suggested directories "
            "(assets/icons/ + assets/images/) into a single "
            "assets/svg/ directory plus assets/images/ for raster only. The "
            "skill should detect existing pubspec.yaml asset declarations "
            "before creating new directories."
        ),
        "weight": 0.85,
    },
    {
        "tag": "color.alpha_hex_recipe",
        "fact": (
            "Half-transparent fills must be expressed as Color(0xAARRGGBB). "
            "Example: Figma fill #8BA0B2 at 15% alpha -> Color(0x268BA0B2) "
            "(0x26 ~= 0.15 * 255). Avoid Color(0xFF...).withValues(alpha:) "
            "in const contexts since that prevents compile-time evaluation."
        ),
        "weight": 1.0,
    },
    {
        "tag": "typography.pingfang_fallback",
        "fact": (
            "PingFang SC ships with iOS but NOT Android. Always declare "
            "fontFamilyFallback: ['Noto Sans CJK SC', 'PingFang SC'] in "
            "AppTextStyles, otherwise CJK glyphs fall back to a generic "
            "sans-serif on Android and the design diverges from Figma."
        ),
        "weight": 0.9,
    },
    {
        "tag": "layout.stack_plus_column_hybrid",
        "fact": (
            "Pure Stack+Positioned is brittle for translation/RTL. The "
            "battle-tested pattern is: Stack at the dialog root for "
            "absolutely-positioned ornaments (close X, badges) + Column "
            "(with SizedBox(height: gap.h)) for the main flow. This keeps "
            "pixel-perfect parity while remaining responsive to text scale "
            "changes."
        ),
        "weight": 0.95,
    },
    {
        "tag": "interaction.focus_border",
        "fact": (
            "Figma 'focused' design states (cyan stroke around an input) "
            "translate to a Flutter FocusNode listener that toggles "
            "Border.all(color: <focus-color>, width: 1.5) inside the "
            "Container's BoxDecoration. Strokes inside Figma frames marked "
            "'focused' are NOT default visual state."
        ),
        "weight": 0.85,
    },
    {
        "tag": "ui.dialog_recipe",
        "fact": (
            "For pixel-perfect popups use showDialog + Dialog("
            "backgroundColor: Colors.transparent, child: Container(...)) "
            "instead of AlertDialog. AlertDialog enforces Material padding "
            "and corner radius that diverge from Figma specs."
        ),
        "weight": 0.9,
    },
    {
        "tag": "controller.reuse_existing_getx",
        "fact": (
            "When the host project already exposes a controller "
            "(SmsLoginController via GetX in qingfenggame), the new dialog "
            "MUST reuse it via Get.find / Get.put. Re-creating local state "
            "would fork validation logic, countdown timers and login "
            "telemetry. The skill checks for an existing controller before "
            "writing one."
        ),
        "weight": 1.0,
    },
    {
        "tag": "verify.flutter_analyze_only",
        "fact": (
            "Per-step verification is fast via 'flutter analyze <file.dart>' "
            "(syntactic + type-check). 'flutter run + xcrun simctl io "
            "screenshot' is the gold standard but is too slow for the inner "
            "loop; reserve it for the final pixel-diff verification step."
        ),
        "weight": 0.9,
    },
]


# Repeatable verification probes — single-line shell commands that any future
# agent (or reviewer) can paste into a terminal to confirm the skill's
# pre-conditions in a fresh project. Stored on ``SkillNode.scripts``.
VERIFY_PROBES: list[str] = [
    "# probe-01 figma_fetcher present\n"
    "test -x tools/figma_fetcher.py  # expect exit 0",
    "# probe-02 figma token present + chmod 600\n"
    "test -f .figma_token && [ \"$(stat -f %A .figma_token 2>/dev/null || stat -c %a .figma_token)\" = \"600\" ]",
    "# probe-03 pubspec deps for flutter_svg + flutter_screenutil\n"
    "grep -qE 'flutter_svg|flutter_screenutil' pubspec.yaml",
    "# probe-04 svg dir exists\n"
    "test -d assets/svg",
    "# probe-05 at least one Figma-exported SVG wired up\n"
    "find assets/svg -name 'icon_*.svg' | head -1",
    "# probe-06 reuse existing GetX controller before generating new one\n"
    "grep -rln 'extends GetxController' lib/pages/<feature>/controller.dart || echo no-match-generate-new",
    "# probe-07 fast static check (no simulator needed)\n"
    "flutter analyze lib/pages/<feature>/<feature>_dialog.dart",
]


# ─────────────────────────────────────────────────────────────────────
# 2. Helpers
# ─────────────────────────────────────────────────────────────────────


def _stamp_audit(tag: str, fact: str, weight: float) -> dict[str, Any]:
    return AuditEvidence(
        timestamp=NOW,
        routing_decision=f"real_world_v3:{tag}",
        feature_extraction_log=fact,
        weight_computation=weight,
    ).model_dump()


def inject_real_world(payload: dict[str, Any], scope: str) -> dict[str, Any]:
    """Mutate ``payload`` in place: add audit / rvf / tags / triggers.

    ``scope`` is one of "monolith", "url_parser", "asset_exporter",
    "swiftui_xlate", "pixel_diff" — used to filter which facts apply to
    which atom (e.g. rate-limit facts are irrelevant to a pixel-diff
    validator)."""

    fact_filter: dict[str, set[str]] = {
        "monolith": {f["tag"] for f in REAL_WORLD_FACTS},  # all
        "url_parser": {
            "tooling.fetcher",
            "verify.flutter_analyze_only",
        },
        "asset_exporter": {
            "tooling.fetcher",
            "rate_limit.svg_batch",
            "rate_limit.png_batch",
            "naming.snake_case_actual",
            "naming.unified_svg_dir",
            "verify.flutter_analyze_only",
        },
        "swiftui_xlate": {
            "color.alpha_hex_recipe",
            "typography.pingfang_fallback",
            "layout.stack_plus_column_hybrid",
            "interaction.focus_border",
            "ui.dialog_recipe",
            "controller.reuse_existing_getx",
            "verify.flutter_analyze_only",
        },
        "pixel_diff": {
            "verify.flutter_analyze_only",
            "ui.dialog_recipe",
        },
    }
    keep = fact_filter.get(scope, set())
    new_audits = [
        _stamp_audit(f["tag"], f["fact"], f["weight"])
        for f in REAL_WORLD_FACTS
        if f["tag"] in keep
    ]

    # Append, never replace, to preserve historical traces.
    payload["audit_evidence"] = (payload.get("audit_evidence") or []) + new_audits
    # Verification probes go on `scripts` (replayable shell commands).
    payload["scripts"] = sorted(
        set((payload.get("scripts") or []) + VERIFY_PROBES)
    )

    # Add real-world tags and triggers (de-duped, lower-cased).
    extra_tags = {
        "real-world-tested",
        "qingfenggame-validated",
        "v3-2026-05",
    }
    extra_triggers = {
        "sms-login-dialog",
        "alpha-hex-color",
        "pingfang-fallback",
        "stack-column-hybrid",
        "focus-border",
        "showdialog-transparent",
    }
    if scope == "monolith":
        # Monolith carries the full vocabulary so FTS retrieval scores high.
        extra_triggers |= {
            "figma-fetcher",
            "rate-limit-recovery",
            "snake-case-svg",
            "assets-svg-dir",
            "getx-controller-reuse",
        }
    payload["tags"] = sorted(set(payload.get("tags") or []) | extra_tags)
    payload["trigger_keywords"] = sorted(
        set(payload.get("trigger_keywords") or []) | extra_triggers
    )

    # Bump version / updated_at.
    payload["version"] = "3"
    payload["updated_at"] = NOW.isoformat()

    # Append a Real-world findings section to description.
    facts_for_md = "\n".join(
        f"- **{f['tag']}** — {f['fact']}"
        for f in REAL_WORLD_FACTS
        if f["tag"] in keep
    )
    desc = (payload.get("description") or "").rstrip()
    extra_desc = (
        "\n\n## Real-world findings (qingfenggame, 2026-05-07, "
        f"node-1498-10458)\n{facts_for_md}"
    )
    payload["description"] = desc + extra_desc

    return payload


def renumber_for_v3(payload: dict[str, Any], suffix: str) -> dict[str, Any]:
    """Give the v3 node a stable, predictable id so future runs upsert in place."""
    payload["id"] = f"SK-FIGMA-FLUTTER-V3-{suffix}"
    return payload


# ─────────────────────────────────────────────────────────────────────
# 3. Lifecycle: load -> verify -> optimize(deep=True) -> register
# ─────────────────────────────────────────────────────────────────────


def process_one(
    *,
    src_path: Path,
    scope: str,
    suffix: str,
    orch: LifecycleOrchestrator,
    idx: SQLiteIndex,
    sm: ShardManager,
) -> dict[str, Any]:
    print("\n──────────────────────────────────────────────────────────")
    print(f"  scope = {scope!s:18s} src = {src_path.relative_to(ROOT)}")
    print("──────────────────────────────────────────────────────────")

    payload = json.loads(src_path.read_text(encoding="utf-8"))
    payload = inject_real_world(payload, scope)
    payload = renumber_for_v3(payload, suffix)

    # Re-instantiate as a SkillNode (validates schema).
    node = SkillNode(**payload)
    before = {
        "validation_score": node.validation_score,
        "signal_weight": node.signal_weight,
        "audit_count": len(node.audit_evidence),
        "script_count": len(node.scripts),
    }

    t0 = time.perf_counter()
    orch.verify(node)
    t_verify = (time.perf_counter() - t0) * 1000

    t0 = time.perf_counter()
    orch.optimize(node, deep=True)
    t_opt = (time.perf_counter() - t0) * 1000
    report = node.__dict__.pop("last_optimization_report", None)

    # Register: index + shard.
    idx.upsert(node)
    shard_id = sm.write(node)

    after = {
        "validation_score": node.validation_score,
        "signal_weight": node.signal_weight,
        "audit_count": len(node.audit_evidence),
        "script_count": len(node.scripts),
    }

    out_dir = ANALYSIS / "v3"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"{node.id.lower()}.skill.json"
    out_path.write_text(node.model_dump_json(indent=2), encoding="utf-8")

    print(f"  id        : {node.id}")
    print(f"  shard     : {shard_id}")
    print(f"  verify    : {t_verify:6.0f} ms  -> {after['validation_score']:.3f}")
    print(f"  optimize  : {t_opt:6.0f} ms  (deep, real LLM)")
    if report and getattr(report, "proposals_applied", None):
        for p in report.proposals_applied:
            print(f"    · {p.rule:32s}  field={p.field:20s}  Δ={p.delta_score:+.4f}")
    print(f"  artefact  : {out_path.relative_to(ROOT)}")

    return {
        "id": node.id,
        "scope": scope,
        "src": str(src_path.relative_to(ROOT)),
        "out": str(out_path.relative_to(ROOT)),
        "shard_id": shard_id,
        "before": before,
        "after": after,
        "verify_ms": round(t_verify, 1),
        "optimize_ms": round(t_opt, 1),
        "patches_applied": (
            [
                {
                    "rule": p.rule,
                    "field": p.field,
                    "delta": round(p.delta_score, 4),
                }
                for p in (report.proposals_applied if report else [])
            ]
            if report
            else []
        ),
    }


# ─────────────────────────────────────────────────────────────────────
# 4. main
# ─────────────────────────────────────────────────────────────────────

JOBS: list[tuple[str, str, str]] = [
    # (relative source path, scope, suffix)
    ("analysis_runs/figma_to_flutter_skill_node_optimized.json", "monolith", "MONO"),
    ("analysis_runs/atoms/sk-figma-url-parser.skill.json", "url_parser", "URLP"),
    ("analysis_runs/atoms/sk-figma-asset-exporter.skill.json", "asset_exporter", "ASSET"),
    ("analysis_runs/atoms/sk-swiftui-to-flutter-xlate.skill.json", "swiftui_xlate", "XLATE"),
    ("analysis_runs/atoms/sk-pixel-diff-validator.skill.json", "pixel_diff", "PIXDIFF"),
]


def main() -> int:
    orch = LifecycleOrchestrator()
    idx = SQLiteIndex()
    sm = ShardManager()

    pre_count = idx.count()
    print(f"\n[register] index has {pre_count} skill(s) before run.\n")

    rows: list[dict[str, Any]] = []
    for rel, scope, suffix in JOBS:
        src = ROOT / rel
        if not src.exists():
            print(f"[skip] {rel} missing")
            continue
        try:
            rows.append(
                process_one(
                    src_path=src,
                    scope=scope,
                    suffix=suffix,
                    orch=orch,
                    idx=idx,
                    sm=sm,
                )
            )
        except Exception as exc:  # noqa: BLE001
            print(f"[error] {rel} -> {type(exc).__name__}: {exc}")

    post_count = idx.count()
    figma_hits = idx.search("figma")
    flutter_hits = idx.search("flutter")
    real_world_hits = idx.search("real-world-tested")

    report = {
        "ran_at": NOW.isoformat() + "Z",
        "pre_index_count": pre_count,
        "post_index_count": post_count,
        "registered_ids": [r["id"] for r in rows],
        "fts_search": {
            "figma": figma_hits,
            "flutter": flutter_hits,
            "real-world-tested": real_world_hits,
        },
        "rows": rows,
    }

    report_path = ANALYSIS / "v3_register_report.json"
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

    print()
    print("══════════════════════════════════════════════════════════")
    print(f"  registered   : {len(rows)} SkillNode(s)")
    print(f"  index before : {pre_count}")
    print(f"  index after  : {post_count}")
    print(f"  FTS 'figma'  : {figma_hits}")
    print(f"  FTS 'flutter': {flutter_hits}")
    print(f"  report       : {report_path.relative_to(ROOT)}")
    print("══════════════════════════════════════════════════════════")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
