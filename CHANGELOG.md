# Changelog

All notable changes to **skill_factory_v3** are documented here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- **Sprint 10 — skill-graph hardening** (complete, 2026-05-08):
  - `lock:content` / `lock:pre` / `lock:post` tag convention plus
    `is_locked(node, kind)` helper. Any node carrying one of these
    tags short-circuits the matching R9 rewrite **before** any
    LLM provider call. SK-SF3-META carries `lock:content` by
    default, retiring the Sprint 9 R9-translated-meta-content
    incident at the source (~21 second reflect saving on the
    meta-skill).
  - `PatchProposal.duration_ms` and a "## R9 timing" section in
    the `reflect --all` batch markdown — per-rule total / avg /
    max wall-clock for every R9 patch in the batch.
  - `sf3.schema.network_edge.NetworkEdge.updated_at` (new field;
    mirrors `created_at` on insert; bumped only on non-no-op
    `_upsert_edge` calls so it stays meaningful).
  - `sf3.storage.edge_index.EdgeIndex` SQLite-backed wrapper for
    `network_edges` (PK `edge_id`, UNIQUE source/target/kind,
    indexes on `kind`, `source_id`, `target_id`). The ARE
    pipeline reads through to it on every `run_are` so
    cross-process ARW writes are visible without a refresh
    incantation.
  - `SQLiteIndex.list_all()` — bulk reader needed by the
    Sprint 10.3 visualisation.
  - `sf3 doctor --edges` with `--top-k`, `--min-arw`, `--dot`,
    `--json`. Writes a Graphviz DOT to
    `analysis_runs/edge_graphs/edges-<ISO>.dot` (gitignored) and
    prints a top-K-by-ARW table. Node label format
    `SK-ID\nscore=X.XX\nlock:...`; edge label
    `arw=X.XX\nupdated=YYYY-MM-DD`. No `graphviz` Python
    dependency — users run `dot -Tpng` themselves.
  - Test sandboxing: new top-level `tests/conftest.py` redirects
    `SF3_EDGES_PATH` to a session-scoped tmp file so the test
    suite can no longer mutate `~/.skill_factory/edges.sqlite`.
  - End-to-end live logs and run summaries:
    `analysis_runs/{step10_1_lock_content_log,
    r9_timing_sample_summary, step10_2_edge_persistence_log,
    step10_3_doctor_edges_log, sprint10_summary,
    sprint11_scope_draft}.md`.

- **Sprint 9 — self-reflection loop** (complete, 2026-05-07):
  - `sf3.caf.are_pipeline.run_are` closed-loop ARE round with
    attention-residual-weight upserts and metaphor RVF revival.
  - R9 LLM rewrite rules (`R9_llm_rewrite_content`,
    `R9_llm_rewrite_pre_post`) env-gated by `SF3_LLM_REWRITE=1`, with
    a hard sanitise gate rejecting pre/post key drops and a
    once-per-optimize cap guarding against runaway network calls.
  - `sf3.schema.ReflectReport` + `LifecycleOrchestrator.reflect` /
    `reflect_batch` — snapshot-based rollback, `rollback_triggered` /
    `are_edges_written` / `r9_applied` / `reflect_duration_ms`
    convenience fields, shared ARE corpus snapshot across the batch.
  - `sf3 skill reflect <id>` / `sf3 skill reflect --all` with
    `--shallow|--no-are|--deep-llm|--limit|--order
     {signal,score}_{asc,desc}|--continue-on-error` flags.
  - `sf3.factory.meta_skill` + `sf3 skill register-meta` —
    self-registration of the `SK-SF3-META` meta-skill
    (`domain=meta/self`, `kind=orchestrator`, boolean-only
    `pre`/`post` by design). Verified 0.91 on the live verifier.
  - End-to-end smoke scripts and live-run logs under
    `analysis_runs/` (`reflect_smoke_28a57450.{py,_log.md}`,
    `reflect_all_first_run_summary.md`,
    `reflect_all_deep_llm_{log,weakest3_summary}.md`,
    `step4_meta_skill_log.md`, `sprint9_summary.md`,
    `sprint10_scope_draft.md`).

- `.github/dependabot.yml` — weekly batched upgrades for `pip` + `github-actions`,
  with grouped LLM / compute / dev-tooling lanes and a `pydantic` major-bump guard.
- `.github/CODEOWNERS` — automatic review-routing per `sf3/` sub-package.
- `.github/workflows/llm-smoke.yml` — opt-in real-LLM smoke
  (`workflow_dispatch` only, skips cleanly when no provider secret is set).
  Also accepts an optional `model` input that overrides the repo-level
  `DEEPSEEK_MODEL` variable for one-off experiments.
- `.github/ISSUE_TEMPLATE/{bug_report,feature_request,config}` and
  `.github/pull_request_template.md` for lightweight contribution intake.
- `analysis_runs/deepseek_v4_demo/` — end-to-end DeepSeek-V4-flash live demo:
  `demo.py` runs `/v1/models` discovery, real chat round-trip (1.8 s),
  `score()` on a relevance prompt (V4-aware `max_tokens=256` path), then
  builds + verifies + optimizes a SkillNode. Captured artefacts:
  `skill_node.json`, `demo_log.json`.
- This `CHANGELOG.md`.

### Changed
- **DeepSeek provider rewired for V4** (`sf3/llm/deepseek.py`):
  - `DEFAULT_MODEL` is now `deepseek-v4-flash` (the only chat SKUs DeepSeek
    exposes as of 2026-05 are `deepseek-v4-flash` and `deepseek-v4-pro`).
  - `DEEPSEEK_MODEL` and `DEEPSEEK_BASE_URL` env-vars are honored so users
    can swap to `deepseek-v4-pro` or a private deployment without code changes.
  - `chat()` now reads both `content` and `reasoning_content`. When V4 spends
    its full budget on reasoning we still expose the trace via a
    `[reasoning-only]` prefix instead of an empty string.
  - `embed()` tries the legacy `/v1/embeddings` endpoint first, then falls
    back silently to the SHA-256 deterministic embedding via `MockProvider`
    (DeepSeek retired their standalone embeddings endpoint with V4).
  - `score()` budget bumped from 8 → 256 tokens (V4 needs reasoning room),
    and parses the last numeric token from any returned `[reasoning-only]`
    trace as a robust fallback.

### Removed
- (none yet)

---

## [0.8.0] — 2026-05-07

> "Sprint 1-8 complete." All 16 weeks of `~/.windsurf/plans/are-os-v3-implementation-25a40c.md`
> delivered, **219 / 219 tests pass** in 6.6 s (offline), CI matrix `py3.11`/`py3.12` green
> on first run.

### Added — Sprint 1

- `sf3/schema/` Pydantic v2 single-source-of-truth (P0 / P1 / P2 SkillNode + WasteCorpusEntry).
- `validate_or_waste()` canonical gate (plan §4.3): P0 failure → WasteCorpusEntry, never raises.
- `sf3 skill new` CLI with deterministic SHA-256 stand-in for `neural_repr` (Sprint 1 placeholder).
- 71 baseline schema/CLI/storage tests.

### Added — Sprint 2

- `sf3/llm/` 7-provider abstraction: DeepSeek (default) / Ollama / OpenAI / Anthropic / GLM / Qwen / Mock.
- `registry.py` auto-fallback chain `deepseek → ollama → mock`.
- `sf3/storage/`: LocalFS + fnOS + SMB + `NASRouter` (3-tier degrade) + `SQLiteIndex` (FTS5).
- `sf3/harvester/`: arxiv online + offline-fixture client, LLM relevance filter, paper-to-skill pipeline.
- 4 phase-0 papers (`neuro_symbolic` / `llm_program_synth` / `skill_graph` / `subgraph_collision`).

### Added — Sprint 3

- Async `factory.generate()` neuro-symbolic generator (`< 500 ms` latency target).
- `LifecycleOrchestrator` (`generate` / `check` / `optimize` / `verify`) wiring.
- `LLMSynthesizer` wrapper around `papers/llm_program_synth`.
- `skill_graph_build()` PageRank centrality.

### Added — Sprint 4

- `sf3/caf/` 4-layer async pipeline (`Layer1Sparse` / `Layer2Gate` / `Layer3Router` /
  `Layer4Curriculum`) with true `asyncio.gather` parallelism.
- 7 CAF papers (`dca` / `mudd_former` / `deepseek_mhc` / `mosa` / `seer_attention` /
  `sparge_attn` / `spc_net`).

### Added — Sprint 5

- `sf3/rvf/` 3-type extractor (structural / contrastive / metaphor) with `tenacity` retry +
  waste-pool degrade pathway.
- 5 RVF papers (`memory_self_regen` / `mesu_replay` / `lq_neg_partition` / `condns` /
  `sliding_attn_kg`).

### Added — Sprint 6

- `sf3/collision/` sharded engine + ASG-SI Auditor + DEAN expirer + unlearn-then-learn
  surgical rewrite.
- 4 collision/ELL papers (`surgical_rewrite` / `asg_si` / `dean` / `ell`).

### Added — Sprint 7

- `ShardManager` dynamic split (>1.5 MB) + `storage_index.json` audit-trail.
- `scripts/migrate_legacy_nodes.py` one-shot importer from legacy `node_manager.py` JSON.

### Added — Sprint 8

- `sf3/orchestrator/` DAG + topological sort + `build_default_dag` (harvest → gen → caf →
  rvf → collide → metrics → nas).
- 14 metrics matching plan §11; `sf3 doctor --go-no-go` reports pass / fail per metric.
- `scripts/cron_metrics.sh` daily 00:00 hook.

### Added — Sprint 3+ (post-plan v3.2 enhancement)

- `sf3/factory/content_optimizer.py` — hill-climbing 6-rule optimizer with the
  *never-regress* invariant from plan §6.5.1.
- `sf3 skill opt --deep` / `sf3 skill verify` real implementations replacing the
  Sprint 1 stubs.

### Added — Real-world demo

- `analysis_runs/analyze_figma_to_flutter.py` — ingest a 192-line Windsurf workflow into
  a SkillNode and print a 14-metric report (~5 ms end-to-end).
- `analysis_runs/optimize_figma_to_flutter_v2.py` — 4-layer optimization pipeline
  (AI rewrite → ContentOptimizer → reverify → emit v2 markdown), `validation_score` 0.82 → 0.91.
- `analysis_runs/split_figma_to_flutter.py` — split into 4 atomic SkillNodes + 4 chained
  workflow files in ~6 ms; reveals that v3's collision engine currently lacks a *chain*
  classification (Sprint 9 candidate).
- `analysis_runs/deploy/deploy.sh` — reversible 3-mode deploy (`monolithic` / `atomic` /
  `rollback`) into a target git repo, with dirty-tree guard + timestamped backups.

### Added — CI / packaging

- `.github/workflows/test.yml` — matrix `ubuntu-latest × py{3.11,3.12}` running `ruff` +
  `pytest -q`. First run: 27 s (3.12) / 31 s (3.11), all green.
- `LICENSE` (Apache-2.0) + GitHub repo topics
  (`skill-factory` `agi` `neuro-symbolic` `pydantic` `python` `llm`).

### Fixed

- `sf3/cli/nas.py:104` — chain `raise typer.Exit(1) from exc` (B904).
- `sf3/papers/sliding_attn_kg.py:27` — `zip(..., strict=False)` (B905).
- `sf3/schema/__init__.py:91` — replace `Union[X, Y]` with `X | Y` (UP007).
- `tests/unit/storage/test_storage.py:164` — drop unused `sm` (F841).
- `pyproject.toml [project.urls]` — placeholders → real `KingOfZhao/skill_factory_v3`.

### Tests

- 219 / 219 passing in **6.6 s** on local; 27-31 s in CI.
- Fully offline: `MockProvider` for LLM, fixture XML for arxiv. Real providers are
  opt-in via `.github/workflows/llm-smoke.yml` (added in *Unreleased*).

[Unreleased]: https://github.com/KingOfZhao/skill_factory_v3/compare/v0.8.0...HEAD
[0.8.0]: https://github.com/KingOfZhao/skill_factory_v3/releases/tag/v0.8.0
