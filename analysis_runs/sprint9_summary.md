# Sprint 9 — Self-Reflection Loop (summary)

**Status**: ✅ complete, 2026-05-07
**Tests**: 294 passed  /  Ruff: clean
**Scope**: ARE round + R9 LLM rewrite + reflect outer loop (single +
batch) + SK-SF3-META self-registration.

## Commits (chronological)

| Step | Commit | Title |
|---|---|---|
| 1   | (earlier) | ARE cascade + metaphor RVF revival closed loop |
| 2   | `73ea3e1` → `4039068` → `83a0c1a` | R9 LLM rewrite rules + once-per-optimize gate + 6 patches applied |
| 3   | `3d7f45b` | `sf3 skill reflect <id>` single-node outer loop |
| 3 smoke | `d9c2d0d` | 4/4-invariant end-to-end smoke on SK-28A57450 |
| 3.5 | `c1cc913` | `sf3 skill reflect --all` batch + summary.md |
| 3.5+--order | `4fd85f4` | canonical `--order` (signal/score × asc/desc) + live --deep-llm smoke |
| **4** | **`053c9d3`** | **`SK-SF3-META` self-registration + first reflect** |

## Live SQLite state at sprint close

| id | signal_weight | validation_score |
|---|---:|---:|
| SK-FIGMA-FLUTTER-V3-MONO     | 1.0000 | 0.820 |
| **SK-SF3-META**              | **0.9000** | **0.9100** ← new this sprint |
| SK-FIGMA-FLUTTER-V3-PIXDIFF  | 0.7000 | 0.910 |
| SK-FIGMA-FLUTTER-V3-URLP     | 0.7000 | 0.910 |
| SK-FIGMA-FLUTTER-V3-XLATE    | 0.7000 | 0.910 |
| SK-FIGMA-FLUTTER-V3-ASSET    | 0.7000 | 0.890 |
| SK-28A57450                  | 0.6000 | 0.910 |
| SK-3D1B203F                  | 0.6000 | 0.910 |
| SK-5E07500E                  | 0.6000 | 0.900 |
| SK-94F9C20B                  | 0.6000 | 0.910 |

**10 SkillNodes total**. `SK-SF3-META` content was briefly translated to
English by R9 on its first reflect; reverted to the canonical Chinese
narrative via `sf3 skill register-meta --force` at sprint close (byte-
identical to `sf3.factory.meta_skill.META_CONTENT`). Sprint 10 will
add a `pin:content` tag mechanism so R9 skips the meta skill's content
on future reflects.

## Backup inventory

All taken before each mutating step; kept on disk for easy rollback.

| tag | SQLite | shards dir |
|---|---|---|
| **preR9** (Step 2 apply, 6 patches) | `~/.skill_factory/index.sqlite.preR9.bak` | `~/.skill_factory/shards.preR9.bak/` |
| **preReflectSmoke** (Step 3 smoke) | `~/.skill_factory/index.sqlite.preReflectSmoke.bak` | `~/.skill_factory/shards.preReflectSmoke.bak/` |
| **preReflectAll** (Step 3.5 first live) | `~/.skill_factory/index.sqlite.preReflectAll.bak` | `~/.skill_factory/shards.preReflectAll.bak/` |
| **preDeepLLM** (Step 3.5 --deep-llm live) | `~/.skill_factory/index.sqlite.preDeepLLM.bak` | `~/.skill_factory/shards.preDeepLLM.bak/` |
| **preStep4** (Step 4 meta register + reflect) | `~/.skill_factory/index.sqlite.preStep4.bak` | `~/.skill_factory/shards.preStep4.bak/` |

## New / changed public surface (by sprint end)

### Schema
- `sf3.schema.ReflectReport` — outer-loop report with rollback flag,
  `are_edges_written`, `r9_applied`, `reflect_duration_ms`.

### Orchestrator
- `LifecycleOrchestrator.reflect(node, *, shallow, deep_llm, run_are,
   are_corpus, are_waste)` — single-node verify→optimize(+R9)→ARE→reverify
  with snapshot rollback.
- `LifecycleOrchestrator.reflect_batch(corpus, *, shallow, deep_llm,
   run_are, are_waste, limit, order, continue_on_error)` — batch driver.

### Optimization rules
- `R9_llm_rewrite_content` / `R9_llm_rewrite_pre_post` — DeepSeek-backed
  LLM rewrites, env-gated by `SF3_LLM_REWRITE=1`. Hard sanitise gate
  refuses any patch that drops a pre/post key. Once-per-optimize cap
  so an R9 rule is invoked at most once per `optimize()` round.

### CLI
- `sf3 skill reflect <id>` — single-node reflect with
  `--shallow|--no-are|--deep-llm|--file|--dry-run|--json|--report-dir`.
- `sf3 skill reflect --all` — batch reflect over every SQLite row,
  adds `--limit N`, `--order {signal,score}_{asc,desc}`,
  `--continue-on-error/--fail-fast`.
- `sf3 skill register-meta [--force] [--dry-run] [--json]` —
  SK-SF3-META self-registration.

### Meta-skill module
- `sf3.factory.meta_skill.{META_SKILL_ID, META_CONTENT, META_PRE,
   META_POST, META_TAGS, build_sk_sf3_meta}`.
- `sf3.factory.reflect_summary.render_summary_md(summary)` — markdown
  renderer consumed by `reflect --all` and any external tooling that
  wants the same digest shape.

## Key invariants proven end-to-end

| invariant | where proven |
|---|---|
| R9 sanitise gate rejects pre/post key drops | `tests/unit/factory/test_llm_rewriter.py` + Step 3.5 deep_llm live (0 applied deletions) |
| Once-per-optimize cap survives the reflect outer loop | Step 3 smoke (counting provider recorded exactly 2 chat()) + Step 3.5 live (duration budget fits 2 calls/node) |
| ARW stable under repeated `run_are` on same corpus | Step 3 smoke point 2 (max \|Δ\| = 0.000000e+00) |
| Rollback restores in-memory node from snapshot | Step 3 smoke point 4 + `test_reflect.py::test_reflect_rolls_back_on_score_regression` |
| SQLite row untouched on rollback | Step 3 smoke point 4 |
| `edges_updated == 0` when same corpus repeated in batch | Step 3.5 first live (MONO created 7, rows 2-9 saw 0 updates) |
| SK-SF3-META verify ≥ 0.80 | Step 4 live (0.91) + `test_meta_skill.py::test_build_sk_sf3_meta_passes_verify_with_score_ge_0_8` |
| SK-SF3-META integrates into the ARE network | Step 4 live (+7 edges, meta touches 2) |

## Artefacts kept in the repo (analysis_runs/)

- `reflect_smoke_28a57450.py` + `reflect_smoke_28a57450_log.md` — Step 3 smoke.
- `reflect_all_first_run_summary.md` — Step 3.5 default-mode first live run.
- `reflect_all_deep_llm_log.md` + `reflect_all_deep_llm_weakest3_summary.md` — Step 3.5 `--deep-llm` live.
- `step4_meta_skill_log.md` — Step 4 live.
- `sprint9_summary.md` — this file.
- `sprint10_scope_draft.md` — scope for the next sprint.

## Open items handed to Sprint 10

1. **`pin:content` tag** — R9 must skip `content` rewrites on any
   node carrying this tag; add SK-SF3-META to the pinned set by default.
   (Addresses the root cause of the R9-translated-meta-content
   incident.)
2. **Edge persistence** — the in-process `_EDGE_STORE` needs a SQLite
   backing so `sf3 are run` across processes sees prior ARW.
3. **`reflect --all --deep-llm` DAG-aware ordering** — today it walks
   score_asc / signal_desc; Sprint 10 should ingest ARE edges to let
   the batch flow up from upstream nodes.
4. **Batch summary.md duration analysis** — surface per-R9-call
   timing so we can tell `content` rewrite latency from `pre_post`
   rewrite latency without grepping the DeepSeek log.

See `sprint10_scope_draft.md` for the full scope discussion.
