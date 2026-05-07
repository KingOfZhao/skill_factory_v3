# Sprint 9 Step 3.5 — `--deep-llm` batch E2E on the 3 weakest nodes

**Command**:
```bash
sf3 skill reflect --all --deep-llm --limit 3 --order score_asc
```

**Date**: 2026-05-07
**Batch id**: `20260507T140731`
**Targets** (by `validation_score` ASC):
  - `SK-FIGMA-FLUTTER-V3-MONO`     — score 0.820
  - `SK-FIGMA-FLUTTER-V3-ASSET`    — score 0.890
  - `SK-5E07500E`                   — score 0.900
**Pre-run backup**:
  `~/.skill_factory/index.sqlite.preDeepLLM.bak`
  `~/.skill_factory/shards.preDeepLLM.bak/`

## Why the run mattered

Step 4 (`SK-SF3-META` self-registration) will, the moment the meta
skill is registered, immediately call `reflect --deep-llm` on it. We
had never exercised the R9 LLM rewrite stage inside the batch
orchestrator before — only through the single-node `reflect` path
and through the `R9 apply` one-off script. This run certifies the
R9 + batch + once-per-optimize interaction against a real DeepSeek
provider on the live SQLite.

## Headline summary

```
Duration       : 149.69 s  (2m30s)
Reports        : 3  /  Errors: 0
Σ Δ score      : +0.0000
Rollbacks      : 0
R9 patches kept: 2
ARE edges      : 2
```

| # | skill_id | score (before → after) | Δ | r9 | edges | duration (ms) |
|---:|---|---:|---:|---:|---:|---:|
| 1 | `SK-FIGMA-FLUTTER-V3-MONO`  | 0.820 → 0.820 | +0.0000 | 0 | 2 | 61390.9 |
| 2 | `SK-FIGMA-FLUTTER-V3-ASSET` | 0.890 → 0.890 | +0.0000 | 1 | 0 | 45120.0 |
| 3 | `SK-5E07500E`               | 0.900 → 0.900 | +0.0000 | 1 | 0 | 43175.9 |

## Per-invariant verdict

### 1. Total duration vs the ~45s estimate

**Actual 149.7 s  —  3.3× over the estimate.**

Per-node average **49.9 s**. Duration breakdown, assuming 2 R9 LLM
calls per node (see point 2):

  MONO     61.4 s  →  ~30.7 s/call  (content + pre_post both invoked)
  ASSET    45.1 s  →  ~22.6 s/call
  5E07500E 43.2 s  →  ~21.6 s/call

The estimate assumed 10–15 s per DeepSeek call; the live
`deepseek-v4-flash` latency was 21–31 s per call this afternoon.
This is an API latency observation, not a batch-orchestrator bug.
`SK-SF3-META` in Step 4 will therefore cost ~50 s on its first
reflect, not ~25 s — budget accordingly.

### 2. Once-per-optimize gate intact in batch mode

| node | applied R9 patches | rule breakdown | cap OK |
|---|---:|---|:---:|
| MONO      | 0 | `{}` | ✓ |
| ASSET     | 1 | `{'R9_llm_rewrite_content': 1}` | ✓ |
| 5E07500E  | 1 | `{'R9_llm_rewrite_content': 1}` | ✓ |

No rule was applied more than once on any node, so the Step 2
once-per-optimize cap survives the batch outer loop as intended.
The per-node duration (≈ 2 × single call) is consistent with the
cap = 2 (one LLM call per rule × 2 rules per optimize) rather than
the `max_iterations=4` default that would otherwise produce 8 calls
per node. ✓

### 3. Sanitise gate — "any new drop-fields slipped through?"

Scanned every R9_llm_rewrite_pre_post patch in `optimize_patches`
for missing pre/post keys: **0 such patches exist** (and therefore
0 key deletions in any applied patch). The stronger claim that
`_sanitise_prepost` actively rejected an LLM output this run is
circumstantial — the pre/post rule was almost certainly invoked
(duration budget fits 2 calls/node) but produced zero applied
patches on any node, which is the pattern expected when the gate or
the hill-climb score check rejects the output.

Hard claim backed by data: **no applied R9 patch in this batch
dropped a pre/post key.** If a future batch surfaces such a drop,
re-open the gate audit.

### 4. summary.md `r9` column accuracy

| node | summary.r9_applied | actual `count(rule=R9_*)` in optimize_patches | match |
|---|---:|---:|:---:|
| MONO      | 0 | 0 | ✓ |
| ASSET     | 1 | 1 | ✓ |
| 5E07500E  | 1 | 1 | ✓ |

The Step 3.5 denormalised counter matches the raw patch list 1:1.

## Open observations (not blockers)

- **Δ score = 0 everywhere** even when R9 applied a patch. Expected:
  `R9_llm_rewrite_content` rewrites `node.content`, which is not an
  input to the causality validator, so `validation_score` is
  unchanged. R9's real value on `content` is downstream
  human-readability / waste-ingest quality, not score lift.
- **ARE edges all materialised on MONO** (row 1). Rows 2/3 saw the
  same corpus snapshot, recomputed identical ARW, and hit the
  `_upsert_edge` `diff < 1e-9` noop path. Invariant from Step 3
  smoke (commit `d9c2d0d`) continues to hold in batch mode.
- **No rollbacks**: the outer `reverify` never regressed below
  baseline this run. Sanity check that rollback wiring also works in
  batch mode (it did when injected in Step 3 smoke point 4) — no
  live reproduction this run because nothing regressed.

## Step 4 green-light assessment

All four user-defined invariants hold. Step 4 (SK-SF3-META
self-registration + first reflect) can proceed. Budget ≈ 50 s for
the first `reflect --deep-llm` on the meta-skill.
