# Sprint 10.1 — `lock:content` + R9 timing instrumentation (live log)

**Date**: 2026-05-08
**Pre-run backup**:
  `~/.skill_factory/index.sqlite.preStep10_1.bak`
  `~/.skill_factory/shards.preStep10_1.bak/`

## Goals

1. Close the Sprint 9 R9-translated-meta-content incident at the
   source. New convention: any node carrying `lock:content` /
   `lock:pre` / `lock:post` skips the matching R9 rewrite **before**
   any provider call.
2. Surface per-rule R9 timing in the batch summary so future
   investigations don't have to grep the DeepSeek log for latency
   data.

## Code summary

* `sf3/factory/llm_rewriter.py`
  - New constants `LOCK_CONTENT` / `LOCK_PRE` / `LOCK_POST`.
  - New helper `is_locked(node, kind)` — pure tag-membership check;
    raises `ValueError` for unknown `kind` so typos surface fast.
  - `propose_content_rewrite` short-circuits when `lock:content`
    is set, BEFORE the env / provider checks.
  - `propose_pre_post_rewrite` short-circuits when EITHER
    `lock:pre` OR `lock:post` is set (the two halves share one LLM
    round, so locking either is sufficient).

* `sf3/factory/meta_skill.py`
  - Adds `lock:content` to `META_TAGS`. Every fresh registration
    via `sf3 skill register-meta` now ships pinned by default.

* `sf3/factory/content_optimizer.py`
  - `PatchProposal.duration_ms: float = 0.0` (new field).
  - `OptimizationReport.to_dict` carries it through into
    `ReflectReport.optimize_patches`.
  - `rule_llm_rewrite_content` / `rule_llm_rewrite_pre_post`
    instrumented with `time.perf_counter`; rounded to 3 decimal
    places so the field stays JSON-pretty.

* `sf3/factory/reflect_summary.py`
  - New `## R9 timing` section, rendered iff at least one R9 patch
    landed in the batch. Columns: `rule | calls | total (ms) |
    avg (ms) | max (ms)`.

## Test additions (10 new, all green)

* `tests/unit/factory/test_llm_rewriter.py` (+8):
  - `test_is_locked_matches_each_kind`
  - `test_is_locked_rejects_unknown_kind`
  - `test_propose_content_short_circuits_when_locked`
  - `test_propose_pre_post_short_circuits_when_locked_pre`
  - `test_propose_pre_post_short_circuits_when_locked_post`
  - `test_r9_rules_return_no_patches_for_locked_node`
  - `test_r9_content_rule_records_duration_ms` — sleeps 20 ms in
    a stub provider, asserts patch.duration_ms ≥ 15 ms.
  - `test_r9_locked_path_still_records_duration_ms_floor` — locked
    short-circuit returns in <50 ms.

* `tests/unit/factory/test_reflect.py` (+2):
  - `test_render_summary_md_includes_r9_timing_when_patches_present`
  - `test_render_summary_md_omits_r9_timing_when_no_r9_patches`

Pre-flight: 304 passed in 6.72s, ruff clean.

## Live run — re-register + reflect SK-SF3-META

```
$ sf3 skill register-meta --force
[✓] re-registered SK-SF3-META
 validation_score : 0.9100
 conflict_free    : True
 tags             : domain:meta/self, kind:orchestrator,
                    lock:content,                 ← NEW
                    meta, orchestrator, self, sf3, sprint9, v3-2026-05
```

```
$ time sf3 skill reflect SK-SF3-META --deep-llm
real    0m15.955s          ← Sprint 9 Step 4 was 37.082s, Δ -21.1s
[✓] reflected SK-SF3-META
 mode           : deep-llm + are
 score          : 0.9100 → 0.9100  (Δ +0.0000)
 optimize iters : 3        ← was 4 in Sprint 9 (R9 content rule no
                              longer adds an iteration)
 optimize patches: 3       ← was 5 in Sprint 9
   · R4_dedupe_keywords               field=trigger_keywords  Δ=+0.0000
   · R2_add_quantitative_hint         field=content           Δ=+0.0000
   · R8_audit_evidence_backfill       field=audit_evidence    Δ=+0.0000
 ARE            : layer1=8 layer2=8 layer3=8 layer4=8  edges +7/~0
```

**Diff vs Sprint 9 Step 4**:

| metric | Step 4 (Sprint 9) | Step 10.1 (Sprint 10) | Δ |
|---|---:|---:|---|
| total wall-clock          | 37.082 s | 15.955 s | **-21.13 s** |
| optimize iterations       | 4 | 3 | -1 |
| total patches kept        | 5 | 3 | -2 |
| `R9_llm_rewrite_content` patches | 1 | **0** | locked ✅ |
| `R9_llm_rewrite_pre_post` patches | 0 | 0 | unchanged |
| ARE edges added           | 7 | 7 | unchanged |
| validation_score          | 0.9100 | 0.9100 | unchanged |

The 21 s saving is the LLM round-trip we no longer make. The
Sprint 9 reflect spent ~25 s on the R9 content rewrite (DeepSeek-V4
median 18-25 s for our prompt sizes); the lock skips the call
entirely so the budget collapses to verify + R1-R8 + ARE.

## Content audit — Chinese narrative preserved

```
ORIGINAL  META_CONTENT  (from sf3.factory.meta_skill)
sf3 是一个自生长的 Skill 工厂。它接收自然语言描述的意图，通过 generate → validate
→ optimize → reflect 闭环，产出可验证、可组合、可碰撞的 SkillNode，并通过 ARE
在节点之间建立注意力加权的认知边，使整个网络随使用持续收敛而非退化。
[148 chars]

AFTER REFLECT  (live SQLite)
sf3 是一个自生长的 Skill 工厂。它接收自然语言描述的意图，通过 generate → validate
→ optimize → reflect 闭环，产出可验证、可组合、可碰撞的 SkillNode，并通过 ARE
在节点之间建立注意力加权的认知边，使整个网络随使用持续收敛而非退化。
 [integration-note: 建议补充量化成功阈值 (如 PSNR ≥ 35dB / SSIM ≥ 0.95 / 延迟 ≤ 800ms)]
[222 chars, Δ +74]
```

The first 148 characters are byte-identical to `META_CONTENT`. The
+74-character tail is `R2_add_quantitative_hint`, a deterministic
R1-R8 rule that **is not blocked by `lock:content`** — by design.
`lock:content` retires the *R9 LLM rewrite* axis (the entire reason
the lock exists), not every form of content mutation. If we ever
need a stricter mode, that's a future `lock:content_strict` knob.

## Verification at commit time

  ruff check sf3 tests        → All checks passed!
  pytest -q                   → 304 passed in 6.72s   (+10 new tests)
  live re-register            → 0.91 score, lock:content tag persisted
  live reflect --deep-llm     → 15.96 s (-21 s vs Sprint 9), 0 R9 patches
  live content                → 148-char Chinese prefix byte-identical

The Sprint 9 R9-translated-meta-content incident is **structurally
closed**: future `sf3 skill reflect SK-SF3-META --deep-llm` runs
will preserve the canonical Chinese narrative without manual
intervention.
