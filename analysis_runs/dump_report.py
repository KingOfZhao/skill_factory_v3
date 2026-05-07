"""Pretty-print the JSON the analysis script produced."""

import json
from pathlib import Path

DATA = Path(__file__).parent / "figma_to_flutter_skill_node.json"
r = json.loads(DATA.read_text(encoding="utf-8"))

print("═══ static_analysis ═══")
sa = r["static_analysis"]
for k in (
    "lines", "char_len", "headers_total", "steps_count", "appendix_count",
    "pre_condition_bullets", "code_blocks", "has_retry_strategy",
    "has_screenshot_validation", "has_error_handling",
    "has_input_section", "has_output_section",
):
    print(f"  {k:30s}: {sa[k]}")
print(f"  code_lang_breakdown        : {sa['code_lang_breakdown']}")

print("\n═══ check_report (Sprint 3 lifecycle.check) ═══")
for k, v in r["check_report"].items():
    print(f"  {k:25s}: {v}")

print("\n═══ verify_report (papers/neuro_symbolic) ═══")
for k, v in r["verify_report"].items():
    print(f"  {k:25s}: {v}")

print("\n═══ collisions (papers/subgraph_collision) ═══")
for c in r["collisions"]:
    print(
        f"  with={c['with']:26s} overlap={c['overlap']:.3f}  conflict={c['conflict']:.3f}  "
        f"action={c['action']:8s} priority={c['priority']}"
    )

print(f"\n═══ rvf dry-run fragments (3 类共 {len(r['rvf_dry_run_fragments'])} 个) ═══")
by_type: dict[str, list] = {}
for f in r["rvf_dry_run_fragments"]:
    by_type.setdefault(f["type"], []).append(f)
for t, fs in by_type.items():
    print(f"  [{t}] × {len(fs)}")
    for f in fs[:3]:
        path = f.get("subtree_path") or "-"
        print(f"     · path={path:30s} conf={f['valid_confidence']:.2f}")

print(f"\n═══ DEAN ═══")
print(f"  should_expire_now: {r['dean_should_expire_now']}")

print("\n═══ 14-metric Go/No-Go ═══")
mr = r["metric_report"]
for m in mr["metrics"]:
    sign = "✓" if m["passed"] else "✗"
    op = "≤" if m["op"] == "le" else "≥"
    print(
        f"  [{sign}] {m['name']:32s} actual={m['actual']:>8.3f} {op} {m['threshold']:>6.2f}  ({m['unit']})"
    )
print(f"  → verdict: {'GO' if mr['go'] else 'NO-GO'}  ({mr['passed']}/{mr['total']})")

print("\n═══ SkillNode P1/P2 fields preview ═══")
sk = r["skill_node"]
for k in (
    "id", "validation_score", "signal_weight", "boost_factor",
    "emergence_potential", "domain_centrality", "schema_version",
    "synthesis_method", "source_data_type", "forgetting_state",
    "recall_cycle", "time_decay_tau",
):
    print(f"  {k:25s}: {sk.get(k)}")
print(f"  trigger_keywords         : {sk['trigger_keywords']}")
print(f"  tags                     : {sk['tags']}")
print(f"  collision_candidates     : {sk['collision_candidates']}")
print(f"  audit_evidence count     : {len(sk['audit_evidence'])}")
