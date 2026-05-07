# Sprint 10 — Skill-graph hardening (summary)

**Status**: ✅ complete (10.1 + 10.2 + 10.3 — all three shipped)
**Date**: 2026-05-08
**Tests**: 328 passed  /  Ruff: clean
**Scope**: `lock:*` tag convention + R9 timing + persistent EdgeIndex
+ `sf3 doctor --edges` visualisation.

## Commits (chronological)

| Step | Commit | Title |
|---|---|---|
| 10.1 | `de24bba` | feat(r9): `lock:*` tag + per-call R9 timing |
| 10.1 hotfix | `bc12ba6` | fix(reflect): thread duration_ms into ReflectReport.optimize_patches |
| 10.2 | `ee5fd98` | feat(storage): persistent EdgeIndex + updated_at semantics |
| **10.3 + closeout** | (this commit) | feat(doctor): `sf3 doctor --edges` + Sprint 10 closeout |

## What shipped

### 10.1 — `lock:*` tag + R9 timing

* New `lock:content` / `lock:pre` / `lock:post` tags. Any node
  carrying one short-circuits the matching R9 rewrite **before** any
  provider call. SK-SF3-META carries `lock:content` by default,
  permanently retiring the Sprint 9 R9-translated-meta-content
  incident.
* `is_locked(node, kind)` helper raises `ValueError` on unknown kinds
  so caller typos surface fast.
* `PatchProposal.duration_ms` field; both R9 rules instrumented with
  `time.perf_counter`. The summary markdown gains a new "## R9 timing"
  section that aggregates per-rule total / avg / max.

### 10.2 — Persistent EdgeIndex

* `sf3.storage.edge_index.EdgeIndex` SQLite-backed wrapper for
  `network_edges` (PK `edge_id`, UNIQUE source/target/kind, `idx_kind`,
  `idx_source`, `idx_target`).
* `NetworkEdge.updated_at` field; bumped only on non-no-op
  `_upsert_edge` calls. No-op deltas (`|before − after| < 1e-9`)
  skip the disk write entirely so "when did ARE last actually
  change this edge?" stays answerable.
* `run_are` reloads the in-memory cache from SQLite at the top of
  every round, providing cross-process visibility.
* New `SF3_EDGES_PATH` env override + autouse `tests/conftest.py`
  isolates the test suite from the user's live edge file.

### 10.3 — `sf3 doctor --edges`

* Reads `EdgeIndex` + `SQLiteIndex.list_all()` (new), filters by
  `--min-arw`, writes Graphviz DOT to
  `analysis_runs/edge_graphs/edges-<ISO>.dot` (gitignored).
* Prints top-K edges by ARW (default K=10).
* Node label: `SK-ID\nscore=0.91\nlock:content`. Edge label:
  `arw=0.83\nupdated=2026-05-07` (date-only).
* `--json` emits a machine-readable dict for downstream piping.
* No `graphviz` Python dep — user runs `dot -Tpng` themselves.

## Live SQLite state at sprint close

`~/.skill_factory/index.sqlite` — 10 SkillNodes (unchanged from
Sprint 9 close).

`~/.skill_factory/edges.sqlite` (new) — 2 rows:

| edge_id | source → target | ARW | updated_at |
|---|---|---:|---|
| E-121DE913 | SK-FIGMA-FLUTTER-V3-MONO → SK-SF3-META | 0.8333 | 2026-05-07 |
| E-20E2E576 | SK-SF3-META → SK-FIGMA-FLUTTER-V3-ASSET | 0.5000 | 2026-05-07 |

## Backup inventory

Sprint-9 era backups (still on disk):
  `index.sqlite.{preR9,preReflectSmoke,preReflectAll,preDeepLLM,preStep4}.bak`
  `shards.{...}.bak/`

Sprint-10 era:
  `index.sqlite.preStep10_1.bak` + `shards.preStep10_1.bak/`
  `index.sqlite.preStep10_2.bak` + `shards.preStep10_2.bak/`
  `edges.sqlite.preStep10_2.bak` (legacy file from a pre-fixture
  test run, kept for the record)

## Public surface delta (vs Sprint 9 close)

### sf3.factory
+ `sf3.factory.llm_rewriter.{LOCK_CONTENT, LOCK_PRE, LOCK_POST, is_locked}`
+ `sf3.factory.edge_doctor.{render_edges_dot, render_node_label,
                             render_edge_label, top_k_arw_table}`
~ `PatchProposal.duration_ms` (new field)
~ `META_TAGS` now includes `lock:content`

### sf3.schema
~ `NetworkEdge.updated_at` (new field, mirrors `created_at` on insert,
  bumped only on real ARW changes)

### sf3.storage
+ `sf3.storage.edge_index.EdgeIndex` (new module)
+ `SQLiteIndex.list_all()` (new method)

### sf3.caf
~ `_EDGE_STORE` is now a per-run cache; `EdgeIndex` is the truth
+ `_get_edge_index` / `_reset_edge_index_for_tests` /
  `_reload_edge_store_from_disk` helpers

### sf3.cli
+ `sf3 doctor --edges [--top-k N] [--min-arw F] [--dot PATH]`

### CHANGELOG / .gitignore
+ Sprint 10 bullets in `[Unreleased]`
+ `analysis_runs/edge_graphs/` patterns

## Key invariants proven this sprint

| invariant | where proven |
|---|---|
| Locked node never reaches the LLM provider                            | `tests/unit/factory/test_llm_rewriter.py::test_propose_*_short_circuits_when_locked` |
| `lock:pre` and `lock:post` both block the single pre/post round       | same file, two dedicated tests |
| `R9_*` rule on a locked node returns `[]`, no chat() call             | `test_r9_rules_return_no_patches_for_locked_node` |
| `PatchProposal.duration_ms` ≥ wall-clock of the underlying chat call  | `test_r9_content_rule_records_duration_ms` (sleep 20 ms ⇒ ≥ 15 ms) |
| Locked path returns in <50 ms (constant-time tag check)               | `test_r9_locked_path_still_records_duration_ms_floor` |
| `ReflectReport.optimize_patches` always carries `duration_ms`         | `test_reflect_report_optimize_patches_always_carry_duration_ms_key` (regression guard) |
| EdgeIndex round-trip preserves every field                            | `tests/unit/storage/test_edge_index.py::test_round_trip_preserves_every_field` |
| `kind` index exists; per-kind queries return the right rows           | `test_list_by_kind_filters_correctly` |
| `updated_at == created_at` on insert; bumps only on real changes      | `test_fresh_edge_has_updated_at_equal_to_created_at` + `test_upsert_with_newer_updated_at_overrides` |
| Cross-process: process B sees process A's writes                      | `test_run_are_writes_edges_to_sqlite` |
| Idempotent re-run produces 0 created / 0 updated and no timestamp move| `test_second_run_are_reads_existing_edges_and_updates_in_place` |
| DOT escape handles `\\` / `"` / newline                                | `tests/unit/factory/test_edge_doctor.py::test_dot_escape_handles_quotes_backslashes_newlines` |
| Node label format includes `lock:*` summary in priority order         | `test_render_node_label_with_multiple_locks_priority_order` |
| Edge label uses date-only (no time)                                   | `test_render_edge_label_uses_date_only_no_time` |
| `--min-arw` excludes orphan nodes whose only edges were filtered      | `test_render_edges_dot_filters_below_min_arw` |
| `top_k_arw_table` sorts descending and caps at K                      | `test_top_k_arw_table_sorts_descending_and_caps_at_k` |

## Live runs (artefacts kept)

* `analysis_runs/r9_timing_sample_summary.md` — Sprint 10.1 first
  R9 timing sample (MONO + SK-28A57450 batch, 64s, 4 R9 patches).
* `analysis_runs/step10_1_lock_content_log.md` — meta-skill content
  preservation: 21-second saving, byte-identical Chinese narrative.
* `analysis_runs/step10_2_edge_persistence_log.md` — 2 edges
  persisted, 2nd round 0/0 idempotent, indexes confirmed.
* `analysis_runs/step10_3_doctor_edges_log.md` — DOT + terminal
  table verified live.

## Open items handed to Sprint 11

See `sprint11_scope_draft.md`. Headlines:

1. **DAG-aware reflect ordering** — Sprint 10 deferred `#3` from the
   Sprint 10 scope. Worth revisiting now that the edge store is
   persistent and we can ingest a real topology.
2. **Multi-provider R9** — sanitise gate + once-per-optimize cap are
   provider-agnostic but only DeepSeek is exercised. OpenAI and
   Anthropic code paths exist but lack live evidence.
3. **`sf3 doctor --edges --diff`** — compare two DOT exports to
   highlight ARW deltas / new edges / dropped edges. Useful before
   deploying to a downstream consumer.
4. **Edge schema growth** — `kind` is currently `Literal` over five
   values; if Sprint 11 wants `temporal_after` or `produces` we may
   need a registry pattern instead.
