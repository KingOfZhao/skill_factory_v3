---
description: 通过 ImageMagick `compare -metric PSNR` 与 scikit-image `SSIM` 双指标量化 Flutter 模拟器截图与
version: 1.0
skill_id: SK-PIXEL-DIFF-VALIDATOR
skill_factory_v3_score: 0.910
chain: SK-SWIFTUI-TO-FLUTTER-XLATE → SK-PIXEL-DIFF-VALIDATOR
deps: ['SK-SWIFTUI-TO-FLUTTER-XLATE']
tags: ['atom', 'validator', 'quantitative', 'pixel-perfect']
---

# SK-PIXEL-DIFF-VALIDATOR

> **职责** (单一原子, 链上 1/4): 通过 ImageMagick `compare -metric PSNR` 与 scikit-image `SSIM` 双指标量化 Flutter 模拟器截图与 Figma `screenshot@2x.png` 的差异, 阈值: PSNR ≥ 35dB, SSIM ≥ 0.95. 不达标返回退出码 50.

## 链路位置
```
SK-SWIFTUI-TO-FLUTTER-XLATE → SK-PIXEL-DIFF-VALIDATOR
```

## Pre-conditions (input contract)
  - **figma_screenshot_path**: `figma_output/screenshot@2x.png`
  - **flutter_screenshot_path**: `/tmp/flutter_screenshot.png`
  - **imagemagick_compare_binary**: `compare`
  - **skimage_ssim_module**: `skimage.metrics.structural_similarity`
  - **psnr_threshold_db**: `35.0`
  - **ssim_threshold**: `0.95`
  - **exit_code_on_fail**: `50`

## Post-conditions (output contract)
  - **psnr_db_measured**: `>=35`
  - **ssim_measured**: `>=0.95`
  - **pixel_diff_passed**: `True`
  - **diff_report_json_path**: `figma_output/diff_report.json`
  - **exit_code**: `0`
  - **side_effects**: `diff_report_written`

## 触发关键词
`pixel-diff`, `psnr`, `ssim`, `imagemagick`, `scikit-image`, `screenshot`, `compare`, `validate`

## skill_factory_v3 验证结果
- `validation_score`: **0.9100**
- `conflict_free`: True
- `verification_log`: `content_optimizer: 3 patches applied; score 0.910 → 0.910`

---

_由 `analysis_runs/split_figma_to_flutter.py` 拆分自 `SK-FIGMA-FLUTTER-A245B5`,
经 `skill_factory_v3.factory.LifecycleOrchestrator` 验证. 与同链路其他 3 个原子
组成 figma-to-flutter chain. 调度器在执行前应该按 `chain` 字段做拓扑排序._
