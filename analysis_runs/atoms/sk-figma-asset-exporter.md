---
description: 通过 Figma REST API v1 拉取节点数据 + 批量导出 SVG 图标 / 3x PNG 图片, 实现指数退避重试 (5s→120s, max 8 
version: 1.0
skill_id: SK-FIGMA-ASSET-EXPORTER
skill_factory_v3_score: 0.890
chain: SK-FIGMA-URL-PARSER → SK-FIGMA-ASSET-EXPORTER
deps: ['SK-FIGMA-URL-PARSER']
tags: ['atom', 'figma', 'asset-exporter', 'io-heavy', 'network']
---

# SK-FIGMA-ASSET-EXPORTER

> **职责** (单一原子, 链上 1/4): 通过 Figma REST API v1 拉取节点数据 + 批量导出 SVG 图标 / 3x PNG 图片, 实现指数退避重试 (5s→120s, max 8 次, 倍率 1.5×), 连续 3 次 429 触发降级 (退出码 30). cache TTL 7 天.

## 链路位置
```
SK-FIGMA-URL-PARSER → SK-FIGMA-ASSET-EXPORTER
```

## Pre-conditions (input contract)
  - **figma_file_key**: `<FILE_KEY>`
  - **figma_node_id**: `<NODE_ID>`
  - **figma_token_path**: `.figma_token`
  - **figma_api_version**: `v1`
  - **retry_max_attempts**: `8`
  - **retry_base_delay_s**: `5.0`
  - **retry_max_delay_s**: `120.0`
  - **retry_multiplier**: `1.5`
  - **degrade_after_429**: `3`
  - **cache_ttl_days**: `7`
  - **batch_size_per_request**: `30`

## Post-conditions (output contract)
  - **node_data_json_path**: `figma_output/node_data.json`
  - **screenshot_2x_png_path**: `figma_output/screenshot@2x.png`
  - **svg_icons_dir**: `figma_output/assets/icons/`
  - **png_3x_assets_dir**: `figma_output/assets/images/`
  - **export_count**: `>=1`
  - **cache_hit**: `False`
  - **exit_code**: `0`
  - **side_effects**: `filesystem_writes`

## 触发关键词
`figma`, `rest-api`, `export`, `svg`, `png`, `asset`, `rate-limit`, `retry`, `exponential-backoff`, `cache`

## skill_factory_v3 验证结果
- `validation_score`: **0.8900**
- `conflict_free`: True
- `verification_log`: `content_optimizer: 4 patches applied; score 0.890 → 0.890`

---

_由 `analysis_runs/split_figma_to_flutter.py` 拆分自 `SK-FIGMA-FLUTTER-A245B5`,
经 `skill_factory_v3.factory.LifecycleOrchestrator` 验证. 与同链路其他 3 个原子
组成 figma-to-flutter chain. 调度器在执行前应该按 `chain` 字段做拓扑排序._
