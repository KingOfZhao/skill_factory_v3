# `sf3 skill reflect --all` — batch `20260507T140731`

- **Started**:  2026-05-07T14:07:31.242109
- **Finished**: 2026-05-07T14:10:00.930075
- **Duration**: 149.69 s (149687 ms)
- **Mode**:     deep + ARE + R9
- **Ordering**: score_asc
- **Corpus**:   3 SkillNode(s) (limit=3)
- **Reports**:  3  /  Errors: 0

> **ARE corpus = batch-start snapshot.** SkillNode mutations from earlier reports inside this batch are NOT visible to later reports' ARE stage. ARW deltas across the batch are therefore deterministic but propagate one batch later than the optimize/score deltas. Re-run `--all` to fold this batch's writes into the next ARE round.

## Per-node

| # | skill_id | score (before → after) | Δ score | rollback | r9 | edges | duration (ms) |
|---:|---|---|---:|:---:|---:|---:|---:|
| 1 | `SK-FIGMA-FLUTTER-V3-MONO` | 0.820 → 0.820 | +0.0000 |   | 0 | 2 | 61390.9 |
| 2 | `SK-FIGMA-FLUTTER-V3-ASSET` | 0.890 → 0.890 | +0.0000 |   | 1 | 0 | 45120.0 |
| 3 | `SK-5E07500E` | 0.900 → 0.900 | +0.0000 |   | 1 | 0 | 43175.9 |

## Aggregates

- nodes processed:  **3**
- Σ Δ score:        **+0.0000**
- rollbacks fired:  **0**
- R9 patches kept:  **2**
- ARE edges written:**2**

## Errors

(none)
