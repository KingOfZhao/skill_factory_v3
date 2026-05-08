# Step 12.2 — predecisions (locked 2026-05-08)

This note stashes the step-2 design choices the user made *before*
step 2 starts, so step 2's commit/PR doesn't have to re-litigate them.

## 物理表数

**3 张物理表**, 不走"物理 1 表 + Python 3 模型"的折中.
理由 (用户原话): "9 条数据分流零风险, 而且后续加字段改哪张表
一目了然, 物理 1 表的'上帝表'问题只是推迟, 不是解决".

```
skills              -- 核心内容 + 验证状态 (P0)
skill_metadata      -- 运行时状态 (signal / decay / lock / 时间戳)
skill_graph_data    -- 关系和历史 (rvf_fragments / audit_evidence_chain)
                       NB: dependency / collision / merge_ancestry 不在这张表,
                           是 NetworkEdge 表的 read-side view
```

3 表通过 `skill_id` 外键关联. 9 件生产 SkillNode 用迁移脚本
INSERT INTO 3 张新表; 跑前自动备份 SQLite 到
`storage/sf3-pre-step12_2.db.bak`.

## status (新枚举字段, 不等于 forgetting_state)

`forgetting_state` 描述记忆衰减状态 (short_term / long_term);
`status` 描述节点的生命周期位置, **两者正交不合并**.

```
active        — 验证通过, 进入主网络
draft         — 生成中, 未完成验证
quarantined   — 验证失败, 隔离待处理
```

## domain (从 tags 抽出独立列)

`domain` 是一级检索字段, 单独索引. 迁移时:
- `tags['domain:meta/self']` ⇒ domain="meta/self", 从 tags 移除
- `tags['domain:figma_flutter_v3']` ⇒ domain="figma_flutter_v3", 从 tags 移除
- 不带 `domain:` 前缀的 tag 保持在 tags 原位
若一个 SkillNode 没有任何 `domain:*` tag, domain=NULL.

## 字段归属 (用户接受我的建议)

### SkillNode (核心内容 + 验证)

```
id (rename: skill_id)
content
neural_repr                    -- 8d embedding
symbolic_logic                 -- pre / post / causality_integrity / conflict_free / verification_log
validation_score
status                         -- NEW: active / draft / quarantined
domain                         -- NEW: 从 tags['domain:*'] 抽出
failure_signature
synthesis_method
source_data_type
schema_version
version                        -- SemVer
description
trigger_keywords
inputs
outputs
scripts
examples
tags                           -- 通用 tag (lock:* / domain:* 抽出后剩余)
```

### SkillMetadata (运行时状态)

```
skill_id (FK)
signal_weight
emergence_potential
domain_centrality
forgetting_state
time_decay_tau
recall_cycle
boost_factor
layer_rank_ratio
last_signal_reinforcement
auto_expire_at
lock_tags                      -- NEW: 从 tags['lock:*'] 抽出
created_at
updated_at
```

### SkillGraph (关系和历史)

```
skill_id (FK)
rvf_fragments                  -- list[RVFFragment]
audit_evidence_chain           -- list[AuditEvidence]
```

读取层暴露:
```python
skill_graph.dependency_ids       # 来自 NetworkEdge kind=depends_on
skill_graph.collision_history    # 来自 NetworkEdge kind=collides_with
skill_graph.merge_ancestry       # 来自 NetworkEdge kind=rewrites
```
这些是**派生**, 不实际存储.

### 删除字段

- `collision_candidates: list[str]` — Sprint 10 已迁到 NetworkEdge,
  双存浪费; 由 NetworkEdge 派生.

## 迁移策略

1. 备份 `storage/sf3.db` ⇒ `storage/sf3-pre-step12_2.db.bak`
2. 创建 3 张新表 (`skills_new` / `skill_metadata` / `skill_graph_data`)
3. INSERT INTO 三张新表, 从老 `skills` 表分流字段
4. ALTER TABLE 老 `skills` 表加自动重命名为 `skills_legacy_step12_1`
5. 重命名 `skills_new` ⇒ `skills`
6. 老表保留 1 周后可清, 失败时 ALTER TABLE 反向恢复

迁移脚本: `sf3/storage/migrations/step12_2_split_skill_god_object.py`
跑法: `sf3 admin migrate step12_2` (新增子命令)

## 测试义务 (step 2 close 前必须过)

- 9 件生产数据迁移后, 字段值 100% 一致 (单元测试断言)
- ALTER TABLE 反向恢复脚本能从 `skills_legacy_step12_1` 还原
- 所有现有 373 个测试继续 pass (所以 SkillNode 模型层向后兼容,
  Python 端 `SkillNode(**spec)` 仍能构造一个可用对象, 内部由 3 模型
  组装而成)
