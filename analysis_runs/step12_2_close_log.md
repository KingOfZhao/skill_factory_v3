# Step 12.2 — split SkillNode god row (close log)

This is **Step 2** of the Sprint-12 strategic refactor. Boundaries
were locked in `analysis_runs/step12_2_predecisions.md`; this log
records the as-shipped delivery.

## Acceptance contract (user-locked)

1. ☑ Backup taken before any migration write, file name format
   `<base>.pre12_2_<ISO>.bak`
2. ☑ ON DELETE CASCADE on `skill_metadata.skill_id` and
   `skill_graph_data.skill_id` so child rows clean themselves
3. ☑ Migration script is idempotent — rerunning produces the
   same end-state, no duplicate rows
4. ☑ After migrating live data, `sf3 skill reflect --all --order
   topo_asc` runs to completion, reads the 3-table representation,
   and ARE edges keep working

## What landed

### Schema (`sf3/storage/sqlite_index.py`)

The DDL now defines **four** SkillNode-related tables (legacy
shadow + new triple) plus a `_migrations` sentinel table:

```sql
skill_nodes              -- legacy god table, kept as rollback shadow
skills                   -- core: skill_id, content, status, domain, payload_json
skill_metadata           -- runtime: signal_weight, lock_tags, ... FK CASCADE
skill_graph_data         -- relations: rvf_fragments_json, audit_evidence_json … FK CASCADE
_migrations              -- sentinel: name PRIMARY KEY, applied_at
```

`PRAGMA foreign_keys = ON` is set on every connection so the
cascade actually fires. New columns surfaced from tags:

* `skills.status`     ∈ {active, draft, quarantined} — orthogonal
                        to `forgetting_state`. Legacy rows migrate
                        as `active`.
* `skills.domain`     — extracted from the first `tags['domain:*']`
                        entry (prefix stripped); `NULL` when absent.
* `skill_metadata.lock_tags` — JSON list of every `lock:*` tag,
                                preserved verbatim.

### Pydantic model (`sf3/schema/skill_node.py`)

Two new fields on `SkillNode`, both with backward-compatible defaults
so all 374 pre-12.2 tests still construct valid nodes:

```python
status: SkillStatus = "active"          # NEW
domain: str | None = None               # NEW
```

`SkillStatus` re-exported from `sf3.schema` so callers can
`from sf3.schema import SkillStatus`.

### Migration script
(`sf3/storage/migrations/step12_2_split_skill_god_object.py`)

Pure standalone module exposing
`migrate(*, index_path, edges_path, dry_run=False, now=None) -> MigrationReport`.
Steps in order:

1. **Backup** both `index.sqlite` and `edges.sqlite` to
   `<file>.pre12_2_<YYYY-MM-DDTHH-MM-SSZ>.bak` (UTC, dashes
   instead of colons for filesystem safety). Idempotent — if a
   target with the same name already exists the copy is skipped.
2. **Schema** — `executescript` the 3-table DDL (`IF NOT EXISTS`
   on every CREATE).
3. **Backfill** — for every legacy `skill_nodes` row, parse
   `payload_json`, run `_split_tags()` to lift `domain` /
   `lock_tags` out of the tag list, then `INSERT OR REPLACE` into
   the three new tables.
4. **Sentinel** — `INSERT OR REPLACE INTO _migrations` records
   the run timestamp. On rerun, the same row is updated in place
   so no duplicates accumulate.

`MigrationReport` returns `rows_migrated`, `is_idempotent_rerun`,
`backup_index`, `backup_edges`, `domains_extracted`,
`lock_tags_extracted` — surfaced both via the CLI and JSON modes.

### CLI (`sf3 admin migrate step12_2`)

New `sf3.cli.admin` group registered under root. Surface:

```
sf3 admin migrate step12_2 [--dry-run] [--json]
                            [--index PATH] [--edges PATH]
```

* `--dry-run` previews the work (counts rows, reports extracted
  domains/locks) without touching disk
* `--json` emits the report as JSON for scripting
* paths default to `SF3_INDEX_PATH` / `SF3_EDGES_PATH` then to
  `~/.skill_factory/{index,edges}.sqlite`

### SQLiteIndex hybrid mode

`upsert(node)` now **dual-writes**: legacy `skill_nodes` (rollback
shadow) + new `skills` / `skill_metadata` / `skill_graph_data`.
The structured columns (`status`, `domain`, `lock_tags`) are
always populated even when the caller's `node.domain` is `None`,
because `_split_tags(node.tags)` re-extracts them on every write.

Reads (`get` / `list_all` / `count`) prefer the new `skills`
table, falling back to the legacy shadow only when the new row
is absent (covers a hypothetical mid-migration crash).

`SQLiteIndex(path=None)` now late-resolves through
`SF3_INDEX_PATH` env, mirroring the `EdgeIndex` pattern so the
test conftest can sandbox SkillNode storage with a single var.

## Tests added (`tests/unit/storage/test_step12_2_migration.py`)

13 new unit tests covering every acceptance line:

| # | Test | Asserts |
|---|---|---|
| 1 | `test_backup_file_uses_pre12_2_iso_suffix` | filename = `<base>.pre12_2_2026-05-08T10-26-31Z.bak`, both files non-empty |
| 2 | `test_backup_skipped_when_target_already_exists` | rerun within same wall-clock second is a no-op (mtime unchanged) |
| 3 | `test_migration_is_idempotent_on_rerun` | run twice → identical row counts, identical `payload_json`, sentinel sticks |
| 4 | `test_delete_skills_row_cascades_to_metadata_and_graph_data` | DELETE on `skills` → child rows gone |
| 5 | `test_post_migration_reads_match_pre_migration` | model_dump pre vs post is byte-equal modulo new defaults |
| 6 | `test_edges_db_unchanged_after_migration` | edges count + ARW preserved |
| 7 | `test_domain_and_lock_tags_extracted_from_legacy_tags` | tags['domain:figma_flutter_v3'] → skills.domain='figma_flutter_v3', tags['lock:approved'] → skill_metadata.lock_tags=['lock:approved'] |
| 8 | `test_split_tags_helper_handles_edge_cases` | mixed domain / lock / regular tag |
| 9 | `test_split_tags_first_domain_wins_extras_kept` | second `domain:*` tag is NOT silently dropped |
| 10 | `test_split_tags_empty_input` | empty input → empty output |
| 11 | `test_dry_run_makes_no_writes` | filesystem state unchanged after dry-run |
| 12 | `test_migrate_raises_when_index_missing` | `FileNotFoundError` on missing index |
| 13 | `test_migrate_works_without_edges_file` | edges-absent path doesn't crash |

Final test counts: **374 → 387** (`+13`). `pytest -q` runs in ~7.4 s.
`ruff check sf3 tests` → All checks passed.

## Live run on production data

State at runtime:

```
~/.skill_factory/index.sqlite : 14 SkillNodes (all forgetting_state=active)
~/.skill_factory/edges.sqlite : 7 NetworkEdges (all kind=depends_on)
```

### Run 1 (real, 2026-05-08T02:46:07Z)

```
$ sf3 admin migrate step12_2
[✓] backup index : index.sqlite.pre12_2_2026-05-08T02-46-07Z.bak
[✓] backup edges : edges.sqlite.pre12_2_2026-05-08T02-46-07Z.bak
 rows migrated: 14
 domains extracted from tags:
  meta/self                      1
 lock tags moved to skill_metadata.lock_tags: 1
[✓] migration complete.
```

Post-run row counts (every new table = legacy count):

```
skill_nodes               14
skills                    14
skill_metadata            14
skill_graph_data          14
_migrations  : step12_2_split_skill_god_object → 2026-05-08T02:46:07Z
```

CASCADE smoke (rolled back, not committed):

```
DELETE FROM skills WHERE skill_id = 'SK-SF3-META';
→ skill_metadata[SK-SF3-META] = None     # auto-cleaned
→ skill_graph_data[SK-SF3-META] = None   # auto-cleaned
```

### Run 2 (idempotency rerun, 2026-05-08T02:55:04Z)

```
$ sf3 admin migrate step12_2
[✓] backup index : index.sqlite.pre12_2_2026-05-08T02-55-04Z.bak  # NEW timestamp, NEW file
[✓] backup edges : edges.sqlite.pre12_2_2026-05-08T02-55-04Z.bak
 rows migrated: 14   # same count
 domains extracted from tags:
  meta/self                      1
 lock tags moved to skill_metadata.lock_tags: 1
[✓] migration complete.
```

Row counts after rerun: identical (14/14/14/14). Each run takes
its own timestamped backup so a multi-run trail is preserved.

### Acceptance: `sf3 skill reflect --all --order topo_asc`

```
$ sf3 skill reflect --all --order topo_asc
 corpus loaded: 14 SkillNode(s) (limit=none)
 persisted 14 SkillNode(s) to SQLite + shards
[✓] batch artefacts -> analysis_runs/reflect_reports/reflect-batch-20260508T024727
[✓] reflected --all  (14 nodes)
 duration       : 0.01 s
 Σ Δ score      : +1.2200  rollbacks: 0  R9: 0  ARE edges: 0
```

* corpus loaded count == legacy count ✓
* every node persisted via the new dual-write upsert ✓
* no rollbacks, no R9 failures ✓
* ARE edges file unchanged (7 edges, same bytes as before) ✓

### FTS5 still works

```
search("figma")        → 5 nodes
search("orchestrator") → 1 node (SK-SF3-META)
count() / list_all()   → 14
```

## Known soft drift (not an acceptance blocker)

The `payload_json` column inside `skills` may have
`domain: null` after a `reflect` cycle even when the
**structured `skills.domain` column** correctly shows
`meta/self`. This happens because:

1. The optimize / reflect pipeline rebuilds `SkillNode` instances
   without explicitly threading the new `domain` field through
   intermediate transforms.
2. On upsert, `model_dump_json()` then writes `domain: null` into
   the canonical blob.
3. `SQLiteIndex.upsert` re-extracts `domain` from `node.tags`
   into the **structured column**, so the query-side value
   stays correct.

This is acceptable for step 12.2 because:

* the user-locked acceptance criteria (reflect succeeds + edges
  unaffected) are met;
* the structured columns are the search-side source of truth and
  always carry the right value;
* step 12.5 (CAF collapse to `WeightedFilter`) will rework the
  reflect/optimize loop and is the natural place to thread the
  new fields through.

A follow-up TODO is added in `analysis_runs/step12_3_predecisions.md`
to ensure step 12.3's end-to-end test asserts both `payload_json`
**and** structured-column convergence.

## Files touched (this commit)

```
sf3/cli/admin.py                                    # NEW
sf3/cli/main.py                                     # +1 line: register admin
sf3/schema/__init__.py                              # +1 export: SkillStatus
sf3/schema/skill_node.py                            # +SkillStatus enum, +status, +domain
sf3/storage/sqlite_index.py                         # 3-table DDL + dual-write + read fallback + env path + _split_tags
sf3/storage/migrations/__init__.py                  # NEW (package)
sf3/storage/migrations/step12_2_split_skill_god_object.py  # NEW (migrator)
tests/unit/storage/test_step12_2_migration.py       # NEW (13 tests)
analysis_runs/step12_2_close_log.md                 # NEW (this file)
```

## What's next (Step 12 remaining)

```
✓ 12.1  arxiv 清洗 + 论文模块改措辞   (b61808a)
✓ 12.4  README 重置 + USAGE.md          (b61808a)
✓ 12.2  SkillNode 上帝对象拆 3 表       (this commit)
□ 12.3  端到端集成测试                  (NL → ... → SQLite, score ≥ 0.85)
□ 12.5  CAF 4 层合并到 WeightedFilter
```

Step 12.3 picks up next: a single end-to-end integration test that
walks `generate → validate → optimize → reflect → SQLite`, asserts
the final `validation_score ≥ 0.85`, and (per the soft-drift note
above) checks that `payload_json.domain` stays in sync with
`skills.domain` through the full pipeline.
