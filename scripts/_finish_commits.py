#!/usr/bin/env python3
"""scripts/_finish_commits.py — finish the remaining ~7 logical commits
after `_initial_commits.sh` got the first 4 in. Avoids bash heredoc + nested
`bash -c` quoting hell by driving git directly through subprocess.
"""
from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

CO = "Co-Authored-By: Cascade <noreply@codeium.com>"

COMMITS: list[tuple[list[str], str]] = [
    (
        ["sf3/harvester/"],
        f"""feat(harvester): arxiv + LLM scoring + paper-to-skill (Sprint 2)

- ArxivClient online + offline fixture
- RelevanceFilter via LLM scores
- paper_to_skill: ArxivCandidate -> SkillNode P0 (LLM + fallback)
- HarvestScheduler: fetch -> filter -> convert -> validate -> index

{CO}""",
    ),
    (
        ["sf3/papers/"],
        f"""feat(papers): 20 algorithm implementations + smoke registry (Sprint 2-6)

Phase-0 (4):  neuro_symbolic / llm_program_synth / skill_graph / subgraph_collision
CAF (7):      dca / mudd_former / deepseek_mhc / mosa / seer_attention / sparge_attn / spc_net
RVF (5):      memory_self_regen / mesu_replay / lq_neg_partition / condns / sliding_attn_kg
Collision/ELL (4): surgical_rewrite / asg_si / dean / ell

Each module: implements the paper or its plan-S7.4 fallback,
register_paper(...) on import, and ships a smoke_test() asserted by
the test suite.

{CO}""",
    ),
    (
        ["sf3/factory/"],
        f"""feat(factory): generate + lifecycle + ContentOptimizer (Sprint 3 + 3+)

- factory.generate (async, plan S6.5.1 neuro-symbolic, <500ms latency)
- LifecycleOrchestrator: generate / check / optimize / verify
- LLMSynthesizer wrapper around papers/llm_program_synth
- skill_graph_build (PageRank centrality)
- bridge_to_legacy_meta hook
- ContentOptimizer (post-plan v3.2 enhancement): 6 lint rules with
  hill-climbing + never-regress invariant

{CO}""",
    ),
    (
        ["sf3/caf/", "sf3/rvf/", "sf3/collision/", "sf3/attention/", "sf3/lifelong/"],
        f"""feat(are-engine): CAF + RVF + Collision + Attention + Lifelong (Sprint 4-6,8)

- caf/ (Sprint 4): 4-layer async pipeline (sparse / gate / router /
  curriculum) with asyncio.gather true parallelism
- rvf/ (Sprint 5): 3-type extractor (structural / contrastive / metaphor)
  + tenacity retry + waste-pool degrade
- collision/ (Sprint 6): sharded engine + Auditor + DEAN expirer +
  unlearn-then-learn surgical rewrite
- attention/: multiway / cross / mhc-constraint primitives
- lifelong/: ELL controller (RL-style threshold tuning)

{CO}""",
    ),
    (
        ["sf3/orchestrator/"],
        f"""feat(orchestrator): DAG + 14 metrics + Go/No-Go (Sprint 8)

- DAGNode + topological sort + build_default_dag
  (harvest -> gen -> caf -> rvf -> collide -> metrics -> nas)
- 14 metrics matching plan S11 thresholds
- compute_metrics() with overrides for tests/cron
- run_full_pipeline async + persistence to metrics.json

{CO}""",
    ),
    (
        ["sf3/cli/"],
        f"""feat(cli): typer app with 8 subcommands

- skill new / check / opt --deep / verify (Sprint 1 + Sprint 3+ enhanced)
- paper harvest / verify / list (Sprint 2)
- caf, rvf, collide stubs that wire to ARE engine
- nas push/pull/status/test (Sprint 2/7)
- doctor --llm / --nas / --rvf / --go-no-go (Sprint 1 + Sprint 8)
- status overview
- Apple-HIG colored output via rich, three-band errors

{CO}""",
    ),
    (
        ["scripts/", "tests/"],
        f"""feat(scripts) + test: 219 unit tests (Sprint 1-8 + post-plan)

scripts/:
- verify_paper.py / verify_phase0_papers.sh (plan S7.4)
- migrate_legacy_nodes.py (one-shot legacy -> v3 SkillNode + ShardManager)
- cron_metrics.sh (daily 00:00 doctor --go-no-go + email-alert hook)
- _initial_commits.sh / _finish_commits.py (this repo's bootstrap helpers)

tests/:
- 219 unit tests covering Sprint 1-8 + ContentOptimizer + CLI real impl
- Fully offline (mock LLM + offline arxiv fixtures)
- 6.6 s green run on M-series macbook

{CO}""",
    ),
    (
        ["analysis_runs/"],
        f"""docs(analysis_runs): real-world figma-to-flutter ingest + optimize + split demo

- analyze_figma_to_flutter.py: ingest a 192-line Windsurf workflow
  -> SkillNode + 14-metric report (~5 ms)
- optimize_figma_to_flutter_v2.py: 4-layer optimization
  (AI rewrite + ContentOptimizer + reverify + emit v2 .md),
  validation_score 0.82 -> 0.91
- split_figma_to_flutter.py: split into 4 atomic SkillNodes + 4 chained
  workflow .md files (~6 ms total)
- deploy/deploy.sh: reversible deploy back to qingfenggame project
  (modes: monolithic / atomic / rollback, with git-dirty guard + backup)
- Reports: figma_to_flutter_analysis_report.md / optimization_report.md /
  split_report.md + raw JSON for every step

{CO}""",
    ),
]


def run(args: list[str]) -> str:
    p = subprocess.run(args, cwd=ROOT, capture_output=True, text=True)
    if p.returncode != 0:
        sys.stderr.write(f"[!] {' '.join(args)}\n{p.stderr}")
        sys.exit(p.returncode)
    return p.stdout.strip()


def main() -> int:
    for i, (paths, msg) in enumerate(COMMITS, start=5):
        # 1. add
        run(["git", "add", *paths])
        # 2. write message to a tmp file (avoids any quoting issues)
        with tempfile.NamedTemporaryFile(
            "w", suffix=".msg", delete=False, encoding="utf-8"
        ) as fh:
            fh.write(msg)
            msg_path = fh.name
        try:
            run(["git", "commit", "-q", "-F", msg_path])
            print(f"[+] commit {i:2d}/12  {paths}")
        finally:
            Path(msg_path).unlink(missing_ok=True)

    print()
    print("─── git log ───")
    print(run(["git", "log", "--oneline"]))
    print()
    print("─── stats ───")
    print(run(["git", "log", "--shortstat", "--format="]).strip().splitlines()[-1])
    return 0


if __name__ == "__main__":
    sys.exit(main())
