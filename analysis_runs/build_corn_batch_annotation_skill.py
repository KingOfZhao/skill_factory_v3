#!/usr/bin/env python3
"""analysis_runs/build_corn_batch_annotation_skill.py

Use the SF3 standard pipeline to build the *corn-batch-annotation* skill
for the Cylindrical_identification project. NOT a hand-rolled script —
this drives the full SF3 lifecycle:

    generate   →   verify (causality / RVF) → optimize → collide
        ↓                                                   ↓
  SkillNode                                       audit + dean expiry
        ↓
  persist into corn_knowledge_graph.json
        ↓
  emit SKILL.md + implementation script

The user's request: "对 pic/ 下的所有图片批量标注, 输出到 picOUT/"
becomes a first-class capability node in the SF3 skill graph alongside
the 57 nodes that batch_ingest_corn_project.py already produced.
"""
from __future__ import annotations

import json
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from sf3.collision import Auditor, SubgraphCollider  # noqa: E402
from sf3.collision.dean_expire import DEANExpiry  # noqa: E402
from sf3.factory import LifecycleOrchestrator  # noqa: E402
from sf3.llm.mock import MockProvider  # noqa: E402
from sf3.schema import (  # noqa: E402
    AuditEvidence,
    SkillNode,
    SymbolicLogic,
    WasteCorpusEntry,
    validate_or_waste,
)

EXISTING_GRAPH = (
    ROOT / "analysis_runs" / "corn_knowledge_graph" /
    "corn_knowledge_graph.json"
)
OUT_DIR = ROOT / "analysis_runs" / "corn_knowledge_graph"
SKILL_DST = Path(
    "/Users/administruter/Desktop/AI_study/skills/corn-batch-annotation"
)


# ---------------------------------------------------------------------------
# 1. Capability description (the "prompt" for SF3)
# ---------------------------------------------------------------------------

CAPABILITY_PROMPT = """\
Capability: corn-batch-annotation

Goal:
    Batch-annotate every original corn image under
    /Users/administruter/Desktop/Cylindrical_identification/pic/
    using the currently deployed Det model (corn_det_best.pt = v8j) and
    Pose model (corn_pose_best.pt = v5), and emit per-image
    visualization + structured JSON to picOUT/.

Pre-conditions (input contract):
    - src_dir exists and contains at least one .jpg/.jpeg/.png/.webp
    - dst_dir exists or will be created (writable)
    - corn_identifier.detect_offline is importable
    - corn_identifier.draw_annotations is importable
    - models/corn_det_best.pt OR models/corn_pose_best.pt exists
    - cv2 + PIL importable

Post-conditions (output contract):
    - For each input image foo.jpg, picOUT/ contains:
        * foo_annotated.jpg  (PIL-drawn 4-keypoint visualization)
        * foo.json           (bbox + 4 keypoints + grasp_score)
    - picOUT/_summary.json   (n_images + n_corns_total + per-image stats)
    - picOUT/_audit.md       (SF3 audit trail)

Non-goals:
    - NOT training. Reuses currently deployed models (do not retrain).
    - NOT data ingestion into corn_dataset/. Output is review-only.
    - NOT online API. Pure offline (corn_type='auto' = Det+Pose merge).

Failure modes (and graceful behaviour):
    - Single image inference fails → log error, continue; mark image in summary
    - Model files missing → fallback to yolov8n.pt (corn_identifier already
      handles this internally via detect_offline)
    - Corrupted image → catch exception, mark as 'image_load_failed'

Reuses existing project capabilities:
    - SK-CORN-DET-V8J  (currently deployed Det model)
    - SK-CORN-POSE-V5  (currently deployed Pose model)
    - SK-CAP-DIRECTION (front/back keypoint direction)

Operational invariants:
    - C4 harness_pre_deploy: NOT applicable (pure inference, no deploy)
    - C5 no_polluted_ingest: PASS (writes to picOUT/ not corn_dataset/)
    - Idempotent: rerun overwrites same files, no state corruption
"""


# ---------------------------------------------------------------------------
# 2. Build SkillNode payload from the capability prompt
# ---------------------------------------------------------------------------

def _embed(text: str, dim: int = 384) -> list[float]:
    return MockProvider().embed(text, dim=dim)


def _now() -> datetime:
    return datetime.utcnow()


def build_initial_node() -> dict:
    """Build initial SkillNode payload reflecting the capability_prompt.

    pre/post are explicit machine-checkable contracts (RVF will validate
    causality_integrity from these).
    """
    pre = {
        "src_dir_exists": True,
        "src_dir_has_images": True,
        "dst_dir_writable": True,
        "model_corn_det_best_pt": "models/corn_det_best.pt",
        "model_corn_pose_best_pt": "models/corn_pose_best.pt",
        "image_extensions": [".jpg", ".jpeg", ".png", ".webp", ".bmp"],
        "skip_pattern": ["_grasp_plan", "_annotated", "_visualized"],
        "corn_type": "auto",
        "max_corns_default": 10,
        "depends_on_modules": [
            "corn_identifier.detect_offline",
            "corn_identifier.draw_annotations",
            "grasp_planner.score_graspability",
        ],
    }
    post = {
        "per_image_outputs": [
            "{stem}_annotated{suffix}",
            "{stem}.json",
        ],
        "global_outputs": [
            "_summary.json",
            "_audit.md",
        ],
        "json_schema_keys": [
            "id", "bbox", "front", "back", "center_cut",
            "conf", "direction_confidence", "grasp_score",
        ],
        "idempotent": True,
        "side_effects": "writes to dst_dir only",
        "expected_throughput_imgs_per_sec": 0.5,
    }
    return {
        "id": "SK-CAP-CORN-BATCH-ANNOTATION",
        "content": (
            "批量标注 pic/ 下原图到 picOUT/ — 复用部署中的 Det v8j + Pose v5, "
            "每张图产 _annotated.jpg + .json, 总产 _summary.json + _audit.md"
        ),
        "neural_repr": _embed(CAPABILITY_PROMPT),
        "symbolic_logic": SymbolicLogic(pre=pre, post=post).model_dump(),
        "validation_score": 0.0,  # filled by .verify()
        "signal_weight": 0.7,
        "emergence_potential": 0.6,
        "domain_centrality": 0.0,  # filled by build_centrality
        "rvf_fragments": [],
        "audit_evidence": [
            AuditEvidence(
                timestamp=_now(),
                routing_decision="capability_synthesis_seed",
            ).model_dump()
        ],
        "collision_candidates": [
            "SK-CORN-DET-V8J",
            "SK-CORN-POSE-V5",
            "SK-CAP-DIRECTION",
            "SK-CAP-OFFLINE-DEPLOY",
        ],
        "synthesis_method": "program_synthesis",
        "source_data_type": "user_instruction",
        "trigger_keywords": [
            "批量标注", "annotate", "annotation", "pic/", "picOUT/",
            "标注图片", "可视化", "玉米标注",
            "corn-batch-annotation", "batch_annotate",
        ],
        "tags": [
            "corn", "capability", "inference", "annotation",
            "deployed-models-reuse", "non-training",
        ],
        "description": CAPABILITY_PROMPT[:500],
        "created_at": _now(),
        "updated_at": _now(),
    }


# ---------------------------------------------------------------------------
# 3. Drive the SF3 lifecycle on the new node
# ---------------------------------------------------------------------------

def run_pipeline() -> dict:
    started = time.perf_counter()

    # ── S1. Build initial SkillNode ─────────────────────────────────────
    payload = build_initial_node()
    initial = validate_or_waste(payload)
    if isinstance(initial, WasteCorpusEntry):
        return {
            "ok": False,
            "stage": "schema_validation",
            "reason": initial.failure_reason,
            "raw_payload_keys": list(initial.raw_payload.keys())
            if isinstance(initial.raw_payload, dict) else None,
        }

    audit = Auditor()
    initial = audit.append_audit(
        initial,
        feature_log="S1: pre/post symbolic_logic populated; embedding generated; collision_candidates declared",
        weight=1.0,
        decision="lifecycle_S1_initial_payload_validated",
    )

    # ── S2. verify() — causality / RVF → status gate ───────────────────
    orch = LifecycleOrchestrator()
    causality_S2 = orch.verify(initial)
    initial = audit.append_audit(
        initial,
        feature_log=(
            f"S2 RVF causality: integrity={causality_S2['score']:.3f} "
            f"log_entries={len(causality_S2['log'])}"
        ),
        weight=causality_S2["score"],
        decision=(
            f"S2_verified score={initial.validation_score:.3f} "
            f"status={initial.status} conflict_free={causality_S2['conflict_free']}"
        ),
    )

    # ── S3. SubgraphCollider — find related nodes in existing graph ─────
    collider = SubgraphCollider()
    if not EXISTING_GRAPH.exists():
        raise FileNotFoundError(
            f"Existing corn graph not found at {EXISTING_GRAPH}. "
            f"Run batch_ingest_corn_project.py first."
        )
    existing = json.loads(EXISTING_GRAPH.read_text(encoding="utf-8"))
    existing_nodes_raw = existing.get("nodes", [])

    collisions: list[dict] = []
    relations: list[dict] = []
    for raw in existing_nodes_raw:
        try:
            other = SkillNode(**raw)
        except Exception:
            continue
        rec = collider.collide(initial, other)
        if rec.overlap_score >= 0.3 or rec.conflict_score >= 0.3:
            collisions.append({
                "other": other.id,
                "overlap": rec.overlap_score,
                "conflict": rec.conflict_score,
                "action": rec.action,
                "priority": rec.priority,
            })
        if other.id in initial.collision_candidates:
            relations.append({
                "other": other.id,
                "expected_relation": "depends_on",
                "overlap": rec.overlap_score,
                "conflict": rec.conflict_score,
            })

    initial = audit.append_audit(
        initial,
        feature_log=(
            f"S3 collision pass over {len(existing_nodes_raw)} nodes; "
            f"top relation overlap = "
            f"{max([r['overlap'] for r in relations], default=0.0):.2f}"
        ),
        weight=0.8,
        decision=(
            f"S3_collided n_collisions={len(collisions)} "
            f"n_explicit_relations={len(relations)}"
        ),
    )

    # ── S4. optimize() — signal_weight + (optional deep content) ───────
    before_signal = initial.signal_weight
    optimized = orch.optimize(initial, deep=False)
    after_signal = optimized.signal_weight
    optimized = audit.append_audit(
        optimized,
        feature_log=f"S4 boost_factor={initial.boost_factor:.3f}",
        weight=after_signal,
        decision=(
            f"S4_optimized signal_weight {before_signal:.3f} "
            f"→ {after_signal:.3f}"
        ),
    )

    # ── S5. DEAN expiry check + final audit ─────────────────────────────
    dean = DEANExpiry()
    should_expire = dean.should_expire(
        last_signal_reinforcement=optimized.last_signal_reinforcement,
        signal_weight=optimized.signal_weight,
    )
    optimized = audit.append_audit(
        optimized,
        feature_log=(
            f"S5 DEAN: signal={optimized.signal_weight:.3f} "
            f"last_reinforcement={optimized.last_signal_reinforcement}"
        ),
        weight=optimized.signal_weight,
        decision=(
            f"S5_dean_check expire={should_expire} "
            f"signal={optimized.signal_weight:.3f}"
        ),
    )

    elapsed_ms = (time.perf_counter() - started) * 1000.0

    return {
        "ok": True,
        "node": optimized,
        "S2_causality": causality_S2,
        "S3_collisions": collisions,
        "S3_explicit_relations": relations,
        "S4_optimized": {
            "signal_before": before_signal,
            "signal_after": after_signal,
        },
        "S5_dean_expire": should_expire,
        "elapsed_ms": round(elapsed_ms, 1),
    }


# ---------------------------------------------------------------------------
# 4. Persist + emit SKILL.md + implementation script
# ---------------------------------------------------------------------------

def persist_and_emit(result: dict) -> dict:
    """S6 — write SF3 audit report + insert node into existing graph;
    S7 — emit SKILL.md + scripts/batch_annotate.py to AI_study/skills/."""
    if not result["ok"]:
        return {"ok": False, "reason": result.get("reason")}

    node: SkillNode = result["node"]

    # ─── Update existing graph in place (insert / update by id) ─────────
    existing = json.loads(EXISTING_GRAPH.read_text(encoding="utf-8"))
    nodes = existing.get("nodes", [])
    node_dump = json.loads(node.model_dump_json())
    nodes = [n for n in nodes if n.get("id") != node.id]
    nodes.append(node_dump)
    existing["nodes"] = nodes
    if "meta" in existing:
        existing["meta"]["nodes_total"] = len(nodes)
        existing["meta"]["last_skill_added"] = {
            "id": node.id,
            "validation_score": node.validation_score,
            "status": node.status,
            "added_at": _now().isoformat(),
        }
    EXISTING_GRAPH.write_text(
        json.dumps(existing, indent=2, ensure_ascii=False, default=str),
        encoding="utf-8",
    )

    # ─── SF3 lifecycle audit report ─────────────────────────────────────
    audit_path = OUT_DIR / "corn_batch_annotation_lifecycle_audit.md"
    lines = [
        "# corn-batch-annotation — SF3 Lifecycle Audit Report\n",
        f"Generated: {_now().isoformat()}\n",
        f"Elapsed: {result['elapsed_ms']} ms\n",
        "",
        "## Pipeline stages",
        "",
        "### S1 — Schema validation",
        f"- node id: `{node.id}`",
        f"- signal_weight init: {result['S4_optimized']['signal_before']:.3f}",
        "- audit evidence count: " + str(len(node.audit_evidence)),
        "",
        "### S2 — verify() / RVF causality",
        f"- validation_score: **{node.validation_score:.3f}**",
        f"- status: **{node.status}**",
        f"- conflict_free: {result['S2_causality']['conflict_free']}",
        f"- pre/post causality log entries: {len(result['S2_causality']['log'])}",
        "",
        "### S3 — SubgraphCollider over existing 57 nodes",
        f"- significant collisions (≥ 0.3 overlap OR conflict): "
        f"**{len(result['S3_collisions'])}**",
        f"- explicit dependency relations confirmed: "
        f"**{len(result['S3_explicit_relations'])}**",
        "",
        "Top 8 collisions:",
    ]
    for c in result["S3_collisions"][:8]:
        lines.append(
            f"- `{c['other']}` overlap={c['overlap']:.2f} "
            f"conflict={c['conflict']:.2f} → {c['action']} ({c['priority']})"
        )
    lines.append("")
    lines.append("Explicit relations (declared collision_candidates):")
    for r in result["S3_explicit_relations"]:
        lines.append(
            f"- `{r['other']}` overlap={r['overlap']:.2f} "
            f"conflict={r['conflict']:.2f}"
        )
    lines.append("")
    lines.append("### S4 — optimize() signal_weight bump")
    lines.append(
        f"- {result['S4_optimized']['signal_before']:.3f} → "
        f"{result['S4_optimized']['signal_after']:.3f}"
    )
    lines.append("")
    lines.append("### S5 — DEAN expiry decision")
    lines.append(f"- should_expire: {result['S5_dean_expire']}")
    lines.append("")
    lines.append("## Final audit_evidence trail")
    for i, ev in enumerate(node.audit_evidence, 1):
        lines.append(f"{i}. `{ev.timestamp}` — {ev.routing_decision}")
    lines.append("")
    lines.append("## Verdict")
    if node.status == "active":
        lines.append("✅ **Skill is ACTIVE** — ready for SKILL.md emission.")
    elif node.status == "draft":
        lines.append("⚠️ **Skill is DRAFT** — SKILL.md emitted but flagged.")
    else:
        lines.append("❌ **Skill is QUARANTINED** — SKILL.md NOT emitted.")
    audit_path.write_text("\n".join(lines), encoding="utf-8")

    # ─── Emit SKILL.md + scripts/batch_annotate.py if status allows ─────
    skill_emitted = False
    if node.status in ("active", "draft"):
        SKILL_DST.mkdir(parents=True, exist_ok=True)
        (SKILL_DST / "scripts").mkdir(parents=True, exist_ok=True)
        _emit_skill_md(node, result)
        _emit_batch_annotate_script()
        skill_emitted = True

    return {
        "ok": True,
        "graph_updated": str(EXISTING_GRAPH),
        "audit_report": str(audit_path),
        "skill_dir": str(SKILL_DST) if skill_emitted else None,
        "node_status": node.status,
        "validation_score": node.validation_score,
    }


def _emit_skill_md(node: SkillNode, result: dict) -> None:
    """Emit the user-facing SKILL.md grounded in the SF3 SkillNode."""
    pre = node.symbolic_logic.pre
    post = node.symbolic_logic.post
    relations = result["S3_explicit_relations"]

    md = f"""---
name: corn-batch-annotation
description: |
  对 ~/Desktop/Cylindrical_identification/pic/ 下的玉米原图批量标注, 输出到 picOUT/。
  复用当前部署的 Det v8j + Pose v5 双模型 (corn_type=auto), 不重新训练。
  每张图产出: <name>_annotated.jpg + <name>.json,
  总产: _summary.json + _audit.md.
trigger_keywords:
{chr(10).join(f"  - {kw}" for kw in node.trigger_keywords)}
domains: [cv-inference, corn-project, claude-code]
inputs: [src_dir, dst_dir, max_corns]
outputs: [annotated_image, structured_json, summary_json, audit_md]
version: 0.1.0
sf3_node_id: {node.id}
sf3_validation_score: {node.validation_score:.3f}
sf3_status: {node.status}
sf3_signal_weight: {node.signal_weight:.3f}
related_nodes:
{chr(10).join(f"  - {r['other']}" for r in relations)}
---

# corn-batch-annotation Skill

由 SF3 LifecycleOrchestrator 完整流水线生成: generate → verify → collide
→ optimize → DEAN expiry check.

## When to use

- 用户说 "对 pic/ 标注 / 批量标注 / annotate"
- 用户提供一个目录想拿到结构化检测结果 + 可视化
- 需要快速产生 review 数据 (但 **不入库** corn_dataset/)

## When NOT to use

- 训练 / 调参 → 用 corn-train-orchestrator
- 单张图实时检测 → 直接调 MCP `analyze_corn`
- 数据扩充入库 → 走 `tools/_crawl_and_train.py` 的 review pipeline (强制 C5 不变量)

## Pre-conditions (来自 SF3 SkillNode.symbolic_logic.pre)

| 项 | 要求 |
|---|---|
| src_dir | 至少 1 张 {", ".join(pre["image_extensions"])} 图 |
| dst_dir | 可写 (脚本自动 mkdir) |
| Det 模型 | `{pre["model_corn_det_best_pt"]}` (回退 yolov8n.pt) |
| Pose 模型 | `{pre["model_corn_pose_best_pt"]}` (可选) |
| 跳过模式 | 文件名含 {pre["skip_pattern"]} 不重复标注 |
| corn_type | `{pre["corn_type"]}` (Det+Pose 合并去重) |

## Post-conditions (来自 SF3 SkillNode.symbolic_logic.post)

每张图产出:
{chr(10).join(f"- `{x}`" for x in post["per_image_outputs"])}

汇总产出:
{chr(10).join(f"- `{x}`" for x in post["global_outputs"])}

JSON 字段: {", ".join(f"`{k}`" for k in post["json_schema_keys"])}

## How to run

```bash
cd ~/Desktop/Cylindrical_identification

# 默认 (pic/ → picOUT/)
python3 ~/Desktop/AI_study/skills/corn-batch-annotation/scripts/batch_annotate.py

# 自定义路径
python3 ~/Desktop/AI_study/skills/corn-batch-annotation/scripts/batch_annotate.py \\
    --src pic --dst picOUT --max-corns 10
```

## SF3 lineage

This skill is grounded in SF3 SkillGraph node `{node.id}`:

- 生成: SF3 LifecycleOrchestrator
- 因果链: validation_score = **{node.validation_score:.3f}** ({node.status})
- 与项目 57 节点的 collision: {len(result["S3_collisions"])} 处
- 显式依赖: {", ".join(r["other"] for r in relations)}

可重新加载图谱:
```bash
jq '.nodes[] | select(.id == "{node.id}")' \\
    ~/Desktop/skill_factory/skill_factory_v3/analysis_runs/corn_knowledge_graph/corn_knowledge_graph.json
```

## 重新生成 (重跑 SF3 流水线)

```bash
cd ~/Desktop/skill_factory/skill_factory_v3
.venv/bin/python analysis_runs/build_corn_batch_annotation_skill.py
```
"""
    (SKILL_DST / "SKILL.md").write_text(md, encoding="utf-8")


def _emit_batch_annotate_script() -> None:
    """Emit the implementation script that the SkillNode contracts."""
    code = '''#!/usr/bin/env python3
"""scripts/batch_annotate.py — corn-batch-annotation skill 的实现.

Generated by SF3 LifecycleOrchestrator. SkillNode id: SK-CAP-CORN-BATCH-ANNOTATION.

Reuses corn_identifier.detect_offline + draw_annotations from the project.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import traceback
from datetime import datetime
from pathlib import Path

PROJECT = Path("/Users/administruter/Desktop/Cylindrical_identification")
sys.path.insert(0, str(PROJECT))

IMG_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}
SKIP_PARTS = ("_grasp_plan", "_annotated", "_visualized")


def is_input_image(p: Path) -> bool:
    if p.suffix.lower() not in IMG_EXTS:
        return False
    return not any(part in p.stem for part in SKIP_PARTS)


def annotate_one(image_path: Path, out_dir: Path, max_corns: int) -> dict:
    import corn_identifier

    started = time.perf_counter()
    try:
        corns = corn_identifier.detect_offline(
            str(image_path), max_corns=max_corns,
            model_path=None, corn_type="auto",
        )
    except Exception as e:
        return {
            "image": image_path.name, "ok": False,
            "error": f"detect_offline failed: {e}",
            "traceback": traceback.format_exc()[-500:],
            "elapsed_ms": round((time.perf_counter() - started) * 1000, 1),
        }

    if not corns:
        return {
            "image": image_path.name, "ok": True, "n_corns": 0,
            "note": "no corns detected",
            "elapsed_ms": round((time.perf_counter() - started) * 1000, 1),
        }

    # Optional grasp scoring (non-fatal if module missing)
    try:
        from grasp_planner import score_graspability
        import cv2
        img_cv = cv2.imread(str(image_path))
        h, w = img_cv.shape[:2] if img_cv is not None else (640, 640)
        for c in corns:
            try:
                c["grasp_score"] = round(
                    float(score_graspability(c, corns, img_w=w, img_h=h)), 4,
                )
            except Exception:
                c["grasp_score"] = None
    except Exception:
        pass

    # Visualization
    vis_name = f"{image_path.stem}_annotated{image_path.suffix}"
    vis_path = out_dir / vis_name
    try:
        corn_identifier.draw_annotations(str(image_path), corns, str(vis_path))
    except Exception as e:
        return {
            "image": image_path.name, "ok": False,
            "error": f"draw_annotations failed: {e}",
            "n_corns": len(corns),
        }

    # Structured JSON (matches SkillNode.symbolic_logic.post.json_schema_keys)
    json_path = out_dir / f"{image_path.stem}.json"
    json_path.write_text(
        json.dumps({
            "image": image_path.name, "n_corns": len(corns),
            "corns": [{
                "id": c.get("id"),
                "bbox": c.get("bbox"),
                "front": c.get("front"),
                "back": c.get("back"),
                "center_cut": c.get("center_cut"),
                "conf": c.get("conf"),
                "direction_confidence": c.get("direction_confidence"),
                "grasp_score": c.get("grasp_score"),
                "angle": c.get("angle"),
                "corn_length": c.get("corn_length"),
                "corn_width": c.get("corn_width"),
            } for c in corns],
        }, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    return {
        "image": image_path.name, "ok": True, "n_corns": len(corns),
        "vis_path": str(vis_path.relative_to(out_dir.parent)),
        "json_path": str(json_path.relative_to(out_dir.parent)),
        "elapsed_ms": round((time.perf_counter() - started) * 1000, 1),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--src", default=str(PROJECT / "pic"))
    parser.add_argument("--dst", default=str(PROJECT / "picOUT"))
    parser.add_argument("--max-corns", type=int, default=10)
    args = parser.parse_args()

    src = Path(args.src).expanduser().resolve()
    dst = Path(args.dst).expanduser().resolve()
    if not src.is_dir():
        print(f"[!] src not a directory: {src}", file=sys.stderr)
        return 2
    dst.mkdir(parents=True, exist_ok=True)

    images = sorted(p for p in src.iterdir() if p.is_file() and is_input_image(p))
    print(f"[*] src: {src}")
    print(f"[*] dst: {dst}")
    print(f"[*] {len(images)} input images (skipping derived/non-image files)")

    started = time.perf_counter()
    results = []
    for i, p in enumerate(images, 1):
        print(f"\\n[{i}/{len(images)}] {p.name}")
        r = annotate_one(p, dst, args.max_corns)
        results.append(r)
        status = "✅" if r.get("ok") else "❌"
        n = r.get("n_corns", "?")
        ms = r.get("elapsed_ms", "?")
        print(f"  {status} corns={n} elapsed={ms}ms")
        if not r.get("ok"):
            print(f"  error: {r.get('error', '')}")

    total_corns = sum(r.get("n_corns", 0) for r in results if r.get("ok"))
    n_ok = sum(1 for r in results if r.get("ok"))
    n_fail = len(results) - n_ok
    elapsed_total = round((time.perf_counter() - started) * 1000, 1)

    summary = {
        "src": str(src), "dst": str(dst),
        "n_images": len(images), "n_ok": n_ok, "n_fail": n_fail,
        "n_corns_total": total_corns,
        "elapsed_total_ms": elapsed_total,
        "generated_at": datetime.utcnow().isoformat(),
        "skill_node_id": "SK-CAP-CORN-BATCH-ANNOTATION",
        "per_image": results,
    }
    (dst / "_summary.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    audit_lines = [
        "# corn-batch-annotation — Run audit",
        f"\\nGenerated: {summary['generated_at']}",
        f"Elapsed: {elapsed_total} ms",
        f"\\n- src: `{src}`",
        f"- dst: `{dst}`",
        f"- images: {len(images)}",
        f"- ok: {n_ok}",
        f"- fail: {n_fail}",
        f"- corns_total: {total_corns}",
        "\\n## Per-image",
    ]
    for r in results:
        sym = "✅" if r.get("ok") else "❌"
        audit_lines.append(
            f"- {sym} `{r.get('image')}` corns={r.get('n_corns', '?')} "
            f"{r.get('elapsed_ms', '?')}ms"
        )
    (dst / "_audit.md").write_text("\\n".join(audit_lines), encoding="utf-8")

    print(f"\\n=== Summary ===")
    print(f"  ok      : {n_ok}/{len(images)}")
    print(f"  corns   : {total_corns}")
    print(f"  elapsed : {elapsed_total} ms")
    print(f"  summary : {dst / '_summary.json'}")
    print(f"  audit   : {dst / '_audit.md'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
'''
    (SKILL_DST / "scripts" / "batch_annotate.py").write_text(code, encoding="utf-8")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> int:
    print("[*] Building corn-batch-annotation skill via SF3 lifecycle...")
    result = run_pipeline()
    if not result["ok"]:
        print(f"[!] pipeline failed: {result.get('reason')}", file=sys.stderr)
        return 2

    node: SkillNode = result["node"]
    print(f"[+] S2 verify   : score={node.validation_score:.3f} status={node.status}")
    print(f"[+] S3 collide  : {len(result['S3_collisions'])} collisions, "
          f"{len(result['S3_explicit_relations'])} relations")
    print(f"[+] S4 optimize : signal {result['S4_optimized']['signal_before']:.3f} "
          f"→ {result['S4_optimized']['signal_after']:.3f}")
    print(f"[+] S5 dean     : expire={result['S5_dean_expire']}")
    print(f"[+] elapsed     : {result['elapsed_ms']} ms")

    out = persist_and_emit(result)
    if not out["ok"]:
        print(f"[!] persist failed: {out.get('reason')}", file=sys.stderr)
        return 3

    print(f"\n[+] graph updated     : {out['graph_updated']}")
    print(f"[+] audit report      : {out['audit_report']}")
    print(f"[+] skill emitted to  : {out['skill_dir']}")
    print(f"[+] node_status       : {out['node_status']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
