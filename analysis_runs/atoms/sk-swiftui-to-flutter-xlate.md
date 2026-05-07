---
description: 把 SwiftUI 风格伪代码 + flutter_hints.json 转为 Flutter Dart 代码, 应用 11 条转换规则 (VStack→Col
version: 1.0
skill_id: SK-SWIFTUI-TO-FLUTTER-XLATE
skill_factory_v3_score: 0.910
chain: SK-FIGMA-ASSET-EXPORTER → SK-SWIFTUI-TO-FLUTTER-XLATE
deps: ['SK-FIGMA-ASSET-EXPORTER']
tags: ['atom', 'flutter', 'codegen', 'translator']
---

# SK-SWIFTUI-TO-FLUTTER-XLATE

> **职责** (单一原子, 链上 1/4): 把 SwiftUI 风格伪代码 + flutter_hints.json 转为 Flutter Dart 代码, 应用 11 条转换规则 (VStack→Column, HStack→Row, ZStack→Stack, .frame→SizedBox, .cornerRadius→BorderRadius, ...) 并通过 flutter_screenutil 做 375×812 适配.

## 链路位置
```
SK-FIGMA-ASSET-EXPORTER → SK-SWIFTUI-TO-FLUTTER-XLATE
```

## Pre-conditions (input contract)
  - **ios_pseudo_swift_path**: `figma_output/ios_pseudo_code.swift`
  - **flutter_hints_json_path**: `figma_output/flutter_hints.json`
  - **screen_util_base_w**: `375`
  - **screen_util_base_h**: `812`
  - **screen_util_version**: `^5.9.3`
  - **flutter_svg_version**: `^2.2.4`
  - **ban_material_icons**: `True`
  - **ban_with_opacity**: `True`

## Post-conditions (output contract)
  - **flutter_dart_main_path**: `lib/main.dart`
  - **design_tokens_dart_paths**: `lib/theme/app_colors.dart,lib/theme/app_text_styles.dart`
  - **all_dimensions_screenutil_suffixed**: `True`
  - **all_colors_hex_alpha**: `True`
  - **exit_code**: `0`
  - **side_effects**: `dart_files_written`

## 触发关键词
`flutter`, `dart`, `swiftui`, `translate`, `screenutil`, `design-token`, `color`, `typography`, `codegen`

## skill_factory_v3 验证结果
- `validation_score`: **0.9100**
- `conflict_free`: True
- `verification_log`: `content_optimizer: 4 patches applied; score 0.910 → 0.910`

---

_由 `analysis_runs/split_figma_to_flutter.py` 拆分自 `SK-FIGMA-FLUTTER-A245B5`,
经 `skill_factory_v3.factory.LifecycleOrchestrator` 验证. 与同链路其他 3 个原子
组成 figma-to-flutter chain. 调度器在执行前应该按 `chain` 字段做拓扑排序._
