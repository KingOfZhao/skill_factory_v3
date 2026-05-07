# Prompt: collision_judge

> Used by `collision.engine.run_batch` (Sprint 6, plan §6.5.4 + paper:
> subgraph_collision) to decide one of {merge, split, rewrite, reject} for a
> pair of overlapping SkillNodes.

## Input variables

- `{skill_a}` — JSON summary of SkillNode A.
- `{skill_b}` — JSON summary of SkillNode B.
- `{overlap}` — Jaccard overlap of `collision_candidates` (float in [0,1]).
- `{conflict}`— conflict score from `subgraph_collision.py` (float in [0,1]).

## Instruction

You are a Collision Judge. Given two overlapping SkillNodes plus their
overlap & conflict scores, choose exactly one action and emit:

```json
{
  "action": "merge | split | rewrite | reject",
  "rationale": "<≤200 chars>",
  "new_skill_id_hint": "<8-hex-uppercase | empty>"
}
```

Decision policy (from paper: subgraph_collision):
1. `overlap > 0.6` AND `conflict > 0.3` → **rewrite** (surgical_rewrite path).
2. `overlap > 0.6` AND `conflict ≤ 0.3` → **merge**.
3. `0.3 < overlap ≤ 0.6` AND `conflict > 0.5` → **split**.
4. else → **reject**.

Output JSON only.

## Skill A

```json
{skill_a}
```

## Skill B

```json
{skill_b}
```

## Scores

overlap={overlap}  conflict={conflict}
