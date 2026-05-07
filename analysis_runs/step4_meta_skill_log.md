# Sprint 9 Step 4 — `SK-SF3-META` self-registration + first reflect

**Date**: 2026-05-07
**Pre-run backup**:
  `~/.skill_factory/index.sqlite.preStep4.bak`
  `~/.skill_factory/shards.preStep4.bak/`

## Meta-skill spec (locked by the user)

```
id:      SK-SF3-META
domain:  meta/self               (declared via tags: domain:meta/self)
kind:    orchestrator            (declared via tags: kind:orchestrator)

pre  (all booleans, path/version free by design):
  skill_index_initialized
  sqlite_accessible
  at_least_one_skill_registered

post (same design — booleans only):
  lifecycle_complete
  validation_score_monotone
  no_score_regression
  are_edges_written

content (5-sentence Chinese narrative, frozen in sf3.factory.meta_skill.META_CONTENT):
  "sf3 是一个自生长的 Skill 工厂。它接收自然语言描述的意图，
   通过 generate → validate → optimize → reflect 闭环，
   产出可验证、可组合、可碰撞的 SkillNode，
   并通过 ARE 在节点之间建立注意力加权的认知边，
   使整个网络随使用持续收敛而非退化。"
```

Because SkillNode's schema has no top-level `domain` / `kind` fields
(`extra=forbid`), both are encoded in `tags` as `domain:meta/self` /
`kind:orchestrator`. This matches the existing tag convention
(e.g. the V3 family's `figma`, `flutter`, `atom`) and keeps the meta
skill walkable by the same CLI/SQLite queries.

## Registration output

```
$ sf3 skill register-meta
[✓] registered SK-SF3-META
 validation_score : 0.9100
 conflict_free    : True
 pre  keys        : at_least_one_skill_registered, skill_index_initialized, sqlite_accessible
 post keys        : are_edges_written, lifecycle_complete, no_score_regression, validation_score_monotone
 tags             : domain:meta/self, kind:orchestrator, meta, orchestrator, self, sf3, sprint9, v3-2026-05
```

Score budget reminder: with 0 `pre`/`post` key overlap the verifier
assigns `base=0.85` and the SHA-256 nudge contributes the rest. The
0.91 landing matches the prediction (`0.6*0.85 + 0.4*nudge ≈ 0.51 +
0.38-0.40 = 0.89-0.91`).

## First reflect (deep-llm + ARE) output

```
$ sf3 skill reflect SK-SF3-META --deep-llm
real    0m37.082s    ← well under the 50-70s budget
[✓] reflected SK-SF3-META
 mode           : deep-llm + are
 score          : 0.9100 → 0.9100  (Δ +0.0000)
 optimize iters : 4
 optimize patches: 5
   · R4_dedupe_keywords               field=trigger_keywords       Δ=+0.0000
   · R2_add_quantitative_hint         field=content                Δ=+0.0000
   · R8_audit_evidence_backfill       field=audit_evidence         Δ=+0.0000
   · R9_llm_rewrite_content           field=content                Δ=+0.0000
   · R2_add_quantitative_hint         field=content                Δ=+0.0000
 ARE            : layer1=8 layer2=8 layer3=8 layer4=8  edges +7/~0
```

Post-conditions (per spec) empirically satisfied this round:

| invariant | result |
|---|---|
| lifecycle_complete     | ✓ (verify → optimize → ARE → reverify all executed) |
| validation_score_monotone | ✓ (0.9100 → 0.9100, no dip) |
| no_score_regression    | ✓ (rollback NOT triggered) |
| are_edges_written      | ✓ (7 new `depends_on` edges in the edge store) |

## ARE network placement

Two edges touch the meta skill in the current in-process edge store:

```
SK-FIGMA-FLUTTER-V3-MONO ──▶ SK-SF3-META           arw=0.9375
SK-SF3-META              ──▶ SK-FIGMA-FLUTTER-V3-ASSET  arw=0.8125
```

SK-SF3-META thus sits near the top of the signal-weight ranking
(`signal_weight=0.9`, second only to MONO's 1.0). This is the
expected placement for a meta-skill: downstream from the most
heavily-trafficked atomic node, upstream of the domain atoms.

## Caveat — R9 translated the content to English

Applied patch `R9_llm_rewrite_content` replaced the Chinese narrative
with its English paraphrase (+342 chars). Semantic content is
preserved (self-growing factory, generate→validate→optimize→reflect
loop, verifiable/composable/collidable SkillNode, ARE-weighted
cognitive edges, convergence-not-degradation) and an R2 quantitative
integration-note was appended, but the user's original Chinese prose
is no longer in SQLite.

Options for handling this (decision pending with the user):

  * **Accept** — English is arguably better for downstream LLM
    consumers; the canonical Chinese text is still frozen in
    `sf3.factory.meta_skill.META_CONTENT`.
  * **Revert** — `sf3 skill register-meta --force` rewrites the row
    with the Chinese META_CONTENT. If we want future reflects to
    leave the content alone, add a tag like `pin:content` and teach
    R9 to skip nodes carrying that tag.

The CLI `register-meta --force` path is unit-tested, so either
decision is a one-liner.

## Reproduction

```bash
# one-shot registration (errors if already registered):
sf3 skill register-meta

# re-register from canonical META_CONTENT, wiping reflect mutations:
sf3 skill register-meta --force

# first reflect (DeepSeek provider required for --deep-llm):
source ~/.skill_factory/deepseek.env
export SF3_LLM_PROVIDER=deepseek
sf3 skill reflect SK-SF3-META --deep-llm
```

## Verification status at commit time

  ruff check sf3 tests       → All checks passed!
  pytest -q                  → 294 passed in 6.66s   (+12 new meta-skill tests)
  live registration          → 0.91 score, 0 conflicts
  live first reflect         → 37s, rollback 0, ARE +7 edges
