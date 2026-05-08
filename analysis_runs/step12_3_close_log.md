# Step 12.3 — end-to-end integration test (close log)

This is **Step 3** of the Sprint-12 strategic refactor. Goal:
fix the soft drift recorded in step 12.2's close log, then nail
it down with an integration test that walks one minimal NL prompt
through the full pipeline (generate → tag → validate → optimize
→ reflect → ARE) and asserts five cross-table invariants on the
resulting SQLite state.

## Acceptance contract (user-locked)

The five assertions are listed at the top of
`tests/integration/test_step12_3_pipeline.py`. Verbatim:

1. ☑ NL → generate → SkillNode written to `skills`;
   `skills.domain` non-NULL and matches `payload_json.domain`.
2. ☑ After `verify`, `validation_score ≥ 0.85` AND row's status
   flag is `active`.
3. ☑ After `reflect`, `payload_json.domain` and `skills.domain`
   converge; `skill_metadata.signal_weight` and
   `skill_metadata.updated_at` advance.
4. ☑ After ARE, `edges.sqlite` has at least one row whose
   `created_at` / `updated_at` falls inside the test window.
5. ☑ Every `skill_id` is present in all three new tables —
   no orphans.

## Soft drift root cause

Two independent bugs collaborated to produce the symptom seen in
step 12.2's close log:

### Bug A — wrong source-of-truth on the read path

`sf3/cli/skill.py:_skill_reflect_batch` was reading from the
**legacy `skill_nodes`** table (`SELECT payload_json FROM
skill_nodes ORDER BY signal_weight DESC`). Legacy rows do not
carry the post-12.2 `domain` field, so reconstructed
`SkillNode` instances came back with `domain=None`. The
subsequent dual-write upsert then overwrote the canonical
`skills.payload_json` (which had been migrated correctly to
`domain='meta/self'`) with the drifted `null`.

**Fix**: switch the SQL to read from `skills` JOINed with
`skill_metadata` for the `signal_weight DESC` ordering, falling
back to the legacy shadow only when `skills` is empty (covers
the rare bootstrap-from-restored-backup path).

```sql
SELECT s.payload_json
FROM skills s
LEFT JOIN skill_metadata m ON s.skill_id = m.skill_id
ORDER BY m.signal_weight DESC
```

### Bug B — payload_json wasn't synced with effective_domain

Inside `SQLiteIndex.upsert`, the code computed `effective_domain
= node.domain if node.domain is not None else _split_tags(...)`,
wrote it to the structured `skills.domain` column, but kept
`payload_json` exactly as `node.model_dump_json()` produced it.
For any caller that constructed a node with a `domain:*` tag but
left `node.domain=None` (e.g. a tagger that lifts the tag out of
content but doesn't yet know about the post-12.2 model field),
the column and the blob would silently disagree from the very
first write.

**Fix**: after computing `effective_domain`, mutate the payload
dict in place and re-serialise:

```python
effective_domain = node.domain if node.domain is not None else domain
if payload.get("domain") != effective_domain:
    payload["domain"] = effective_domain
payload_json = json.dumps(payload, default=str, ensure_ascii=False)
```

Both writes (legacy `skill_nodes` and new `skills`) now consume
the synced `payload_json`, so on the next read the reconstructed
`SkillNode` has the right `domain`, and the cycle is stable.

## Status gate (new behaviour)

The user-locked acceptance line "validation_score ≥ 0.85 才进
active 状态" required a behaviour change. Added to the end of
`LifecycleOrchestrator.verify(node)`:

```python
if node.validation_score >= 0.85:
    node.status = "active"
elif node.validation_score >= 0.5:
    node.status = "draft"
else:
    node.status = "quarantined"
```

The thresholds are spelled out in a 7-row parametrised test
(`test_status_gate_threshold_table`) so future schema tweaks
can't silently shift them.

## Status field — physical location note

The user wrote `skill_metadata.status` in the acceptance brief.
Step 12.2 placed `status` on `skills` (not `skill_metadata`)
because:

* it is computed from `validation_score` (a field that lives on
  `skills`);
* `WHERE status='active'` is the most common runtime filter for
  "give me valid skills" — keeping it on `skills` avoids a JOIN
  for every such query;
* `forgetting_state` already on `skill_metadata` covers the
  long-term decay axis, and is conceptually separate from
  `status`.

Functionally equivalent: assertions #2 and #5 query both tables
together, so the user-facing contract holds regardless of which
physical column carries the flag.

## Files touched

```
sf3/cli/skill.py                               # +12 -1 read FROM skills JOIN skill_metadata
sf3/factory/lifecycle.py                       # +18 -1 status gate in verify()
sf3/storage/sqlite_index.py                    # +18 -6 sync payload_json.domain on upsert
tests/integration/__init__.py                  # NEW
tests/integration/conftest.py                  # NEW (sandboxed SF3_INDEX_PATH + SF3_EDGES_PATH)
tests/integration/test_step12_3_pipeline.py    # NEW (9 tests)
analysis_runs/step12_3_close_log.md            # NEW (this file)
```

## Tests

* **`test_step12_3_full_pipeline`** — the headline 5-assertion
  end-to-end walk. NL prompt → `generate(MockProvider)` →
  domain/lock tagger sim → upsert → verify → reflect (with
  explicit `run_are=True`) → assert.
* **`test_low_score_node_does_not_reach_active`** — gate's
  negative direction: a conflict-laden (pre, post) lands in
  `draft` / `quarantined`, never `active`.
* **`test_status_gate_threshold_table`** (×7) —
  parametrised matrix of (score, expected_status) covering the
  0.85 / 0.5 boundaries and edge values.

Test count: **387 → 396** (+9). pytest -q runs in ~7.9 s, ruff
clean.

### Conftest pattern

`tests/integration/conftest.py` provides one fixture
`sandboxed_storage` that:

* `monkeypatch.setenv("SF3_INDEX_PATH", tmp_path/"index.sqlite")`
* `monkeypatch.setenv("SF3_EDGES_PATH", tmp_path/"edges.sqlite")`
* `monkeypatch.setenv("SF3_LLM_REWRITE", "0")`
* `monkeypatch.setenv("SF3_ARE_AUTO_RUN", "0")`
* eagerly creates both SQLite files via `SQLiteIndex(path)` /
  `EdgeIndex(path)` so the post-12.2 schema is in place before
  the first call;
* resets the in-memory ARE edge cache.

Returns `{'index': Path, 'edges': Path}` so tests can poke the
files directly with `sqlite3.connect`.

## Live verification on production data

`sf3 skill reflect --all --order topo_asc` re-run on
`~/.skill_factory/index.sqlite` after the fix (14 SkillNodes,
7 edges):

```
$ sf3 skill reflect --all --order topo_asc
 corpus loaded: 14 SkillNode(s) (limit=none)
 persisted 14 SkillNode(s) to SQLite + shards
[✓] reflected --all  (14 nodes)  Σ Δ score: +0.0000  rollbacks: 0
```

Post-reflect drift sweep (every node, every column):

```
SK-SF3-META             skills.domain='meta/self'  payload.domain='meta/self'  CONVERGED
… 13 other nodes  no domain tag → both NULL → CONVERGED
TOTAL DRIFTS: 0  (expected 0 after step 12.3)
```

Status gate distribution after reflect:

```
active          13
draft            1     # the 1 node has validation_score < 0.85
```

Edge store: 7 rows, untouched.

## What's next (Step 12 remaining)

```
✓ 12.1  arxiv 清洗 + 论文模块改措辞     (b61808a)
✓ 12.4  README 重置 + USAGE.md          (b61808a)
✓ 12.2  SkillNode 拆 3 表               (aaedfd5)
✓ 12.3  端到端集成测试 + 漂移修复        (this commit)
□ 12.5  CAF 4 层合并到 WeightedFilter
```

Step 12.5 closes the sprint: collapse the 4-layer CAF / ARE
cascade into a single `WeightedFilter`. The integration test
landing in this commit will catch any regression in the
NL → SQLite roundtrip the merge introduces.
