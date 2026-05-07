# `sf3 skill reflect --all` — batch `20260507T134159`

- **Started**:  2026-05-07T13:41:59.614665
- **Finished**: 2026-05-07T13:41:59.617000
- **Duration**: 0.00 s (2 ms)
- **Mode**:     deep + ARE
- **Ordering**: signal_weight_desc
- **Corpus**:   9 SkillNode(s) (limit=none)
- **Reports**:  9  /  Errors: 0

> **ARE corpus = batch-start snapshot.** SkillNode mutations from earlier reports inside this batch are NOT visible to later reports' ARE stage. ARW deltas across the batch are therefore deterministic but propagate one batch later than the optimize/score deltas. Re-run `--all` to fold this batch's writes into the next ARE round.

## Per-node

| # | skill_id | score (before → after) | Δ score | rollback | r9 | edges | duration (ms) |
|---:|---|---|---:|:---:|---:|---:|---:|
| 1 | `SK-FIGMA-FLUTTER-V3-MONO` | 0.820 → 0.820 | +0.0000 |   | 0 | 7 | 0.5 |
| 2 | `SK-FIGMA-FLUTTER-V3-ASSET` | 0.890 → 0.890 | +0.0000 |   | 0 | 0 | 0.2 |
| 3 | `SK-FIGMA-FLUTTER-V3-PIXDIFF` | 0.910 → 0.910 | +0.0000 |   | 0 | 0 | 0.2 |
| 4 | `SK-FIGMA-FLUTTER-V3-URLP` | 0.910 → 0.910 | +0.0000 |   | 0 | 0 | 0.1 |
| 5 | `SK-FIGMA-FLUTTER-V3-XLATE` | 0.910 → 0.910 | +0.0000 |   | 0 | 0 | 0.2 |
| 6 | `SK-28A57450` | 0.910 → 0.910 | +0.0000 |   | 0 | 0 | 0.2 |
| 7 | `SK-3D1B203F` | 0.910 → 0.910 | +0.0000 |   | 0 | 0 | 0.2 |
| 8 | `SK-5E07500E` | 0.900 → 0.900 | +0.0000 |   | 0 | 0 | 0.2 |
| 9 | `SK-94F9C20B` | 0.910 → 0.910 | +0.0000 |   | 0 | 0 | 0.2 |

## Aggregates

- nodes processed:  **9**
- Σ Δ score:        **+0.0000**
- rollbacks fired:  **0**
- R9 patches kept:  **0**
- ARE edges written:**7**

## Errors

(none)
