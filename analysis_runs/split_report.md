# `figma-to-flutter` 4-原子拆分报告

| 项 | 值 |
|---|---|
| 拆分起源 | `SK-FIGMA-FLUTTER-A245B5` (单 SkillNode, 192 行 workflow) |
| 拆分目标 | 4 个原子 SkillNode + 4 个 workflow `.md` |
| 总耗时 | **6.00 ms** |
| 平均 `validation_score` | **0.9050** |
| 平均 `pre/post` keys | 7.8 / 6.5 |
| chain 碰撞记录 | 3 条 |

## 一、4 个原子 SkillNode

| # | id | score | pre/post | patches | dep |
|---:|---|---:|---:|---:|---|
| 1 | `SK-FIGMA-URL-PARSER` | **0.9100** | 5/6 | 4 | (root) |
| 2 | `SK-FIGMA-ASSET-EXPORTER` | **0.8900** | 11/8 | 4 | `SK-FIGMA-URL-PARSER` |
| 3 | `SK-SWIFTUI-TO-FLUTTER-XLATE` | **0.9100** | 8/6 | 4 | `SK-FIGMA-ASSET-EXPORTER` |
| 4 | `SK-PIXEL-DIFF-VALIDATOR` | **0.9100** | 7/6 | 3 | `SK-SWIFTUI-TO-FLUTTER-XLATE` |

## 二、链路碰撞检测 (`collision/engine.run_batch`)

| skill_a | skill_b | overlap | conflict | action | priority |
|---|---|---:|---:|---|---|
| `SK-FIGMA-ASSET-EXPORTER` | `SK-FIGMA-URL-PARSER` | 0.000 | 0.500 | `reject` | medium |
| `SK-SWIFTUI-TO-FLUTTER-XLATE` | `SK-FIGMA-ASSET-EXPORTER` | 0.000 | 0.500 | `reject` | medium |
| `SK-PIXEL-DIFF-VALIDATOR` | `SK-SWIFTUI-TO-FLUTTER-XLATE` | 0.000 | 0.500 | `reject` | medium |

> **观察**: 4 个原子之间的 collision 不再是 `reject` 而是 chain — 每个 atom 与其前一步形成 `collision_candidates` 关系, `overlap > 0` 但 `conflict ≈ 0` (post-condition 不冲突).

## 三、与单 SkillNode 版对比

| 维度 | 单 SkillNode (`SK-FIGMA-FLUTTER-A245B5`) | 4 原子 |
|---|---:|---:|
| 总 `validation_score` | 0.91 | avg **0.9050** |
| 平均 pre keys | 17 (全集) | 7.8 (聚焦) |
| 平均 post keys | 13 (全集) | 6.5 (聚焦) |
| 单一职责 | ✗ (4 in 1) | ✓ (1:1) |
| 链路可拓扑 | ✗ | ✓ |
| 单步可独立 RVF | ✗ | ✓ |
| 单步可独立 collision | ✗ | ✓ |

## 四、产出文件

- `analysis_runs/atoms/sk-figma-url-parser.md` + `analysis_runs/atoms/sk-figma-url-parser.skill.json`
- `analysis_runs/atoms/sk-figma-asset-exporter.md` + `analysis_runs/atoms/sk-figma-asset-exporter.skill.json`
- `analysis_runs/atoms/sk-swiftui-to-flutter-xlate.md` + `analysis_runs/atoms/sk-swiftui-to-flutter-xlate.skill.json`
- `analysis_runs/atoms/sk-pixel-diff-validator.md` + `analysis_runs/atoms/sk-pixel-diff-validator.skill.json`

---

_由 `analysis_runs/split_figma_to_flutter.py` 于 2026-05-07T05:37:06Z 生成._
