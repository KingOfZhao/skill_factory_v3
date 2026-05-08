# Sprint 11.1 — DAG-aware reflect ordering (close log)

**Goal**: make `sf3 skill reflect --all` walk the SkillNode dependency
graph in topological order so upstream nodes settle before downstream
nodes. Stay deterministic on ties, fall back gracefully on cycles or
missing edges, and surface the real ordering used in the batch summary.

## What landed

### New module — `sf3/factory/topological_order.py`
- `resolve_topological_order(nodes, edges, *, direction) -> (ordered, src)`
- Kahn's algorithm with a heap-based priority queue:
  - tie-break = `signal_weight` desc, then `node.id` asc
  - `direction="asc"` flips edges so **target (upstream) lands before
    source (downstream)**, matching the `depends_on` semantics
    (source depends on target ⇒ target is upstream)
- Cycle detection: if Kahn's drains < |corpus|, fall back to
  `signal_desc` and tag `ordering_source = "fallback:cycle"`
- No `depends_on` edges in scope ⇒ tag `ordering_source =
  "fallback:no_edges"`
- Ignores edges whose endpoints are outside the corpus (corpus-scoped)

### Wiring — `sf3/factory/lifecycle.py::reflect_batch`
- `--order` whitelist now accepts `topo_asc` / `topo_desc` alongside
  the legacy options (`signal_desc`, `signal_asc`, `id`)
- Loads `depends_on` edges via `EdgeIndex().list_by_kind("depends_on")`
  scoped to the batch corpus
- Records the post-resolution `ordering_source` in `summary.json`

### CLI — `sf3/cli/skill.py`
- `--order` help text + validator updated to expose `topo_asc`,
  `topo_desc`
- `register-meta` etc. unchanged

### Markdown — `sf3/factory/reflect_summary.py`
- Existing `Ordering` line is unchanged for the happy path
- When `ordering_source != ordering` (i.e. a real fallback fired),
  append a visible `> [!warning] Topological fallback: <reason>`
  badge so the batch reader notices

### Storage hardening — `sf3/storage/edge_index.py`
- `EdgeIndex(path=None)` now late-resolves `SF3_EDGES_PATH` instead
  of binding `~/.skill_factory/edges.sqlite` at import time
- This is what lets `tests/conftest.py` redirect every transitive
  caller (lifecycle's anonymous `EdgeIndex()`) into a sandbox file

## Tests

- `tests/unit/factory/test_topological_order.py` — pure Kahn:
  linear, diamond, cycle, disconnected, no-edges, corpus-scoped,
  tiebreak determinism (signal_weight desc + id asc)
- `tests/unit/factory/test_reflect.py` — lifecycle integration:
  `topo_asc` happy path, `topo_desc`, cycle fallback, no-edges
  fallback, invalid order (ValueError), markdown fallback badge
- `tests/unit/storage/test_edge_index.py` — `SF3_EDGES_PATH` env
  now actually plumbs through default-arg `EdgeIndex()`

`pytest -q` → **344 passed** (up from 328). `ruff check sf3 tests`
clean (one C420 → `dict.fromkeys`).

## Live verification

Live edge store going in: 2 real `depends_on` rows
(`MONO → META → ASSET`).

```
.venv/bin/sf3 skill reflect --all --order topo_asc
  ordering_source = topo_asc
  reports[0..2]    = ASSET, META, MONO        # upstream-first ✓

.venv/bin/sf3 skill reflect --all --order topo_desc
  ordering_source = topo_desc
  reports[0..2]    = MONO, META, ASSET        # downstream-first ✓
```

The remaining 7 nodes are unconnected ⇒ slotted in by signal_weight
desc + id asc, identical between the two runs (deterministic).

## Caveats / followups

- Pre-Sprint-11.1 a test bug had leaked `SK-FIX-MULTI-*` rows into
  the live `~/.skill_factory/edges.sqlite`. Cleaned out before the
  live verify (`DELETE … WHERE source_id LIKE 'SK-FIX-%'`).
  Backups under `*.preStep11_1.bak`. The `EdgeIndex(path=None)` env
  fix above is the structural fix preventing recurrence.
- `summary.md` only renders the warning on **fallback**; happy-path
  topo runs intentionally show only the existing `Ordering` line to
  keep the noise low. Re-evaluate if 11.3 doctor surfaces a need.
- Sprint 11 next: 11.2 multi-provider R9 smoke (mock fallback in CI,
  live behind env+secret), 11.3 `doctor --edges --diff` and
  `doctor --node SK-X`.
