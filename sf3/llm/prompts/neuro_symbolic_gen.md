# Prompt: neuro_symbolic_gen

> Used by `factory.neuro_symbolic_gen.generate` (Sprint 3, plan §6.5.1) to
> validate the causality of a skill spec via the neuro-symbolic verifier
> (`papers/neuro_symbolic.py`).

## Input variables

- `{skill_spec}` — JSON object produced by `extract_skill_spec`.

## Instruction

You are a Neuro-Symbolic verifier. Read the skill spec below and judge the
causal integrity of `pre` → `post`. Output exactly this JSON:

```json
{
  "score": <float in [0,1]>,
  "conflict_free": <true | false>,
  "log": "<≤200 chars rationale>"
}
```

Rules:
1. `score` is the causal-integrity confidence (0=incoherent, 1=watertight).
2. `conflict_free` MUST be true iff there is no contradiction between any
   pair of (pre, post) keys.
3. `log` records reasoning briefly. Do NOT exceed 200 characters.
4. Output JSON only — no markdown, no commentary.

## Skill spec

```json
{skill_spec}
```
