# Changelog

All notable changes to **skill_factory_v3** are documented here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added
- `.github/dependabot.yml` — weekly batched upgrades for `pip` + `github-actions`,
  with grouped LLM / compute / dev-tooling lanes and a `pydantic` major-bump guard.
- `.github/CODEOWNERS` — automatic review-routing per `sf3/` sub-package.
- `.github/workflows/llm-smoke.yml` — opt-in real-LLM smoke
  (`workflow_dispatch` only, skips cleanly when no provider secret is set).
- `.github/ISSUE_TEMPLATE/{bug_report,feature_request,config}` and
  `.github/pull_request_template.md` for lightweight contribution intake.
- This `CHANGELOG.md`.

### Changed
- (none yet)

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
