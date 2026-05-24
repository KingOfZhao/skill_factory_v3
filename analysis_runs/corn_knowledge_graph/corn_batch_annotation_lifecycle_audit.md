# corn-batch-annotation — SF3 Lifecycle Audit Report

Generated: 2026-05-08T09:09:47.384708

Elapsed: 11.5 ms


## Pipeline stages

### S1 — Schema validation
- node id: `SK-CAP-CORN-BATCH-ANNOTATION`
- signal_weight init: 0.700
- audit evidence count: 6

### S2 — verify() / RVF causality
- validation_score: **0.900**
- status: **active**
- conflict_free: True
- pre/post causality log entries: 58

### S3 — SubgraphCollider over existing 57 nodes
- significant collisions (≥ 0.3 overlap OR conflict): **0**
- explicit dependency relations confirmed: **4**

Top 8 collisions:

Explicit relations (declared collision_candidates):
- `SK-CORN-DET-V8J` overlap=0.00 conflict=0.00
- `SK-CORN-POSE-V5` overlap=0.00 conflict=0.00
- `SK-CAP-DIRECTION` overlap=0.20 conflict=0.00
- `SK-CAP-OFFLINE-DEPLOY` overlap=0.25 conflict=0.00

### S4 — optimize() signal_weight bump
- 0.700 → 0.700

### S5 — DEAN expiry decision
- should_expire: False

## Final audit_evidence trail
1. `2026-05-08 09:09:47.349469` — capability_synthesis_seed
2. `2026-05-08 09:09:47.349877` — lifecycle_S1_initial_payload_validated
3. `2026-05-08 09:09:47.350389` — S2_verified score=0.900 status=active conflict_free=True
4. `2026-05-08 09:09:47.359867` — S3_collided n_collisions=0 n_explicit_relations=4
5. `2026-05-08 09:09:47.359903` — S4_optimized signal_weight 0.700 → 0.700
6. `2026-05-08 09:09:47.359912` — S5_dean_check expire=False signal=0.700

## Verdict
✅ **Skill is ACTIVE** — ready for SKILL.md emission.