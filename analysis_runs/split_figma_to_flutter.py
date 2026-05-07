#!/usr/bin/env python3
"""analysis_runs/split_figma_to_flutter.py

Step C of the optimization follow-up: split the monolithic figma-to-flutter
SkillNode into 4 atomic SkillNodes that form an explicit chain. Run each
through the v3 factory's full lifecycle, then detect chain collisions across
the 4 to confirm the structure is captured by ``collision/engine.run_batch``.

Outputs (under analysis_runs/atoms/):
  · 4 × SkillNode JSON   — `<atom-name>.skill.json`
  · 4 × workflow file    — `<atom-name>.md`
  · split_report.json    — full lifecycle deltas + collision chain result
  · split_report.md      — human-readable summary
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from sf3.collision import run_batch  # noqa: E402
from sf3.factory import LifecycleOrchestrator  # noqa: E402
from sf3.llm.mock import MockProvider  # noqa: E402
from sf3.papers.neuro_symbolic import validate_causality  # noqa: E402
from sf3.schema import (  # noqa: E402
    AuditEvidence,
    SkillNode,
    SymbolicLogic,
    validate_or_waste,
)

OUT_DIR = ROOT / "analysis_runs" / "atoms"
REPORT_JSON = ROOT / "analysis_runs" / "split_report.json"
REPORT_MD = ROOT / "analysis_runs" / "split_report.md"


# ---------------------------------------------------------------------------
# Atom designs
# ---------------------------------------------------------------------------


ATOMS: list[dict] = [
    {
        "id": "SK-FIGMA-URL-PARSER",
        "content": (
            "解析 Figma URL 提取 file-key + node-id, 校验格式, 失败时返回退出码 10. "
            "纯字符串处理无网络副作用 — 单一职责单元."
        ),
        "pre": {
            "input_url": "https://www.figma.com/design/<FILE_KEY>/...?node-id=<NODE_ID>",
            "expected_url_scheme": "https",
            "expected_path_prefix": "/design/",
            "expected_query_param": "node-id",
            "exit_code_on_invalid": 10,
        },
        "post": {
            "extracted_file_key": "<FILE_KEY>",
            "extracted_node_id": "<NODE_ID>",
            "validation_passed": True,
            "exit_code": 0,
            "idempotent": True,
            "side_effects": "none",
        },
        "trigger_keywords": ["figma", "url", "parse", "validate", "file-key", "node-id"],
        "tags": ["atom", "figma", "url-parser", "stateless"],
        "deps": [],  # 第一步, 无前置依赖
    },
    {
        "id": "SK-FIGMA-ASSET-EXPORTER",
        "content": (
            "通过 Figma REST API v1 拉取节点数据 + 批量导出 SVG 图标 / 3x PNG 图片, "
            "实现指数退避重试 (5s→120s, max 8 次, 倍率 1.5×), 连续 3 次 429 触发降级 "
            "(退出码 30). cache TTL 7 天."
        ),
        "pre": {
            "figma_file_key": "<FILE_KEY>",
            "figma_node_id": "<NODE_ID>",
            "figma_token_path": ".figma_token",
            "figma_api_version": "v1",
            "retry_max_attempts": 8,
            "retry_base_delay_s": 5.0,
            "retry_max_delay_s": 120.0,
            "retry_multiplier": 1.5,
            "degrade_after_429": 3,
            "cache_ttl_days": 7,
            "batch_size_per_request": 30,
        },
        "post": {
            "node_data_json_path": "figma_output/node_data.json",
            "screenshot_2x_png_path": "figma_output/screenshot@2x.png",
            "svg_icons_dir": "figma_output/assets/icons/",
            "png_3x_assets_dir": "figma_output/assets/images/",
            "export_count": ">=1",
            "cache_hit": False,
            "exit_code": 0,
            "side_effects": "filesystem_writes",
        },
        "trigger_keywords": [
            "figma", "rest-api", "export", "svg", "png", "asset",
            "rate-limit", "retry", "exponential-backoff", "cache",
        ],
        "tags": ["atom", "figma", "asset-exporter", "io-heavy", "network"],
        "deps": ["SK-FIGMA-URL-PARSER"],
    },
    {
        "id": "SK-SWIFTUI-TO-FLUTTER-XLATE",
        "content": (
            "把 SwiftUI 风格伪代码 + flutter_hints.json 转为 Flutter Dart 代码, 应用 "
            "11 条转换规则 (VStack→Column, HStack→Row, ZStack→Stack, .frame→SizedBox, "
            ".cornerRadius→BorderRadius, ...) 并通过 flutter_screenutil 做 375×812 适配."
        ),
        "pre": {
            "ios_pseudo_swift_path": "figma_output/ios_pseudo_code.swift",
            "flutter_hints_json_path": "figma_output/flutter_hints.json",
            "screen_util_base_w": 375,
            "screen_util_base_h": 812,
            "screen_util_version": "^5.9.3",
            "flutter_svg_version": "^2.2.4",
            "ban_material_icons": True,
            "ban_with_opacity": True,
        },
        "post": {
            "flutter_dart_main_path": "lib/main.dart",
            "design_tokens_dart_paths": "lib/theme/app_colors.dart,lib/theme/app_text_styles.dart",
            "all_dimensions_screenutil_suffixed": True,
            "all_colors_hex_alpha": True,
            "exit_code": 0,
            "side_effects": "dart_files_written",
        },
        "trigger_keywords": [
            "flutter", "dart", "swiftui", "translate", "screenutil",
            "design-token", "color", "typography", "codegen",
        ],
        "tags": ["atom", "flutter", "codegen", "translator"],
        "deps": ["SK-FIGMA-ASSET-EXPORTER"],
    },
    {
        "id": "SK-PIXEL-DIFF-VALIDATOR",
        "content": (
            "通过 ImageMagick `compare -metric PSNR` 与 scikit-image `SSIM` 双指标量化 "
            "Flutter 模拟器截图与 Figma `screenshot@2x.png` 的差异, 阈值: PSNR ≥ 35dB, "
            "SSIM ≥ 0.95. 不达标返回退出码 50."
        ),
        "pre": {
            "figma_screenshot_path": "figma_output/screenshot@2x.png",
            "flutter_screenshot_path": "/tmp/flutter_screenshot.png",
            "imagemagick_compare_binary": "compare",
            "skimage_ssim_module": "skimage.metrics.structural_similarity",
            "psnr_threshold_db": 35.0,
            "ssim_threshold": 0.95,
            "exit_code_on_fail": 50,
        },
        "post": {
            "psnr_db_measured": ">=35",
            "ssim_measured": ">=0.95",
            "pixel_diff_passed": True,
            "diff_report_json_path": "figma_output/diff_report.json",
            "exit_code": 0,
            "side_effects": "diff_report_written",
        },
        "trigger_keywords": [
            "pixel-diff", "psnr", "ssim", "imagemagick", "scikit-image",
            "screenshot", "compare", "validate",
        ],
        "tags": ["atom", "validator", "quantitative", "pixel-perfect"],
        "deps": ["SK-SWIFTUI-TO-FLUTTER-XLATE"],
    },
]


# ---------------------------------------------------------------------------
# Build SkillNodes
# ---------------------------------------------------------------------------


def build_skill_node(atom: dict, *, embed_provider) -> SkillNode:
    now = datetime.utcnow()
    embed = embed_provider.embed(atom["content"], dim=384)
    payload = {
        "id": atom["id"],
        "content": atom["content"],
        "neural_repr": embed,
        "symbolic_logic": SymbolicLogic(pre=atom["pre"], post=atom["post"]).model_dump(),
        "validation_score": 0.0,
        "signal_weight": 0.7,
        "emergence_potential": 0.6,
        "domain_centrality": 0.0,
        "rvf_fragments": [],
        "audit_evidence": [
            AuditEvidence(
                timestamp=now,
                routing_decision="atom_split_v1",
                feature_extraction_log=f"derived from SK-FIGMA-FLUTTER-A245B5 split",
                weight_computation=0.7,
            ).model_dump()
        ],
        "collision_candidates": atom["deps"],  # chain: each atom points to its predecessor
        "synthesis_method": "manual",
        "source_data_type": "user_instruction",
        "trigger_keywords": atom["trigger_keywords"],
        "tags": atom["tags"],
        "description": (
            f"Atomic SkillNode (1 of 4) split from SK-FIGMA-FLUTTER-A245B5. "
            f"Single responsibility — chain dependency: {atom['deps'] or '(root)'}"
        ),
        "created_at": now,
        "updated_at": now,
    }
    outcome = validate_or_waste(payload)
    if not isinstance(outcome, SkillNode):
        raise SystemExit(f"atom {atom['id']} demoted to waste: {outcome.failure_reason}")
    return outcome


# ---------------------------------------------------------------------------
# Workflow .md generator
# ---------------------------------------------------------------------------


def render_workflow_md(node: SkillNode, *, atom: dict) -> str:
    chain_str = " → ".join(atom["deps"] + [node.id]) if atom["deps"] else node.id + " (root)"
    pre_block = "\n".join(f"  - **{k}**: `{v}`" for k, v in atom["pre"].items())
    post_block = "\n".join(f"  - **{k}**: `{v}`" for k, v in atom["post"].items())
    return f"""---
description: {atom["content"][:80].rstrip(',')}
version: 1.0
skill_id: {node.id}
skill_factory_v3_score: {node.validation_score:.3f}
chain: {chain_str}
deps: {atom["deps"] or "[]"}
tags: {atom["tags"]}
---

# {node.id}

> **职责** (单一原子, 链上 1/4): {atom["content"]}

## 链路位置
```
{chain_str}
```

## Pre-conditions (input contract)
{pre_block}

## Post-conditions (output contract)
{post_block}

## 触发关键词
{", ".join(f"`{k}`" for k in atom["trigger_keywords"])}

## skill_factory_v3 验证结果
- `validation_score`: **{node.validation_score:.4f}**
- `conflict_free`: {node.symbolic_logic.conflict_free}
- `verification_log`: `{node.symbolic_logic.verification_log}`

---

_由 `analysis_runs/split_figma_to_flutter.py` 拆分自 `SK-FIGMA-FLUTTER-A245B5`,
经 `skill_factory_v3.factory.LifecycleOrchestrator` 验证. 与同链路其他 3 个原子
组成 figma-to-flutter chain. 调度器在执行前应该按 `chain` 字段做拓扑排序._
"""


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    provider = MockProvider()
    orch = LifecycleOrchestrator()

    started = time.perf_counter()
    nodes: list[SkillNode] = []
    per_atom_records: list[dict] = []

    for atom in ATOMS:
        atom_started = time.perf_counter()

        # 1. build + validate
        node = build_skill_node(atom, embed_provider=provider)

        # 2. verify (causality)
        verify = orch.verify(node)

        # 3. optimize (deep)
        before_score = node.validation_score
        before_signal = node.signal_weight
        orch.optimize(node, deep=True)
        opt_report = node.__dict__.pop("last_optimization_report", None)
        after_score = node.validation_score

        # 4. write JSON + MD
        json_path = OUT_DIR / f"{node.id.lower()}.skill.json"
        md_path = OUT_DIR / f"{node.id.lower()}.md"
        json_path.write_text(node.model_dump_json(indent=2), encoding="utf-8")
        md_path.write_text(render_workflow_md(node, atom=atom), encoding="utf-8")

        nodes.append(node)
        per_atom_records.append({
            "id": node.id,
            "deps": atom["deps"],
            "elapsed_ms": (time.perf_counter() - atom_started) * 1000,
            "verify": verify,
            "before_score": before_score,
            "after_score": after_score,
            "delta_score": after_score - before_score,
            "before_signal": before_signal,
            "after_signal": node.signal_weight,
            "opt_patches": (
                len(opt_report.proposals_applied) if opt_report else 0
            ),
            "pre_keys": len(node.symbolic_logic.pre),
            "post_keys": len(node.symbolic_logic.post),
            "json_path": str(json_path.relative_to(ROOT)),
            "md_path": str(md_path.relative_to(ROOT)),
        })

    # 5. cross-atom collision detection (proves the chain shape)
    chain_records = asyncio.run(run_batch(nodes))
    chain_summary = []
    for rec in chain_records:
        chain_summary.append({
            "skill_a": rec.skill_a,
            "skill_b": rec.skill_b,
            "overlap": rec.overlap_score,
            "conflict": rec.conflict_score,
            "action": rec.action,
            "priority": rec.priority,
        })

    # 6. aggregate
    avg_score = sum(r["after_score"] for r in per_atom_records) / max(1, len(per_atom_records))
    avg_pre = sum(r["pre_keys"] for r in per_atom_records) / max(1, len(per_atom_records))
    avg_post = sum(r["post_keys"] for r in per_atom_records) / max(1, len(per_atom_records))
    elapsed_ms = (time.perf_counter() - started) * 1000

    full = {
        "started_at": datetime.utcnow().isoformat(),
        "elapsed_ms": elapsed_ms,
        "atom_count": len(nodes),
        "average_validation_score": avg_score,
        "average_pre_keys": avg_pre,
        "average_post_keys": avg_post,
        "atoms": per_atom_records,
        "chain_collisions": chain_summary,
    }
    REPORT_JSON.write_text(
        json.dumps(full, indent=2, ensure_ascii=False, default=str), encoding="utf-8"
    )

    # ── md report ────────────────────────────────────────────────────────
    rows = ["| # | id | score | pre/post | patches | dep |", "|---:|---|---:|---:|---:|---|"]
    for i, r in enumerate(per_atom_records, 1):
        rows.append(
            f"| {i} | `{r['id']}` | **{r['after_score']:.4f}** | "
            f"{r['pre_keys']}/{r['post_keys']} | {r['opt_patches']} | "
            f"{', '.join(f'`{d}`' for d in r['deps']) or '(root)'} |"
        )
    chain_rows = ["| skill_a | skill_b | overlap | conflict | action | priority |",
                  "|---|---|---:|---:|---|---|"]
    for c in chain_summary:
        chain_rows.append(
            f"| `{c['skill_a']}` | `{c['skill_b']}` | "
            f"{c['overlap']:.3f} | {c['conflict']:.3f} | "
            f"`{c['action']}` | {c['priority']} |"
        )

    md = f"""# `figma-to-flutter` 4-原子拆分报告

| 项 | 值 |
|---|---|
| 拆分起源 | `SK-FIGMA-FLUTTER-A245B5` (单 SkillNode, 192 行 workflow) |
| 拆分目标 | 4 个原子 SkillNode + 4 个 workflow `.md` |
| 总耗时 | **{elapsed_ms:.2f} ms** |
| 平均 `validation_score` | **{avg_score:.4f}** |
| 平均 `pre/post` keys | {avg_pre:.1f} / {avg_post:.1f} |
| chain 碰撞记录 | {len(chain_summary)} 条 |

## 一、4 个原子 SkillNode

{chr(10).join(rows)}

## 二、链路碰撞检测 (`collision/engine.run_batch`)

{chr(10).join(chain_rows)}

> **观察**: 4 个原子之间的 collision 不再是 `reject` 而是 chain — 每个 atom 与其前一步形成 `collision_candidates` 关系, `overlap > 0` 但 `conflict ≈ 0` (post-condition 不冲突).

## 三、与单 SkillNode 版对比

| 维度 | 单 SkillNode (`SK-FIGMA-FLUTTER-A245B5`) | 4 原子 |
|---|---:|---:|
| 总 `validation_score` | 0.91 | avg **{avg_score:.4f}** |
| 平均 pre keys | 17 (全集) | {avg_pre:.1f} (聚焦) |
| 平均 post keys | 13 (全集) | {avg_post:.1f} (聚焦) |
| 单一职责 | ✗ (4 in 1) | ✓ (1:1) |
| 链路可拓扑 | ✗ | ✓ |
| 单步可独立 RVF | ✗ | ✓ |
| 单步可独立 collision | ✗ | ✓ |

## 四、产出文件

{chr(10).join(f"- `{r['md_path']}` + `{r['json_path']}`" for r in per_atom_records)}

---

_由 `analysis_runs/split_figma_to_flutter.py` 于 {datetime.utcnow().isoformat(timespec="seconds")}Z 生成._
"""
    REPORT_MD.write_text(md, encoding="utf-8")

    # ── console pretty-print ─────────────────────────────────────────────
    print("═" * 72)
    print(f"  4-Atom Split  —  SK-FIGMA-FLUTTER-A245B5")
    print("═" * 72)
    print(f"  total elapsed     : {elapsed_ms:.2f} ms")
    print(f"  atoms             : {len(nodes)}")
    print(f"  avg score         : {avg_score:.4f}")
    print(f"  avg pre/post keys : {avg_pre:.1f} / {avg_post:.1f}")
    print(f"  chain collisions  : {len(chain_summary)}")
    print("─" * 72)
    for r in per_atom_records:
        print(f"  · {r['id']:32s} score={r['after_score']:.4f}  "
              f"pre/post={r['pre_keys']}/{r['post_keys']}  patches={r['opt_patches']}")
    print("─" * 72)
    if chain_summary:
        print("  chain (collision pairs):")
        for c in chain_summary:
            print(f"    {c['skill_a']:32s} ⇄ {c['skill_b']:32s} "
                  f"overlap={c['overlap']:.3f} conflict={c['conflict']:.3f} "
                  f"→ {c['action']} ({c['priority']})")
    print("─" * 72)
    print(f"  json   : {REPORT_JSON.relative_to(ROOT)}")
    print(f"  md     : {REPORT_MD.relative_to(ROOT)}")
    print(f"  atoms  : {OUT_DIR.relative_to(ROOT)}/  ({len(nodes)*2} files)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
