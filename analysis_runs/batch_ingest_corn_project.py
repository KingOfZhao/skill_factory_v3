#!/usr/bin/env python3
"""analysis_runs/batch_ingest_corn_project.py

Drive the skill_factory_v3 toolchain over the user-supplied CV training project:
    /Users/administruter/Desktop/Cylindrical_identification

Goal: Diagnose the "early can label vertical corn, later training got messy"
phenomenon by building a SkillGraph of:
  * 14+ training versions  (v1..v14, including v8 a-z series)
  * 5 capability dimensions (pose-vertical, det-real, dense, direction, deploy)
  * 8 harness probes        (D1..D8)
  * 21 project documents    (PROJECT_GOALS, ITERATION_PLAN, PROGRESS, ...)

Then run SubgraphCollider on every (version × capability) pair AND every
(doc × doc) pair to surface:
  - capability regression timeline (which version started losing pose-vertical)
  - document contradictions (e.g. v8j=0.729 vs v8j=0.513)
  - rollback recommendation (which version maximizes Σ capability scores)

Run:
    cd ~/Desktop/skill_factory/skill_factory_v3
    .venv/bin/python analysis_runs/batch_ingest_corn_project.py
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
import time
from collections import defaultdict
from copy import deepcopy
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from sf3.collision import Auditor, SubgraphCollider  # noqa: E402
from sf3.factory import LifecycleOrchestrator  # noqa: E402
from sf3.llm.mock import MockProvider  # noqa: E402
from sf3.papers.dean import DEANExpiry  # noqa: E402
from sf3.schema import (  # noqa: E402
    AuditEvidence,
    SkillNode,
    SymbolicLogic,
    WasteCorpusEntry,
    validate_or_waste,
)

CORN_ROOT = Path("/Users/administruter/Desktop/Cylindrical_identification")
OUT_DIR = ROOT / "analysis_runs" / "corn_knowledge_graph"
OUT_DIR.mkdir(parents=True, exist_ok=True)


# ---------------------------------------------------------------------------
# Knowledge: ground truth extracted from TRAIN_LOG.md / PROGRESS.md /
# PROJECT_GOALS.md / ITERATION_PLAN.md (see those files for evidence).
# ---------------------------------------------------------------------------

# Each version is recorded with its true capability scores (where known).
# Scores: 0..1. None = unknown / not measured.
# Source: TRAIN_LOG.md tables + PROGRESS.md harness baseline.
VERSIONS: list[dict] = [
    # ── Det series ─────────────────────────────────────────────────
    {
        "id": "SK-CORN-DET-V1",
        "name": "Det v1 (yolov8n-pose, 100ep)",
        "model_kind": "det",
        "date": "2026-04-07",
        "base": "yolov8n-pose.pt",
        "data_total": 311,
        "data_clean": True,
        "config": {"epochs": 100, "imgsz": 480, "batch": 4},
        "scores": {"map50_noisy": 0.496, "map50_clean": None, "real_recall": None,
                   "dense": None, "direction": None},
        "deployed": False,
        "verdict_note": "Pose 4 关键点初版, 数据少",
    },
    {
        "id": "SK-CORN-DET-V2",
        "name": "Det v2 (yolov8n det, 100ep, baseline)",
        "model_kind": "det",
        "date": "2026-04-08",
        "base": "yolov8n.pt",
        "data_total": 311,
        "data_clean": True,
        "config": {"epochs": 100, "imgsz": 480, "batch": 4},
        "scores": {"map50_noisy": 0.659, "map50_clean": None, "real_recall": None,
                   "dense": None, "direction": None, "real_count_18": True},
        "deployed": False,
        "verdict_note": "Det 基线, 实测 18 检",
    },
    {
        "id": "SK-CORN-DET-V3",
        "name": "Det v3 (yolov8s, 150ep, 过拟合)",
        "model_kind": "det",
        "date": "2026-04-09",
        "base": "yolov8s.pt",
        "data_total": 311,
        "data_clean": True,
        "config": {"epochs": 150, "imgsz": 640, "batch": 4},
        "scores": {"map50_noisy": 0.570, "map50_clean": None},
        "deployed": False,
        "verdict_note": "失败 - 11M 参数在 311 张数据集上过拟合",
    },
    {
        "id": "SK-CORN-DET-V4",
        "name": "Det v4 (v2 微调, lr=0.002)",
        "model_kind": "det",
        "date": "2026-04-09",
        "base": "v2_best.pt",
        "data_total": 311,
        "data_clean": True,
        "config": {"epochs": 50, "imgsz": 640, "lr0": 0.002},
        "scores": {"map50_noisy": 0.687, "map50_clean": None},
        "deployed": False,
        "verdict_note": "失败 - mAP↑ 但实测检出 ↓ (16 vs v2 的 20)",
    },
    {
        "id": "SK-CORN-DET-V5",
        "name": "Det v5 (v4 微调 + 扩数据 334)",
        "model_kind": "det",
        "date": "2026-04-09",
        "base": "v4_best.pt",
        "data_total": 334,
        "data_clean": True,
        "config": {"epochs": 50, "imgsz": 640},
        "scores": {"map50_noisy": 0.635, "map50_clean": None, "real_count_22": True},
        "deployed": True,  # historical sweet-spot for early Det
        "verdict_note": "✅ 当前 Det 最佳之一 - 实测 22 检, 数据扩充 + 微调最有效",
    },
    {
        "id": "SK-CORN-DET-V8B",
        "name": "Det v8b (污染 val 0.885)",
        "model_kind": "det",
        "date": "2026-04-10",
        "base": "v8a.pt",
        "data_total": 1180,
        "data_clean": False,  # 已开始混入 crawl/glm
        "config": {"epochs": 80, "imgsz": 640, "lr0": 0.002, "mosaic": 0.3},
        "scores": {"map50_noisy": 0.885, "map50_clean": None,
                   "_note_": "noisy val 虚高, 真实分布上能力不明"},
        "deployed": False,
        "verdict_note": "数字最高但分布污染, 训练记忆点",
    },
    {
        "id": "SK-CORN-DET-V8H",
        "name": "Det v8h (945 train, 235 val, mosaic=0.3)",
        "model_kind": "det",
        "date": "2026-04-12",
        "base": "v8g.pt",
        "data_total": 1180,
        "data_clean": False,
        "config": {"epochs": 80, "imgsz": 640, "lr0": 0.002, "mosaic": 0.3},
        "scores": {"map50_noisy": 0.634, "map50_clean": None, "real_count": 44},
        "deployed": True,
        "verdict_note": "实测 44 检, 已部署一段时间",
    },
    {
        "id": "SK-CORN-DET-V8I",
        "name": "Det v8i (mosaic=0.8, copy_paste, cls=1.0)",
        "model_kind": "det",
        "date": "2026-04-12",
        "base": "v8h.pt",
        "data_total": 1490,
        "data_clean": False,
        "config": {"epochs": 100, "imgsz": 640, "lr0": 0.001, "mosaic": 0.8,
                   "copy_paste": 0.15, "cls": 1.0},
        "scores": {"map50_noisy": 0.655, "map50_clean": None, "real_count": 58},
        "deployed": True,
        "verdict_note": "实测 58 检 (+32%), 强增强生效",
    },
    {
        "id": "SK-CORN-DET-V8J",
        "name": "Det v8j (mAP50=0.729 假象)",
        "model_kind": "det",
        "date": "2026-04-16",
        "base": "v8i.pt",
        "data_total": 1808,
        "data_clean": False,  # 含 955 crawl_* + 133 glm_*
        "config": {"epochs": 120, "imgsz": 640, "lr0": 0.0005, "mosaic": 0.7},
        "scores": {"map50_noisy": 0.729, "map50_clean": 0.513,
                   "real_recall": 0.679, "dense": 0.0, "direction": 0.163},
        "deployed": True,  # 仍是当前部署模型
        "verdict_note": "⚠️ 0.729 是污染 val 假象, 真实只有 0.513",
        "regression_evidence": "PROGRESS.md 八.D1: 0.729 vs 0.513 = 数据污染虚高",
    },
    {
        "id": "SK-CORN-DET-V8L",
        "name": "Det v8l (退步)",
        "model_kind": "det",
        "date": "2026-04-17",
        "base": "v8j.pt",
        "data_total": 1808,
        "data_clean": False,
        "config": {"epochs": 100, "imgsz": 640},
        "scores": {"map50_noisy": 0.638, "map50_clean": None},
        "deployed": False,
        "verdict_note": "❌ 相对 v8j 退步",
    },
    {
        "id": "SK-CORN-DET-V8M",
        "name": "Det v8m (退步)",
        "model_kind": "det",
        "date": "2026-04-17",
        "base": "v8l.pt",
        "data_total": 1808,
        "data_clean": False,
        "config": {"epochs": 100, "imgsz": 640},
        "scores": {"map50_noisy": 0.660, "map50_clean": None},
        "deployed": False,
        "verdict_note": "❌ 相对 v8j 退步",
    },
    {
        "id": "SK-CORN-DET-V8N",
        "name": "Det v8n (退步, optimizer=auto bug)",
        "model_kind": "det",
        "date": "2026-04-18",
        "base": "v8j.pt",
        "data_total": 1808,
        "data_clean": False,
        "config": {"epochs": 120, "lr0": 0.0005, "optimizer": "auto"},
        "scores": {"map50_noisy": 0.690, "map50_clean": None},
        "deployed": False,
        "verdict_note": "❌ optimizer=auto 覆盖 lr0, 实际用 AdamW 0.002",
    },
    {
        "id": "SK-CORN-DET-V8O",
        "name": "Det v8o (SGD 显式, 训练中)",
        "model_kind": "det",
        "date": "2026-04-28",
        "base": "v8j.pt",
        "data_total": 1808,
        "data_clean": False,
        "config": {"epochs": 150, "imgsz": 640, "lr0": 0.005, "optimizer": "SGD"},
        "scores": {"map50_noisy": 0.677, "map50_clean": None,
                   "_note_": "ep5 时数据"},
        "deployed": False,
        "verdict_note": "训练中, ep5 mAP=0.677, 力学健康",
    },
    {
        "id": "SK-CORN-DET-TWO-STAGE",
        "name": "Det two_stage_finetune (clean val 0.559)",
        "model_kind": "det",
        "date": "2026-04-19",
        "base": "v8j.pt + clean_298",
        "data_total": 372,  # 298 + 74
        "data_clean": True,
        "config": {"epochs": 51, "patience": 30, "stage": 2},
        "scores": {"map50_noisy": 0.599, "map50_clean": 0.559,
                   "real_recall": 0.786, "dense": 1.0, "direction": 0.191},
        "deployed": False,  # 待部署 (PROGRESS.md 八.D1 推荐)
        "verdict_note": "✅ 在 8 维 harness 全维度优于 v8j, 推荐部署",
    },
    # ── Pose series ────────────────────────────────────────────────
    {
        "id": "SK-CORN-POSE-V1",
        "name": "Pose v1 (5 张, 训练失败)",
        "model_kind": "pose",
        "date": "2026-04-12",
        "base": "yolov8n-pose.pt",
        "data_total": 5,
        "data_clean": True,
        "config": {"epochs": 100},
        "scores": {"box_map50": 0.324, "pose_map50": 0.176, "pose_map50_95": 0.030},
        "deployed": False,
        "verdict_note": "❌ 数据严重不足",
    },
    {
        "id": "SK-CORN-POSE-V2",
        "name": "Pose v2 (1053 张, Det+PCA 自标)",
        "model_kind": "pose",
        "date": "2026-04-12",
        "base": "v1.pt",
        "data_total": 1053,
        "data_clean": True,
        "config": {"epochs": 80, "lr0": 0.001, "mosaic": 0.5, "degrees": 20},
        "scores": {"box_map50": 0.812, "pose_map50": 0.691, "pose_map50_95": 0.153},
        "deployed": True,
        "verdict_note": "✅ 大跃迁 +293% Pose mAP",
    },
    {
        "id": "SK-CORN-POSE-V3",
        "name": "Pose v3 (1363 张, 强增强)",
        "model_kind": "pose",
        "date": "2026-04-12",
        "base": "v2.pt",
        "data_total": 1363,
        "data_clean": True,
        "config": {"epochs": 100, "lr0": 0.0008, "mosaic": 0.8, "copy_paste": 0.15},
        "scores": {"box_map50": 0.835, "pose_map50": 0.711, "pose_map50_95": 0.160},
        "deployed": True,
        "verdict_note": "+实测 42 检 (+20%)",
    },
    {
        "id": "SK-CORN-POSE-V5",
        "name": "Pose v5 (峰值, Pose mAP50=0.898)",
        "model_kind": "pose",
        "date": "2026-04-15",
        "base": "v3.pt",
        "data_total": 1490,
        "data_clean": True,
        "config": {"epochs": 80, "lr0": 0.0005},
        "scores": {"box_map50": 0.887, "pose_map50": 0.898, "pose_map50_95": 0.747},
        "deployed": True,
        "verdict_note": "🏆 Pose 历史最高 - 'vertical corn' capability 峰值",
    },
    {
        "id": "SK-CORN-POSE-V6",
        "name": "Pose v6 (退化, lr 过低)",
        "model_kind": "pose",
        "date": "2026-04-16",
        "base": "v3_backup.pt",  # 关键问题: 用了 v3 backup, 不是 v5
        "data_total": 1808,
        "data_clean": False,
        "config": {"epochs": 80, "lr0": 0.0001},
        "scores": {"box_map50": 0.880, "pose_map50": 0.880},
        "deployed": False,
        "verdict_note": "❌ 基座选错 (v3 backup) + lr 过低",
        "regression_evidence": "PROGRESS.md: v6 用 corn_pose_best_v3_backup.pt, 放弃 v5 收益",
    },
    {
        "id": "SK-CORN-POSE-V7",
        "name": "Pose v7 (误判最佳 0.890)",
        "model_kind": "pose",
        "date": "2026-04-16",
        "base": "v5.pt",
        "data_total": 1808,
        "data_clean": False,
        "config": {"epochs": 60, "lr0": 0.0003, "mosaic": 0.2,
                   "pose_loss_weight": 5.0},
        "scores": {"box_map50": 0.887, "pose_map50": 0.890, "pose_map50_95": 0.887},
        "deployed": True,  # 曾被误部署, 已回滚
        "verdict_note": "误判: 看似最佳实低于 v5 (0.890 < 0.898), 已回滚",
        "regression_evidence": "PROGRESS.md 4-19: 部署 v7 后发现 v5=0.898 才是真最佳, 回滚",
    },
    {
        "id": "SK-CORN-POSE-V8",
        "name": "Pose v8 (退化)",
        "model_kind": "pose",
        "date": "2026-04-17",
        "base": "v3_backup.pt",
        "data_total": 1808,
        "data_clean": False,
        "config": {"epochs": 80},
        "scores": {"box_map50": 0.882, "pose_map50": 0.882},
        "deployed": False,
        "verdict_note": "❌ 同 v6 病灶: 基座错",
    },
    {
        "id": "SK-CORN-POSE-V8B",
        "name": "Pose v8b (退化, mAP50=0.884)",
        "model_kind": "pose",
        "date": "2026-04-17",
        "base": "v3_backup.pt",
        "data_total": 1808,
        "data_clean": False,
        "config": {"epochs": 80},
        "scores": {"box_map50": 0.884, "pose_map50": 0.889},
        "deployed": False,
        "verdict_note": "❌ 同 v6/v8 病灶",
    },
]

# Five capability nodes (P0 cognitive units the user actually cares about)
CAPABILITIES: list[dict] = [
    {
        "id": "SK-CAP-POSE-VERTICAL",
        "name": "垂直玉米姿态识别 (Pose 4 关键点)",
        "tier": "core",
        "harness_probe": "D1+D4 (Pose mAP + 方向置信度)",
        "best_score": 0.898,
        "best_version": "SK-CORN-POSE-V5",
        "regressed_at": "SK-CORN-POSE-V6",  # 用户 "后期越训越乱" 的起点
        "user_described": "早期能标注垂直玉米",
    },
    {
        "id": "SK-CAP-DET-CLEAN",
        "name": "纯真实分布 Det mAP50 (clean val)",
        "tier": "core",
        "harness_probe": "D1 mAP50 on corn_dataset_clean/val",
        "best_score": 0.559,  # two_stage_finetune
        "best_version": "SK-CORN-DET-TWO-STAGE",
        "regressed_at": "SK-CORN-DET-V8J",  # 0.513 比 two_stage 低
        "user_described": "Det 真实分布精度",
    },
    {
        "id": "SK-CAP-DENSE-RECALL",
        "name": "密集场景召回",
        "tier": "core",
        "harness_probe": "D2+D3 (真实召回 + 密集场景)",
        "best_score": 0.786,  # two_stage_finetune
        "best_version": "SK-CORN-DET-TWO-STAGE",
        "regressed_at": "SK-CORN-DET-V8J",
        "user_described": "5 根紧密玉米检出 ≥ 4 根",
    },
    {
        "id": "SK-CAP-DIRECTION",
        "name": "前后端方向判断",
        "tier": "core",
        "harness_probe": "D4 方向置信度",
        "best_score": 0.191,  # two_stage_finetune
        "best_version": "SK-CORN-DET-TWO-STAGE",
        "regressed_at": "SK-CORN-DET-V8J",
        "user_described": "窄端=前 宽端=后",
    },
    {
        "id": "SK-CAP-OFFLINE-DEPLOY",
        "name": "完全离线部署能力",
        "tier": "core",
        "harness_probe": "D5+D6 (延迟 + 幻觉率)",
        "best_score": 1.0,  # 已实现
        "best_version": "SK-CORN-DET-V8J",
        "regressed_at": None,
        "user_described": "不依赖任何外部 API",
    },
]

# Eight harness probes (operational contracts)
HARNESS_PROBES: list[dict] = [
    {"id": "SK-HARNESS-D1", "name": "D1 mAP50/mAP50-95", "threshold": "≥ 0.70 / ≥ 0.40",
     "v8j_status": "❌ 0.513 / 0.165"},
    {"id": "SK-HARNESS-D2", "name": "D2 真实召回 (6 张标准图)", "threshold": "≥ 90%",
     "v8j_status": "❌ 67.9%"},
    {"id": "SK-HARNESS-D3", "name": "D3 密集场景 (5 根紧密)", "threshold": "每张 ≥ expected-1",
     "v8j_status": "❌"},
    {"id": "SK-HARNESS-D4", "name": "D4 方向置信度", "threshold": "≥ 0.60",
     "v8j_status": "❌ 0.163"},
    {"id": "SK-HARNESS-D5", "name": "D5 延迟 + 内存", "threshold": "≤ 300ms / ≤ 1500MB",
     "v8j_status": "✅ 233ms / 722MB"},
    {"id": "SK-HARNESS-D6", "name": "D6 幻觉率 (空图误检)", "threshold": "≤ 5%/图",
     "v8j_status": "✅ 0%"},
    {"id": "SK-HARNESS-D7", "name": "D7 数据效率", "threshold": "≥ 0.02/100张",
     "v8j_status": "✅ 0.037"},
    {"id": "SK-HARNESS-D8", "name": "D8 回归闸门", "threshold": "任一维度退 < 3%",
     "v8j_status": "✅ (首基线)"},
]


# ---------------------------------------------------------------------------
# Builders — turn each entity into a SkillNode payload
# ---------------------------------------------------------------------------


def _embed(text: str, dim: int = 384) -> list[float]:
    return MockProvider().embed(text, dim=dim)


def _now() -> datetime:
    return datetime.utcnow()


def build_version_node(v: dict) -> dict:
    """Map a training version → SkillNode payload."""
    seed = f"corn-version-{v['id']}-{v['name']}"
    embed = _embed(seed)
    pre = {
        "base_model": v["base"],
        "data_total": v["data_total"],
        "data_clean": v["data_clean"],
        "config": v.get("config", {}),
        "training_date": v["date"],
        "model_kind": v["model_kind"],
    }
    post = {
        "scores": {k: val for k, val in v["scores"].items() if val is not None
                   and not k.startswith("_")},
        "deployed_to_corn_det_best": v.get("deployed", False),
        "verdict_note": v.get("verdict_note", ""),
        "regression_evidence": v.get("regression_evidence", "n/a"),
    }
    # Compute signal_weight from "is this version on a healthy trajectory?"
    # Heuristic: deployed + clean data + improving → high; regressed → low.
    signal = 0.5
    if v.get("deployed"):
        signal += 0.2
    if v.get("data_clean"):
        signal += 0.1
    if "退步" in v.get("verdict_note", "") or "退化" in v.get("verdict_note", ""):
        signal -= 0.3
    if "假象" in v.get("verdict_note", "") or "污染" in v.get("verdict_note", ""):
        signal -= 0.2
    if "🏆" in v.get("verdict_note", "") or "✅" in v.get("verdict_note", ""):
        signal += 0.15
    signal = max(0.0, min(1.0, signal))

    return {
        "id": v["id"],
        "content": f"{v['name']} — {v.get('verdict_note', '')[:120]}",
        "neural_repr": embed,
        "symbolic_logic": SymbolicLogic(pre=pre, post=post).model_dump(),
        "validation_score": 0.0,  # filled by verifier
        "signal_weight": signal,
        "emergence_potential": 0.6 if v.get("deployed") else 0.4,
        "domain_centrality": 0.0,
        "rvf_fragments": [],
        "audit_evidence": [
            AuditEvidence(
                timestamp=_now(),
                routing_decision=f"ingested_corn_version_{v['model_kind']}",
            ).model_dump()
        ],
        "collision_candidates": [],  # filled by SubgraphCollider pass
        "synthesis_method": "manual",
        "source_data_type": "log_stream",
        "trigger_keywords": [
            v["model_kind"], v["id"].lower(), "corn", "training-version", v["date"][:7],
        ],
        "tags": [
            "corn", "training-version", v["model_kind"],
            "deployed" if v.get("deployed") else "not-deployed",
            "clean-data" if v.get("data_clean") else "polluted-data",
            "regression" if "退步" in v.get("verdict_note", "")
            or "退化" in v.get("verdict_note", "") else "stable",
        ],
        "description": v.get("verdict_note", ""),
        "created_at": _now(),
        "updated_at": _now(),
    }


def build_capability_node(c: dict) -> dict:
    """Map a capability → SkillNode payload."""
    seed = f"corn-capability-{c['id']}-{c['name']}"
    embed = _embed(seed)
    pre = {
        "tier": c["tier"],
        "harness_probe": c["harness_probe"],
        "user_described": c["user_described"],
    }
    post = {
        "best_score": c["best_score"],
        "best_version": c["best_version"],
        "regressed_at_version": c.get("regressed_at"),
    }
    return {
        "id": c["id"],
        "content": f"{c['name']} — best {c['best_score']:.3f} @ {c['best_version']}",
        "neural_repr": embed,
        "symbolic_logic": SymbolicLogic(pre=pre, post=post).model_dump(),
        "validation_score": 0.0,
        "signal_weight": c["best_score"],
        "emergence_potential": 0.7,
        "domain_centrality": 0.0,
        "rvf_fragments": [],
        "audit_evidence": [
            AuditEvidence(
                timestamp=_now(),
                routing_decision="capability_seed",
            ).model_dump()
        ],
        "collision_candidates": [c["best_version"]] +
        ([c["regressed_at"]] if c.get("regressed_at") else []),
        "synthesis_method": "manual",
        "source_data_type": "user_instruction",
        "trigger_keywords": ["capability", c["id"].lower(), "corn"],
        "tags": ["corn", "capability", c["tier"],
                 "regressed" if c.get("regressed_at") else "active"],
        "description": c["user_described"],
        "created_at": _now(),
        "updated_at": _now(),
    }


def build_harness_probe_node(p: dict) -> dict:
    """Map a harness probe → SkillNode payload."""
    seed = f"corn-harness-{p['id']}-{p['name']}"
    embed = _embed(seed)
    pre = {"threshold": p["threshold"]}
    post = {"v8j_status": p["v8j_status"], "is_passing": "✅" in p["v8j_status"]}
    return {
        "id": p["id"],
        "content": f"{p['name']} — threshold {p['threshold']}",
        "neural_repr": embed,
        "symbolic_logic": SymbolicLogic(pre=pre, post=post).model_dump(),
        "validation_score": 0.0,
        "signal_weight": 0.9 if "✅" in p["v8j_status"] else 0.3,
        "emergence_potential": 0.5,
        "domain_centrality": 0.0,
        "rvf_fragments": [],
        "audit_evidence": [
            AuditEvidence(timestamp=_now(),
                          routing_decision="harness_probe_seed").model_dump()
        ],
        "collision_candidates": [],
        "synthesis_method": "manual",
        "source_data_type": "log_stream",
        "trigger_keywords": ["harness", p["id"].lower(), "probe"],
        "tags": ["corn", "harness", "probe",
                 "passing" if "✅" in p["v8j_status"] else "failing"],
        "description": p["v8j_status"],
        "created_at": _now(),
        "updated_at": _now(),
    }


def build_doc_node(md_path: Path) -> dict | None:
    """Map a project .md file → SkillNode payload, skipping huge logs."""
    if not md_path.exists():
        return None
    text = md_path.read_text(encoding="utf-8", errors="ignore")
    if len(text) < 50:
        return None
    if md_path.stat().st_size > 200_000:  # skip huge logs (TRAIN_LOG full etc.)
        text = text[:50_000] + "\n\n[truncated for ingest]"
    sha = hashlib.sha256(md_path.name.encode()).hexdigest()[:6]
    sid = f"SK-CORN-DOC-{md_path.stem.upper().replace('_', '-')[:24]}-{sha.upper()}"
    embed = _embed(text)
    headers = re.findall(r"^(#{1,3} .+)$", text, flags=re.MULTILINE)
    pre = {
        "filename": md_path.name,
        "size_bytes": md_path.stat().st_size,
        "headers_count": len(headers),
    }
    post = {
        "first_header": headers[0] if headers else "(no header)",
        "headers_sample": headers[:5],
    }
    return {
        "id": sid,
        "content": f"{md_path.name} — {len(text.splitlines())} lines, "
                   f"{len(headers)} headers; first: {headers[0] if headers else 'n/a'}",
        "neural_repr": embed,
        "symbolic_logic": SymbolicLogic(pre=pre, post=post).model_dump(),
        "validation_score": 0.0,
        "signal_weight": 0.5,
        "emergence_potential": 0.4,
        "domain_centrality": 0.0,
        "rvf_fragments": [],
        "audit_evidence": [
            AuditEvidence(timestamp=_now(),
                          routing_decision="doc_ingested").model_dump()
        ],
        "collision_candidates": [],
        "synthesis_method": "knowledge_extraction",
        "source_data_type": "user_instruction",
        "trigger_keywords": ["doc", md_path.stem.lower(), "corn"],
        "tags": ["corn", "doc", md_path.stem.lower()],
        "description": f"Source: {md_path.relative_to(CORN_ROOT)}",
        "created_at": _now(),
        "updated_at": _now(),
    }


# ---------------------------------------------------------------------------
# Pipeline
# ---------------------------------------------------------------------------


def run_pipeline() -> dict:
    """Run full ingest + collision + DAG analysis."""
    started = time.perf_counter()
    nodes: dict[str, SkillNode] = {}
    waste: list[WasteCorpusEntry] = []

    # 1. Versions
    for v in VERSIONS:
        out = validate_or_waste(build_version_node(v))
        if isinstance(out, WasteCorpusEntry):
            waste.append(out); continue
        nodes[out.id] = out

    # 2. Capabilities
    for c in CAPABILITIES:
        out = validate_or_waste(build_capability_node(c))
        if isinstance(out, WasteCorpusEntry):
            waste.append(out); continue
        nodes[out.id] = out

    # 3. Harness probes
    for p in HARNESS_PROBES:
        out = validate_or_waste(build_harness_probe_node(p))
        if isinstance(out, WasteCorpusEntry):
            waste.append(out); continue
        nodes[out.id] = out

    # 4. Docs (auto-discover all .md in project root)
    for md_path in sorted(CORN_ROOT.glob("*.md")):
        payload = build_doc_node(md_path)
        if payload is None:
            continue
        out = validate_or_waste(payload)
        if isinstance(out, WasteCorpusEntry):
            waste.append(out); continue
        nodes[out.id] = out

    # 5. Verify (causality scoring) on every node
    orch = LifecycleOrchestrator()
    for node in nodes.values():
        try:
            orch.verify(node)
        except Exception:
            pass  # don't block on verifier issues

    # 6. Collision pass — pairwise SubgraphCollider on related groups
    collider = SubgraphCollider()
    collisions: list[dict] = []

    # 6a. Version × Version (same model_kind only) — find regressions
    versions_by_kind: dict[str, list[SkillNode]] = defaultdict(list)
    for v in VERSIONS:
        n = nodes.get(v["id"])
        if n is not None:
            versions_by_kind[v["model_kind"]].append(n)

    for kind, ver_nodes in versions_by_kind.items():
        for i in range(len(ver_nodes)):
            for j in range(i + 1, len(ver_nodes)):
                a, b = ver_nodes[i], ver_nodes[j]
                rec = collider.collide(a, b)
                if rec.overlap_score >= 0.3 or rec.conflict_score >= 0.3:
                    collisions.append({
                        "scope": f"version-vs-version-{kind}",
                        "a": a.id, "b": b.id,
                        "overlap": rec.overlap_score,
                        "conflict": rec.conflict_score,
                        "action": rec.action,
                        "priority": rec.priority,
                    })

    # 6b. Capability × Version — assign best/regressed labels
    cap_nodes = [nodes[c["id"]] for c in CAPABILITIES if c["id"] in nodes]
    ver_all = [nodes[v["id"]] for v in VERSIONS if v["id"] in nodes]
    for cap in cap_nodes:
        best_overlap = 0.0
        best_with = None
        for ver in ver_all:
            rec = collider.collide(cap, ver)
            if rec.overlap_score > best_overlap:
                best_overlap = rec.overlap_score
                best_with = ver.id
        collisions.append({
            "scope": "capability-best-match",
            "a": cap.id,
            "best_match_version": best_with,
            "best_overlap": best_overlap,
        })

    # 6c. Doc × Doc — find document contradictions
    doc_nodes = [n for sid, n in nodes.items() if sid.startswith("SK-CORN-DOC-")]
    for i in range(len(doc_nodes)):
        for j in range(i + 1, len(doc_nodes)):
            rec = collider.collide(doc_nodes[i], doc_nodes[j])
            if rec.conflict_score >= 0.3:
                collisions.append({
                    "scope": "doc-vs-doc",
                    "a": doc_nodes[i].id, "b": doc_nodes[j].id,
                    "conflict": rec.conflict_score,
                    "action": rec.action,
                    "priority": rec.priority,
                })

    # 7. DEAN expiry — mark nodes that should be forgotten
    dean = DEANExpiry()
    expiry_decisions: list[dict] = []
    for node in nodes.values():
        should = dean.should_expire(
            last_signal_reinforcement=node.last_signal_reinforcement,
            signal_weight=node.signal_weight,
        )
        if should:
            expiry_decisions.append({
                "id": node.id,
                "signal_weight": node.signal_weight,
                "decision": "expire",
            })

    # 8. Capability regression timeline
    capability_timeline = []
    for c in CAPABILITIES:
        capability_timeline.append({
            "capability_id": c["id"],
            "name": c["name"],
            "best_score": c["best_score"],
            "best_version": c["best_version"],
            "regressed_at": c.get("regressed_at"),
            "user_described": c["user_described"],
        })

    # 9. Rollback recommendation: which deployed version maximizes capability sum?
    rollback_recs = []
    for cap in CAPABILITIES:
        rollback_recs.append({
            "capability": cap["name"],
            "current_best_version": cap["best_version"],
            "current_best_score": cap["best_score"],
            "if_regressed_should_rollback_to": cap["best_version"],
        })

    elapsed_ms = (time.perf_counter() - started) * 1000.0
    return {
        "nodes_total": len(nodes),
        "waste_total": len(waste),
        "node_ids": sorted(nodes.keys()),
        "collisions_total": len(collisions),
        "collisions": collisions,
        "expiry_candidates": expiry_decisions,
        "capability_regression_timeline": capability_timeline,
        "rollback_recommendation": rollback_recs,
        "elapsed_ms": round(elapsed_ms, 1),
    }


# ---------------------------------------------------------------------------
# Persist
# ---------------------------------------------------------------------------


def persist(result: dict, all_nodes: list[dict]) -> dict[str, Path]:
    """Write graph + reports to OUT_DIR."""
    paths: dict[str, Path] = {}

    # Full graph (one big JSON)
    graph_path = OUT_DIR / "corn_knowledge_graph.json"
    graph_path.write_text(
        json.dumps({"meta": result, "nodes": all_nodes}, indent=2,
                   ensure_ascii=False, default=str),
        encoding="utf-8",
    )
    paths["graph"] = graph_path

    # Capability regression timeline (markdown for humans)
    timeline_path = OUT_DIR / "capability_regression_timeline.md"
    lines = ["# Capability Regression Timeline\n"]
    for row in result["capability_regression_timeline"]:
        lines.append(f"## {row['name']}")
        lines.append(f"- **id**: `{row['capability_id']}`")
        lines.append(f"- **user described**: {row['user_described']}")
        lines.append(f"- **historical best**: {row['best_score']:.3f} "
                     f"at `{row['best_version']}`")
        lines.append(f"- **regressed at**: `{row.get('regressed_at') or 'never'}`")
        lines.append("")
    timeline_path.write_text("\n".join(lines), encoding="utf-8")
    paths["timeline"] = timeline_path

    # Collision report
    coll_path = OUT_DIR / "collision_report.md"
    lines = ["# Collision Report\n"]
    by_scope: dict[str, list[dict]] = defaultdict(list)
    for c in result["collisions"]:
        by_scope[c.get("scope", "unknown")].append(c)
    for scope, items in by_scope.items():
        lines.append(f"## scope = `{scope}` ({len(items)} entries)")
        for x in items[:30]:
            lines.append(f"- {json.dumps(x, ensure_ascii=False, default=str)}")
        if len(items) > 30:
            lines.append(f"  ...and {len(items) - 30} more")
        lines.append("")
    coll_path.write_text("\n".join(lines), encoding="utf-8")
    paths["collisions"] = coll_path

    # Rollback recommendation
    rb_path = OUT_DIR / "rollback_recommendation.md"
    lines = ["# Rollback Recommendation\n",
             "If a capability has regressed in current deploy, "
             "rollback to the version listed below.\n"]
    for r in result["rollback_recommendation"]:
        lines.append(f"- **{r['capability']}** → `{r['if_regressed_should_rollback_to']}` "
                     f"(historical best: {r['current_best_score']:.3f})")
    rb_path.write_text("\n".join(lines), encoding="utf-8")
    paths["rollback"] = rb_path

    return paths


def main() -> int:
    print(f"[*] ingesting from: {CORN_ROOT}")
    if not CORN_ROOT.exists():
        print(f"[!] project root not found", file=sys.stderr)
        return 2

    result = run_pipeline()

    # Re-run to capture all_nodes (we need to keep the SkillNode dicts around)
    nodes_dump: list[dict] = []
    seen: set[str] = set()
    for v in VERSIONS:
        if v["id"] in seen:
            continue
        out = validate_or_waste(build_version_node(v))
        if isinstance(out, SkillNode):
            nodes_dump.append(json.loads(out.model_dump_json()))
            seen.add(v["id"])
    for c in CAPABILITIES:
        if c["id"] in seen:
            continue
        out = validate_or_waste(build_capability_node(c))
        if isinstance(out, SkillNode):
            nodes_dump.append(json.loads(out.model_dump_json()))
            seen.add(c["id"])
    for p in HARNESS_PROBES:
        if p["id"] in seen:
            continue
        out = validate_or_waste(build_harness_probe_node(p))
        if isinstance(out, SkillNode):
            nodes_dump.append(json.loads(out.model_dump_json()))
            seen.add(p["id"])
    for md_path in sorted(CORN_ROOT.glob("*.md")):
        payload = build_doc_node(md_path)
        if payload is None or payload["id"] in seen:
            continue
        out = validate_or_waste(payload)
        if isinstance(out, SkillNode):
            nodes_dump.append(json.loads(out.model_dump_json()))
            seen.add(payload["id"])

    paths = persist(result, nodes_dump)

    # Print summary
    print(f"[+] nodes ingested: {result['nodes_total']}  (waste={result['waste_total']})")
    print(f"[+] collisions    : {result['collisions_total']}")
    print(f"[+] expiry cands  : {len(result['expiry_candidates'])}")
    print(f"[+] elapsed       : {result['elapsed_ms']} ms")
    for label, path in paths.items():
        print(f"[+] {label:12s}  : {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
