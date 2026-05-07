# Sprint 9 Step 3 — reflect E2E smoke on `SK-28A57450`

**Date**: 2026-05-07
**Target**: `SK-28A57450` (post-R9-apply node — pre/post had 3 keys
each, ARE had previously generated `depends_on` edges to/from it).
**Driver**: `analysis_runs/reflect_smoke_28a57450.py`
**Backups (auto, restored at the end)**:
  `~/.skill_factory/index.sqlite.preReflectSmoke.bak`,
  `~/.skill_factory/shards.preReflectSmoke.bak/`

## Why this run mattered

Step 1 (ARE), Step 2 (R9 LLM rewrite), and Step 3 (reflect outer
loop) had each been validated in isolation, but Step 3's wiring of
the three of them through one orchestrator entry point had never
been smoke-tested end-to-end against the real on-disk SkillNode
state. This script enforces four invariants the user listed before
moving to Step 3.5 (`reflect --all`).

## Result — 9/9 green

| # | Invariant | Outcome | Detail |
|---|---|---|---|
| 1.fields  | ReflectReport has 15 expected fields | ✅ | none missing |
| 1.persist | JSON round-trips through `model_validate_json` | ✅ | report file under `analysis_runs/reflect_reports/` |
| 2.no_zeroed   | follow-up `run_are` does not zero any ARW | ✅ | 0 edges with arw == 0.0 after re-run |
| 2.bounded     | ARW deterministic across runs | ✅ | max\|Δ\| = 0.000000e+00 |
| 2.no_disappear| follow-up `run_are` keeps every existing edge | ✅ | 7 → 7 edges, 0 disappeared |
| 3.cap2        | R9 once-per-optimize gate holds inside `reflect` | ✅ | chat() called exactly 2× (= 1 content + 1 pre/post rule) |
| 4.rollback_triggered | reflect flips `rollback_triggered=True` on regression | ✅ | reason populated |
| 4.in_memory_restored | the in-memory SkillNode object is restored from snapshot | ✅ | bytewise JSON match |
| 4.sqlite_untouched   | SQLite payload unchanged | ✅ | `reflect()` does not persist; CLI gate refuses upsert when rollback fires |

## Per-checkpoint highlights

### 1. Field completeness

```
node before: score=0.910, pre=['context_required', 'skillgraph_present', 'conflict_detection_needed']
expected fields: 15, missing: []
rollback_triggered  : False
are_edges_written   : 7
r9_applied          : 0
optimize_patches    : 4 items
are_report.inputs   : 9
round-trip persist  : smoke-1-fields-SK-28A57450.json → re-loaded OK
```

The 9-node corpus produced a 7-edge `depends_on` chain over the 8
top-by-signal-weight survivors (N − 1 = 7), exactly as expected.
The R9 stage applied 0 patches in this run because `--deep-llm`
was not requested.

### 2. ARW stability

```
after reflect: 7 edges
after follow-up run_are: 7 edges  (visited=7, created=0, updated=0)
common edges: 7, disappeared: 0, new: 0
zeroed (= 0.0) common edges: 0
max |arw_after_reflect - arw_after_arerun|: 0.000000e+00
```

Confirms the user's specific concern: re-running `run_are` against
the same corpus does NOT clear or rewrite ARW. The `_upsert_edge`
fast path (`abs(before - new_arw) < 1e-9` → noop) sees a perfect
match on every edge, so `edges_updated` is 0 and the previous
weights survive verbatim.

### 3. Once-per-optimize gate

```
R9 LLM .chat() invocations: 2
R9 patches in report      : 0
```

A counting `chat()` stub recorded exactly 2 invocations across the
entire `reflect(deep_llm=True)` round — one for `R9_llm_rewrite_content`
and one for `R9_llm_rewrite_pre_post`. The hill-climb's
max_iterations=4 default would have produced 8 invocations without
the once-per-optimize cap landed in `4039068`. Cap is intact across
the reflect / optimize boundary.

### 4. Rollback

```
before: score=0.910
rollback_triggered: True
rollback_reason   : final score 0.0500 < baseline 0.9100; restored from pre-pipeline snapshot
in-memory node score after rollback: 0.910
in-memory node matches snapshot: True
SQLite SkillNode untouched: True
```

`validate_causality` was patched to force `score=0.05` on every
call, so the final reverify regressed from 0.910 → 0.05. The
orchestrator restored the in-memory `SkillNode` from the
pre-pipeline JSON snapshot via `setattr`, the resulting model
matches the original byte-for-byte, and the SQLite row was never
written (reflect() does not persist; the CLI guard `if not
report.rollback_triggered: _save_skill(...)` handles persistence
correctly in the live path).

## Reproduction

```bash
cd skill_factory_v3
.venv/bin/python analysis_runs/reflect_smoke_28a57450.py
```

The script is hermetic: it backs up `~/.skill_factory/{index.sqlite,
shards/}` on entry, restores between every checkpoint, and restores
the original state on exit. It returns exit code 0 when all 9
sub-checks pass and exit code 1 otherwise — suitable as a manual
regression check before commits that touch any of the three Step
1/2/3 surfaces.
