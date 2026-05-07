#!/usr/bin/env bash
# scripts/_initial_commits.sh — One-time helper to lay down the initial
# commit history for skill_factory_v3 in ~10 logical chunks.
#
# Re-running this is safe ONLY on a fresh repo (post `git init`, no commits).

set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."

CO="Co-Authored-By: Cascade <noreply@codeium.com>"

# 1. bootstrap
git add .gitignore LICENSE README.md pyproject.toml
git commit -q -m "chore: bootstrap project skeleton

- pyproject.toml with [dev] / [llm] / [compute] / [nas] extras
- README with badges + 8-sprint roadmap + 20-paper table + demo
- Apache-2.0 LICENSE
- .gitignore for python/uv/.venv/cache/db/secrets

$CO"

# 2. schema (Sprint 1)
git add sf3/__init__.py sf3/schema/
git commit -q -m "feat(schema): Pydantic v2 SkillNode + WasteCorpusEntry (Sprint 1)

- 11 P0 fields, 10 P1, 10 P2 (plan §4.2)
- validate_or_waste: P0 failure -> WasteCorpusEntry, never raises
- neural_repr 384..768 dims (plan §4.2.1 elasticity remediation)
- SymbolicLogic with P0 minimum + P1 async backfill

$CO"

# 3. LLM
git add sf3/llm/
git commit -q -m "feat(llm): 7-provider abstraction with auto-fallback (Sprint 2)

- Providers: deepseek (default) / ollama / openai / anthropic / glm / qwen / mock
- registry.py auto-fallback: deepseek -> ollama -> mock
- MockProvider: deterministic SHA-256 derived for offline tests
- 5 LLM prompt templates under sf3/llm/prompts/

$CO"

# 4. storage
git add sf3/storage/
git commit -q -m "feat(storage): NASRouter 3-tier + SQLiteIndex + ShardManager (Sprint 2/7)

- LocalFSBackend / FnosBackend / SMBBackend
- NASRouter: fnos primary -> smb fallback -> local buffer with replay
- SQLiteIndex: FTS5 + skill/waste tables
- ShardManager <1MB per shard + Sprint 7 dynamic split (>1.5MB) +
  storage_index.json audit trail

$CO"

# 5. harvester (Sprint 2)
git add sf3/harvester/
git commit -q -m "feat(harvester): arxiv + LLM scoring + paper-to-skill (Sprint 2)

- ArxivClient online + offline fixture
- RelevanceFilter via LLM scores
- paper_to_skill: ArxivCandidate -> SkillNode P0 (LLM + fallback)
- HarvestScheduler: fetch -> filter -> convert -> validate -> index

$CO"

# 6. papers (20)
git add sf3/papers/
git commit -q -m "feat(papers): 20 algorithm implementations + smoke registry (Sprint 2-6)

Phase-0 (4):  neuro_symbolic / llm_program_synth / skill_graph / subgraph_collision
CAF (7):      dca / mudd_former / deepseek_mhc / mosa / seer_attention / sparge_attn / spc_net
RVF (5):      memory_self_regen / mesu_replay / lq_neg_partition / condns / sliding_attn_kg
Collision (4): surgical_rewrite / asg_si / dean / ell

Each module: 1) implements the paper or its plan-§7.4 fallback,
2) register_paper(...) on import, 3) smoke_test() asserted by the test suite.

$CO"

# 7. factory (Sprint 3 + post-plan ContentOptimizer)
git add sf3/factory/
git commit -q -m "feat(factory): generate + lifecycle + ContentOptimizer (Sprint 3 + 3+)

- factory.generate (async): plan §6.5.1 neuro-symbolic, <500ms latency
- LifecycleOrchestrator: generate / check / optimize / verify
- LLMSynthesizer wrapper around papers/llm_program_synth
- skill_graph_build (PageRank centrality)
- bridge_to_legacy_meta hook
- ContentOptimizer (post-plan v3.2 enhancement): 6 lint rules with
  hill-climbing + never-regress invariant

$CO"

# 8. ARE engine + lifelong + attention (Sprint 4-6, 8)
git add sf3/caf/ sf3/rvf/ sf3/collision/ sf3/attention/ sf3/lifelong/
git commit -q -m "feat(are-engine): CAF + RVF + Collision + Attention + Lifelong (Sprint 4-6,8)

- caf/ (Sprint 4): 4-layer async pipeline (Layer1Sparse/Layer2Gate/
  Layer3Router/Layer4Curriculum) with asyncio.gather true parallelism
- rvf/ (Sprint 5): 3-type extractor (structural/contrastive/metaphor) +
  tenacity retry + waste-pool degrade
- collision/ (Sprint 6): sharded engine + Auditor + DEAN expirer +
  unlearn-then-learn surgical rewrite
- attention/: multiway / cross / mhc-constraint primitives
- lifelong/: ELL controller (RL-style threshold tuning)

$CO"

# 9. orchestrator (Sprint 8)
git add sf3/orchestrator/
git commit -q -m "feat(orchestrator): DAG + 14 metrics + Go/No-Go (Sprint 8)

- DAGNode + topological sort + build_default_dag (harvest -> gen -> caf
  -> rvf -> collide -> metrics -> nas)
- 14 metrics matching plan §11 thresholds
- compute_metrics() with overrides for tests/cron
- run_full_pipeline async + persistence to metrics.json

$CO"

# 10. CLI (8 subcommands)
git add sf3/cli/
git commit -q -m "feat(cli): typer app with 8 subcommands

- skill new / check / opt --deep / verify (Sprint 1 + Sprint 3+ enhanced)
- paper harvest / verify / list (Sprint 2)
- caf, rvf, collide stubs that wire to ARE engine
- nas push/pull/status/test (Sprint 2/7)
- doctor --llm / --nas / --rvf / --go-no-go (Sprint 1 + Sprint 8)
- status overview
- Apple-HIG colored output via rich, three-band errors

$CO"

# 11. scripts + tests + analysis_runs
git add scripts/ tests/
git commit -q -m "feat(scripts) + test: 219 unit tests (Sprint 1-8 + post-plan)

scripts/:
- verify_paper.py / verify_phase0_papers.sh (plan §7.4)
- migrate_legacy_nodes.py (one-shot legacy -> v3 SkillNode + ShardManager)
- cron_metrics.sh (daily 00:00 doctor --go-no-go + email-alert hook)
- _initial_commits.sh (this repo's bootstrap helper)

tests/:
- 219 unit tests covering Sprint 1-8 + ContentOptimizer + CLI real impl
- All tests run fully offline (mock LLM + offline arxiv fixtures)
- 6.6 s green run on M-series macbook

$CO"

# 12. analysis_runs demo
git add analysis_runs/
git commit -q -m "docs(analysis_runs): real-world figma-to-flutter ingest + optimize + split demo

- analyze_figma_to_flutter.py: ingest 192-line Windsurf workflow ->
  SkillNode + 14-metric report (~5 ms)
- optimize_figma_to_flutter_v2.py: 4-layer optimization
  (AI rewrite + ContentOptimizer + reverify + emit v2 .md), score 0.82 -> 0.91
- split_figma_to_flutter.py: split into 4 atomic SkillNodes + 4 chained
  workflow .md files (~6 ms total)
- deploy/deploy.sh: reversible deploy back to qingfenggame project
  (3 modes: monolithic / atomic / rollback, with git-dirty guard + backup)
- Reports: figma_to_flutter_analysis_report.md / optimization_report.md /
  split_report.md + raw JSON for every step

$CO"

echo ""
echo "═══ commits ═══"
git log --oneline
echo ""
echo "═══ stats ═══"
git log --shortstat | tail -50
