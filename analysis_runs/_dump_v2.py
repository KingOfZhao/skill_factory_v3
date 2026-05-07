import json
from pathlib import Path

r = json.loads(
    Path("analysis_runs/figma_to_flutter_optimize_v2.json").read_text(encoding="utf-8")
)
print(f"before score : {r['before']['validation_score']:.4f}")
print(f"after score  : {r['after']['validation_score']:.4f}")
print(f"delta        : {r['delta_score']:+.4f}")
print(f"pre  keys    : {r['before']['pre_keys']} -> {r['after']['pre_keys']}")
print(f"post keys    : {r['before']['post_keys']} -> {r['after']['post_keys']}")
print(f"tags         : -> {r['after']['tags_count']}")
print(f"keywords     : -> {r['after']['trigger_keywords_count']}")
print(f"collisions   : -> {r['after']['collision_candidates_count']}")

l1 = r["layer1_ai_rewrite"]
l2 = r["layer2_factory_lint"]
print(f"L1 notes     : {len(l1['notes'])}")
print(f"L1 elapsed   : {l1['elapsed_ms']:.2f} ms")
if l2["report"]:
    print(f"L2 patches   : {len(l2['report']['proposals_applied'])}")
else:
    print("L2 patches   : 0")

metrics = r["layer3_reverify"]["metrics"]
print(f"L3 metrics   : {metrics['passed']}/{metrics['total']} (GO={metrics['go']})")
print("\n-- 14 metrics details --")
for m in metrics["metrics"]:
    sign = "✓" if m["passed"] else "✗"
    op = "≤" if m["op"] == "le" else "≥"
    print(
        f"  [{sign}] {m['name']:32s} actual={m['actual']:>8.4f} {op} {m['threshold']:>6.2f}"
    )

print("\n-- L1 notes --")
for n in l1["notes"]:
    print(f"  · {n}")

if l2["report"]:
    print("\n-- L2 patches --")
    for p in l2["report"]["proposals_applied"]:
        print(f"  · {p['rule']:32s} field={p['field']:22s} Δ={p['delta_score']:+.4f}")
