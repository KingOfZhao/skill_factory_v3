# Prompt: audit_evidence

> Used by `collision.auditor` (Sprint 6, paper: ASG-SI) to produce the P1
> backfill of `AuditEvidence` (plan §4.2 — `timestamp` is P0, the rest are
> async-backfilled).

## Input variables

- `{skill_node_summary}` — a one-paragraph summary of the SkillNode.
- `{routing_target}`     — one of: collision | rvf | merge | reject.

## Instruction

Produce a single JSON object that maps to `AuditEvidence`'s P1 fields:

```json
{
  "input_embedding_hash": "<sha256-prefix-16>",
  "feature_extraction_log": "<≤300 chars trace>",
  "weight_computation": <float ≥ 0>,
  "routing_decision": "<one of collision|rvf|merge|reject>"
}
```

Rules:
1. `routing_decision` MUST equal `{routing_target}`.
2. `weight_computation` is a non-negative scalar — log-likelihood of the
   chosen route (0 = neutral, larger = more confident).
3. Output JSON only.

## Skill node summary

```
{skill_node_summary}
```
