# loop-orchestrator — SF3 ingest report

- skill_id: `SK-LOOP-ORCH-B63BE6`
- verdict: **SKILL_NODE**
- validation: **0.880**
- conflict_free: True
- metrics_go: **False** (7/14)
- collisions: 3
- rvf_fragments (dry-run): 16
- dean_should_expire_now: False

## Static analysis
```json
{
  "lines": 207,
  "char_len": 5874,
  "headers_total": 15,
  "phases_count": 5,
  "decision_tree_present": true,
  "code_blocks": 12,
  "code_lang_breakdown": {
    "txt": 11,
    "text": 1
  },
  "cron_examples_count": 0,
  "cron_explicit_time_count": 1,
  "agentic_examples_count": 1,
  "has_kill_switches": true,
  "has_cross_validation": true,
  "has_when_to_use": true,
  "has_when_not_section": true,
  "phase_titles": [
    "## Phase 1 — Mode selection",
    "## Phase 2 — Cron template",
    "## Phase 3 — Agentic template",
    "## Phase 4 — Kill switches (强制)",
    "## Phase 5 — Cross-validation"
  ]
}
```

## Templates
```json
{
  "templates_count": 5,
  "total_template_bytes": 16129,
  "missing": []
}
```

## Collisions
```json
[
  {
    "with": "SK-FEATURE-SPEC-PACK",
    "overlap": 0.0,
    "conflict": 0.2857142857142857,
    "action": "reject",
    "priority": "high"
  },
  {
    "with": "SK-REQUIREMENT-ANALYSIS",
    "overlap": 0.0,
    "conflict": 0.14285714285714285,
    "action": "reject",
    "priority": "high"
  },
  {
    "with": "SK-CASCADE-DEEPSEEK-COLLIDE",
    "overlap": 0.0,
    "conflict": 0.14285714285714285,
    "action": "reject",
    "priority": "high"
  }
]
```
