# Step 12.1 + 12.4 — arxiv cleanup + mission reset (close log)

This is **Step 1 + Step 4** of the Sprint-12 strategic refactor,
delivered together because both are documentation-layer changes
(the user explicitly said "step 1 + 4 都是文档层面的, 一起做会更连贯").

## Step 1 — arxiv ID cleanup + paper module reword

### Policy locked

The `sf3.papers` registry now distinguishes two module classes:

* **Real, verified arxiv paper** — module carries `arxiv_id` on its
  `PaperEntry`. Currently exactly two:
  * `dca` — DeepCrossAttention (ICML 2025, **`2502.06785`**)
  * `mudd_former` — MUDDFormer (ICML 2025, `2502.12082`)
* **Inspired-by** — `arxiv_id=None`. Module title is a **descriptive
  function name** (e.g. "节点时效评分模块", "Top-k 稀疏路由器"); the
  module docstring carries a `参考思路:` note pointing at the source
  inspiration without claiming a 1:1 reproduction.

### Registry refactor (`sf3/papers/_registry.py`)

`PaperEntry` now keys on `module_id` (canonical snake_case file name)
instead of `arxiv_id`. New shape:

```python
@dataclass
class PaperEntry:
    module_id: str                  # CANONICAL key, e.g. "dca", "dean"
    title: str                      # what the code DOES (not a paper title)
    cls_name: str
    module: str
    arxiv_id: str | None = None     # only set for verified-real papers
    venue: str = ""                 # only set alongside a real arxiv_id
    reference_note: str = ""        # 自由 "参考思路来自 X" 备注
    smoke_test: Callable | None = None
    tags: tuple[str, ...] = field(default_factory=tuple)
```

`PAPER_REGISTRY` is keyed by `module_id`. `register_paper(entry)` and
`get_paper(module_id)` updated accordingly.

### Per-module changes (20 modules total)

#### Verified-real (2 modules)

* `sf3/papers/dca.py`
  * arxiv_id: `2502.03281` ❌ → `2502.06785` ✓ (corrected per user)
  * title: "DeepCrossAttention" → "动态权重筛选器 (rank-ratio gated softmax)"
  * docstring: lists arxiv:2502.06785 + clarifies only the ranked-weight
    threshold is borrowed, not the full cross-layer attention machinery
* `sf3/papers/mudd_former.py`
  * arxiv_id: `2502.12082` ✓ kept (real paper)
  * title: "MUDDFormer" → "多通道衰减权重路由器 (MUDDFormer placeholder)"
  * reference_note: rewritten to honestly say current code is a
    diminishing-weight stand-in, not a full paper reproduction

#### Inspired-by (18 modules)

For each: drop `arxiv_id`, drop `venue`, replace `title` with a
function-describing string, replace docstring header with a
"what the code does + 参考思路" pattern.

| module_id | new title |
|---|---|
| `neuro_symbolic` | 符号逻辑因果完整性校验器 |
| `llm_program_synth` | LLM 程序合成 4 步循环 (plan/synthesize/verify/repair) |
| `skill_graph` | SkillGraph PageRank 中心度计算 |
| `subgraph_collision` | 子图碰撞检测器 (Jaccard 重叠 + 冲突阈值决策) |
| `deepseek_mhc` | Sinkhorn 双随机归一化器 |
| `mosa` | Top-k 稀疏路由器 |
| `seer_attention` | 阈值过滤门控 |
| `sparge_attn` | 通道轮询稀疏路由器 |
| `spc_net` | 间隔课程回忆调度器 |
| `memory_self_regen` | 记忆嵌入再生成器 |
| `mesu_replay` | 回放缓冲区 (RVF fragment 队列采样) |
| `lq_neg_partition` | 对比学习负样本自适应分区器 |
| `condns` | 难度感知对比课程分层器 |
| `sliding_attn_kg` | 短窗口注意力知识图索引 |
| `surgical_rewrite` | 外科式碰撞回路重写器 |
| `asg_si` | 审计证据生成器 (P1 backfill) |
| `dean` | 节点时效评分模块 |
| `ell` | 终身学习 CAF 阈值调节器 (信号 EMA) |

### Bonus catches

* `sf3/schema/audit.py` had a "Source paper: ASG-SI 2025" claim —
  rewritten to honestly say "Schema designed for the audit trail
  produced by `papers/asg_si`, not a 1:1 ASG-SI port".
* `sf3/papers/__init__.py` had "20 papers, 1:1 implementation" header
  — replaced with the inspired-by / real-paper policy explanation.

### Test fixtures (`sf3/harvester/arxiv_client.py`)

`_FIXTURE_PAPERS` had 4 fabricated IDs (`2509.12345`, `2510.06789`,
`2511.02468`, `2511.13579`) that looked like real arxiv IDs but were
plan-§7.4 fixtures. Replaced with **obvious-test** IDs:

```
9999.00001 — neuro-symbolic stand-in
9999.00002 — LLM program-synth stand-in
9999.00003 — skill-graph stand-in
9999.00004 — subgraph-collision stand-in
```

Each entry carries an inline `# TEST FIXTURE — NOT A REAL PAPER`
marker, plus a section banner at the top of the list saying the
same. Titles got a `[fixture]` prefix.

### Test churn

4 test files needed re-parametrizing now that the registry is keyed
by `module_id` not `arxiv_id`:

* `tests/unit/papers/test_phase0_papers.py` — parametrize switched
  to `module_id`; new assertion that phase-0 modules have
  `arxiv_id is None`
* `tests/unit/papers/test_caf_papers.py` — parametrize switched;
  **new** invariant test `test_caf_verified_papers_have_real_arxiv`
  asserting DCA = `2502.06785` AND mudd_former = `2502.12082` AND
  the other 5 CAF modules are inspired-by
* `tests/unit/collision/test_collision.py` — `(module, arxiv_id)`
  collapsed to single `module_id`; assertion that all 4 are
  inspired-by
* `tests/unit/rvf/test_rvf.py` — same collapse pattern
* `tests/unit/harvester/test_harvester.py` — fixture-ID assertion
  updated to `9999.0000X` form + `assert all(i.startswith("9999.")
  for i in ids)` invariant

## Step 4 — README mission reset + USAGE.md

### `README.md` rewrite

Top of file replaced with the user's mission statement
("认知节点网络的构建与演化引擎"). Specifically:

* Drop the old abstract claiming "Implements 20 algorithms 1-to-1
  from recent NeurIPS / ICML / arxiv papers"
* Add a "What this is" section listing the three problems
  (碎片化 / 质量退化 / 边界僵化) and their resolution paths
* Drop the "Implemented papers (20 / 20)" arxiv table entirely
* Replace it with a short "Algorithm modules" section explaining
  the new real-paper / inspired-by registry policy
* Update Sprint roadmap: extend through Sprint 11 (closed) +
  Sprint 12 (in progress); drop the misleading "16 weeks of plan"
  framing
* Update Stats snapshot: 219/219 → 373/373 (now 374/374), add
  honest "20 modules (2 real-arxiv + 18 inspired-by)" row
* Drop the `papers-20%E2%9C%93` badge; add a `tests-373%20passing`
  badge instead

### `docs/USAGE.md` (new, one-page)

Answers the user's three required questions:

1. **谁在什么情况下用它?** — single-user accumulating operable
   skills across multiple unrelated domains; 4 trigger scenarios
   listed; explicit "不适合" cases listed too
2. **用了之后得到什么?** — 3 concrete deliverables:
   structured callable skills, automatic quality grading via ARE,
   cross-domain emergence prompts via the collision engine
3. **怎么判断它有没有帮上忙?** — 4 observable signals:
   call rate ≥ 1/week/node, monotonically rising
   avg_validation_score, emergence acceptance ≥ 30%, plus the
   subjective-but-decisive "first reflex is sf3 not Google" test
4. Plus a worked example loop (7 commands, ~2× / week)

## Verification

```
pytest -q          → 374 passed in ~7.3 s   (was 373; +1 invariant test)
ruff check sf3 tests → All checks passed!
```

Live registry inspection (`/tmp/list_papers.py`):

```
20 modules registered

module_id               arxiv_id    title
------------------------------------------------------------------------------------------
asg_si                  -           审计证据生成器 (P1 backfill)
condns                  -           难度感知对比课程分层器
dca                     2502.06785  动态权重筛选器 (rank-ratio gated softmax)
dean                    -           节点时效评分模块
deepseek_mhc            -           Sinkhorn 双随机归一化器
ell                     -           终身学习 CAF 阈值调节器 (信号 EMA)
llm_program_synth       -           LLM 程序合成 4 步循环 (plan/synthesize/verify/repair)
lq_neg_partition        -           对比学习负样本自适应分区器
memory_self_regen       -           记忆嵌入再生成器
mesu_replay             -           回放缓冲区 (RVF fragment 队列采样)
mosa                    -           Top-k 稀疏路由器
mudd_former             2502.12082  多通道衰减权重路由器 (MUDDFormer placeholder)
neuro_symbolic          -           符号逻辑因果完整性校验器
seer_attention          -           阈值过滤门控
skill_graph             -           SkillGraph PageRank 中心度计算
sliding_attn_kg         -           短窗口注意力知识图索引
sparge_attn             -           通道轮询稀疏路由器
spc_net                 -           间隔课程回忆调度器
subgraph_collision      -           子图碰撞检测器 (Jaccard 重叠 + 冲突阈值决策)
surgical_rewrite        -           外科式碰撞回路重写器
```

Two-and-only-two carry an `arxiv_id`. ✓

Spot-check for leftover fake IDs in `sf3/` + `tests/` + `README.md`:

```
$ rg -n '2502\.03281|2509\.12345|2510\.06789|2511\.02468|2511\.13579|
        2509\.04321|2503\.00078|2510\.00231|2509\.10987|2511\.00099|
        2502\.07811|2503\.05544|2602\.00012|2602\.04567|2510\.04321|
        2503\.11203|2509\.07654|2602\.09988|2511\.07700' sf3 tests README.md
(no matches — every fake ID has been removed)
```

## What's still open (Step 12 remaining)

* **Step 12.2** — split `SkillNode` into 3 physical tables (locked
  in `analysis_runs/step12_2_predecisions.md`)
* **Step 12.3** — end-to-end integration test (NL → generate →
  validate → optimize → reflect → SQLite, score ≥ 0.85)
* **Step 12.5** — collapse CAF 4-layer (+ are_pipeline + pipeline +
  weight_formula) to a single `WeightedFilter`

The user instructed step 12.1 + 12.4 to land first; step 12.2 will
start when this commit is approved.
