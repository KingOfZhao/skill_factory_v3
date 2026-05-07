# Sprint 10.2 — Edge persistence (live log)

**Date**: 2026-05-08
**Pre-run backup**:
  `~/.skill_factory/index.sqlite.preStep10_2.bak`
  `~/.skill_factory/shards.preStep10_2.bak/`
  `~/.skill_factory/edges.sqlite.preStep10_2.bak`  (legacy file from a
  pre-fixture test run; cleared before live verification).

## Goals

* Promote `_EDGE_STORE` from a per-process dict to a SQLite-backed
  cache, so cross-shell `sf3 are run` / `sf3 skill reflect` calls see
  prior ARW writes.
* Add `updated_at` to `NetworkEdge`, mutated only on non-no-op
  `_upsert_edge` calls. This is the signal `doctor --edges`
  (Sprint 10.3) will use to answer "when did ARE last touch this
  edge?" without needing a separate audit log.

## Schema change

`sf3.schema.network_edge.NetworkEdge` (extra=forbid) gains:

  * `updated_at: datetime` — defaults via factory to `utcnow()` plus
    a model_validator that mirrors `created_at` when the caller left
    the field unset. Existing test fixtures continue to pass without
    edits.

## Storage layer

* `sf3/storage/edge_index.py` — new `EdgeIndex` with
  `network_edges (edge_id PK, source_id, target_id, kind, weight,
  attention_residual_weight, created_at, updated_at,
  UNIQUE(source_id, target_id, kind))`.
* Indexes: `idx_network_edges_kind`, `idx_network_edges_source`,
  `idx_network_edges_target`. `kind` index decided by user
  ("ARE every batch filters by kind, full-table scans get expensive").
* Default path `~/.skill_factory/edges.sqlite` (sibling of
  `index.sqlite`); overridable via `SF3_EDGES_PATH` so the tests can
  redirect to `tmp_path`.

## ARE pipeline wiring

* `sf3.caf.are_pipeline._upsert_edge`:
  - Sets `created_at = updated_at = utcnow()` on insert.
  - On update, mutates `attention_residual_weight` and bumps
    `updated_at = utcnow()` then flushes to `EdgeIndex.upsert`.
  - No-op deltas (`abs(before − after) < 1e-9`) skip the disk write
    entirely, so `updated_at` only ever advances when ARW genuinely
    changed.
* `run_are` calls `_reload_edge_store_from_disk()` at the top so
  every round sees the latest persisted state — that's the
  cross-process visibility guarantee.

## Test isolation

* `tests/conftest.py` (new) — session-scoped autouse fixture redirects
  `SF3_EDGES_PATH` to a per-session tmp file and a per-test fixture
  wipes the table before each test. Without this, every existing ARE
  test would silently mutate `~/.skill_factory/edges.sqlite`.

## Tests added (+11)

* `tests/unit/storage/test_edge_index.py` (+9)
  - DDL creates file + table, `count() == 0` on fresh
  - round-trip preserves every field (model_dump equality)
  - `get(source, target, kind)` triple lookup
  - `list_all` returns every edge
  - `list_by_kind` filters correctly
  - fresh edge has `updated_at == created_at`
  - upsert with newer `updated_at` overrides; `created_at` preserved
  - upsert is idempotent on identical payload
  - `clear()` wipes the table

* `tests/unit/caf/test_are_pipeline.py` (+2)
  - `test_run_are_writes_edges_to_sqlite` — fresh `run_are` writes to
    SQLite; a *separate* `EdgeIndex` handle (simulated 2nd process)
    sees the rows; fresh writes have `updated_at == created_at`.
  - `test_second_run_are_reads_existing_edges_and_updates_in_place` —
    after wiping only the in-memory cache (`reset_edge_store` +
    `_reset_edge_index_for_tests`), the second `run_are` produces
    `edges_created == 0 AND edges_updated == 0` because ARWs are
    deterministic. `updated_at` of every row is unchanged — the
    "no-op never bumps the timestamp" invariant.

Pre-flight: 316 passed in 7.07s, ruff clean.

## Live verification

```
$ rm ~/.skill_factory/edges.sqlite     # clean slate
$ sf3 skill reflect --all --limit 3 --order signal_desc
 corpus loaded: 10 SkillNode(s) (limit=3)
 persisted 3 SkillNode(s) to SQLite + shards
[✓] reflected --all  (3 nodes)
 duration       : 0.01 s
 Σ Δ score      : +0.0000  rollbacks: 0  R9: 0  ARE edges: 2

$ python /tmp/peek_edges_sqlite.py
edges row count: 2
  E-121DE913  SK-FIGMA-FLUTTER-V3-MONO -> SK-SF3-META            arw=0.8333
     created_at=...020:02.030612  updated_at=...020:02.030612  same?=True
  E-20E2E576  SK-SF3-META              -> SK-FIGMA-FLUTTER-V3-ASSET arw=0.5000
     created_at=...020:02.031093  updated_at=...020:02.031093  same?=True
```

Indexes confirmed in place:

```
idx_network_edges_kind
idx_network_edges_source
idx_network_edges_target
sqlite_autoindex_network_edges_1   (PK)
sqlite_autoindex_network_edges_2   (UNIQUE source/target/kind)
```

Idempotency on a 2nd reflect (same corpus, same signal_weights):

```
$ sf3 skill reflect --all --limit 3 --order signal_desc
 ARE edges: 0          ← 0 created, 0 updated; SQLite row count still 2
                          updated_at on both rows still equal to created_at
                          (no-op deltas don't bump the timestamp)
```

This is the cross-process invariant the user requested:

  * a previous process's ARW writes are visible to the current process
  * deterministic inputs produce zero churn
  * `updated_at` only moves when something *actually* changed

## Verification at commit time

  ruff check sf3 tests       → All checks passed!
  pytest -q                  → 316 passed in 6.99s   (+11 new tests)
  live reflect (round 1)     → edges row count = 2  (created)
  live reflect (round 2)     → edges_created = 0, edges_updated = 0
  updated_at semantics       → mirrors created_at on insert; never bumped
                                on a no-op delta (proven by round 2)

`doctor --edges` (Sprint 10.3) can now query SQLite directly and answer
"who depends on whom and when did ARE last touch each edge?" without
needing the orchestrator to be live.
