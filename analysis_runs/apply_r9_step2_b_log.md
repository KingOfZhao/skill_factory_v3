# R9 Step 2.5 — `plan B (refined)` apply log

**Date**: 2026-05-07
**Source dry-run**: `analysis_runs/r9_dryrun/r9-dryrun-20260507T115222.json`
(git-ignored, see `.gitignore`)
**Applier script**: `analysis_runs/apply_r9_step2_b.py`
**Backups**: `~/.skill_factory/index.sqlite.preR9stp2b.bak`,
              `~/.skill_factory/shards.preR9stp2b.bak/`

## Decision

Out of the 14 substantive patches surfaced by the second R9 dry-run
(itself a reduction from the first run's 32, courtesy of the
once-per-optimize gate + key-superset sanitiser), 6 were approved for
apply, 8 were rejected.

| Decision class | Count | Rationale |
|---|---:|---|
| **Apply (verbatim from R9)** | 4 | The 4 high-Δ temp nodes' pre/post — `context_required` preserved, semantically meaningful additive predicates added. Causality verifier reports +0.31 each. |
| **Apply (manual edit on top of R9)** | 2 | `SK-FIGMA-FLUTTER-V3-XLATE`: `pre += {"conversion_rule_count": 11}` (factual derivation from the body) and `post += {"conversion_rules_applied": true}`. The R9-proposed `psnr_ge_35db` / `ssim_ge_0.95` / `latency_le_800ms` keys were **rejected** — those are PIXDIFF's post-conditions, not XLATE's, and writing them into XLATE.post would cross the cross-skill contract boundary. |
| **Reject (Δ=0 stylistic re-flow)** | 6 | All R9_llm_rewrite_content patches across all nodes were Δ=0 — pure paraphrase / line-break churn / English↔Chinese reorder. Kept out of git for noise reduction. |
| **Reject (over-strong, key already covered)** | 2 | The PSNR/SSIM/latency keys mentioned above (counted as 2 patches because they came as one R9 pre/post proposal but contained 3 over-stepping post-keys + 1 acceptable pre-key). |

## Applied changes (exact post-state)

### `SK-28A57450` — Subgraph Collision (arXiv 2511.13579)

- **Score**: 0.600 → **0.910** (Δ +0.310)
- **pre**:  `{"context_required": "ai_agent_pipeline", "skillgraph_present": true, "conflict_detection_needed": true}`
- **post**: `{"produced_artifact": "derived_skill_from_2511.13579", "conflicts_detected": true, "merges_performed": true}`

### `SK-5E07500E` — SkillGraph from Procedural Text (arXiv 2511.02468)

- **Score**: 0.600 → **0.900** (Δ +0.300)
- **pre**:  `{"context_required": "ai_agent_pipeline", "procedure_text_available": true}`
- **post**: `{"produced_artifact": "derived_skill_from_2511.02468", "skillgraph_constructed": true}`

### `SK-94F9C20B` — LLM Program Synthesis (arXiv 2510.06789)

- **Score**: 0.600 → **0.910** (Δ +0.310)
- **pre**:  `{"context_required": "ai_agent_pipeline", "technique_id": "2510.06789"}`
- **post**: `{"produced_artifact": "derived_skill_from_2510.06789", "derived_skill": true}`

### `SK-3D1B203F` — Neuro-Symbolic Skill Generation (arXiv 2509.12345)

- **Score**: 0.600 → **0.910** (Δ +0.310)
- **pre**:  `{"context_required": "ai_agent_pipeline", "technique_referenced": "arXiv:2509.12345", "requires_verifiable_causality": true}`
- **post**: `{"produced_artifact": "derived_skill_from_2509.12345", "derived_from": "arXiv:2509.12345", "skill_type": "neuro_symbolic"}`

### `SK-FIGMA-FLUTTER-V3-XLATE`

- **Score**: 0.910 → **0.910** (Δ +0.000; already at ceiling, this apply is for predicate richness, not score)
- **pre**:  original 8 keys preserved + `"conversion_rule_count": 11`
- **post**: original 6 keys preserved + `"conversion_rules_applied": true`

## Totals

- **Nodes touched**: 5
- **Σ validation_score Δ**: **+1.230**
- **Total SkillNodes in index**: 9 (unchanged)
- **Tests**: 266 passed (no regression introduced by the apply)

## Rollback

```bash
cp ~/.skill_factory/index.sqlite.preR9stp2b.bak ~/.skill_factory/index.sqlite
rm -rf  ~/.skill_factory/shards
cp -r ~/.skill_factory/shards.preR9stp2b.bak    ~/.skill_factory/shards
```

## Sanitize gate — empirical proof of effectiveness

The first R9 dry-run (this is referenced because the gate was added
*because* of it) had 5 patches that silently dropped a downstream
artefact key. Those exact 5 patches were sanitised away to `None` in
the second dry-run; this apply log confirms the chain stays intact:

- `SK-FIGMA-FLUTTER-V3-MONO`.post still contains `screenshot_2x_png`
  (PIXDIFF skill input).
- `SK-FIGMA-FLUTTER-V3-ASSET`.pre still contains
  `batch_size_per_request: 30`; `.post` still contains
  `side_effects: filesystem_writes`.
- All four high-Δ temp nodes still carry `context_required:
  ai_agent_pipeline` (the original environment precondition); R9 only
  *added* alongside it.
