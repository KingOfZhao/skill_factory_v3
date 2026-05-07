# `sf3 skill reflect --all` — batch `20260507T230945`

- **Started**:  2026-05-07T23:09:45.280510
- **Finished**: 2026-05-07T23:10:49.686882
- **Duration**: 64.41 s (64407 ms)
- **Mode**:     deep + ARE + R9
- **Ordering**: signal_desc
- **Corpus**:   2 SkillNode(s) (limit=none)
- **Reports**:  2  /  Errors: 0

> **ARE corpus = batch-start snapshot.** SkillNode mutations from earlier reports inside this batch are NOT visible to later reports' ARE stage. ARW deltas across the batch are therefore deterministic but propagate one batch later than the optimize/score deltas. Re-run `--all` to fold this batch's writes into the next ARE round.

## Per-node

| # | skill_id | score (before → after) | Δ score | rollback | r9 | edges | duration (ms) |
|---:|---|---|---:|:---:|---:|---:|---:|
| 1 | `SK-FIGMA-FLUTTER-V3-MONO` | 0.820 → 0.910 | +0.0900 |   | 2 | 1 | 34937.4 |
| 2 | `SK-28A57450` | 0.910 → 0.910 | +0.0000 |   | 2 | 0 | 29469.2 |

## Aggregates

- nodes processed:  **2**
- Σ Δ score:        **+0.0900**
- rollbacks fired:  **0**
- R9 patches kept:  **4**
- ARE edges written:**1**

## R9 timing

| rule | calls | total (ms) | avg (ms) | max (ms) |
|---|---:|---:|---:|---:|
| `R9_llm_rewrite_content` | 2 | 24279.3 | 12139.7 | 16730.2 |
| `R9_llm_rewrite_pre_post` | 2 | 40124.7 | 20062.4 | 21919.2 |

## Errors

(none)
