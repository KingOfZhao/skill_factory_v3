---
description: 解析 Figma URL 提取 file-key + node-id, 校验格式, 失败时返回退出码 10. 纯字符串处理无网络副作用 — 单一职责单元.
version: 1.0
skill_id: SK-FIGMA-URL-PARSER
skill_factory_v3_score: 0.910
chain: SK-FIGMA-URL-PARSER (root)
deps: []
tags: ['atom', 'figma', 'url-parser', 'stateless']
---

# SK-FIGMA-URL-PARSER

> **职责** (单一原子, 链上 1/4): 解析 Figma URL 提取 file-key + node-id, 校验格式, 失败时返回退出码 10. 纯字符串处理无网络副作用 — 单一职责单元.

## 链路位置
```
SK-FIGMA-URL-PARSER (root)
```

## Pre-conditions (input contract)
  - **input_url**: `https://www.figma.com/design/<FILE_KEY>/...?node-id=<NODE_ID>`
  - **expected_url_scheme**: `https`
  - **expected_path_prefix**: `/design/`
  - **expected_query_param**: `node-id`
  - **exit_code_on_invalid**: `10`

## Post-conditions (output contract)
  - **extracted_file_key**: `<FILE_KEY>`
  - **extracted_node_id**: `<NODE_ID>`
  - **validation_passed**: `True`
  - **exit_code**: `0`
  - **idempotent**: `True`
  - **side_effects**: `none`

## 触发关键词
`figma`, `url`, `parse`, `validate`, `file-key`, `node-id`

## skill_factory_v3 验证结果
- `validation_score`: **0.9100**
- `conflict_free`: True
- `verification_log`: `content_optimizer: 4 patches applied; score 0.910 → 0.910`

---

_由 `analysis_runs/split_figma_to_flutter.py` 拆分自 `SK-FIGMA-FLUTTER-A245B5`,
经 `skill_factory_v3.factory.LifecycleOrchestrator` 验证. 与同链路其他 3 个原子
组成 figma-to-flutter chain. 调度器在执行前应该按 `chain` 字段做拓扑排序._
