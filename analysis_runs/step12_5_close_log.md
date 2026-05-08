# Step 12.5 — CAF 4-layer cascade → single `WeightedFilter` (close log)

**Step 5 (and final) of the Sprint-12 strategic refactor.** Collapses
the 7-file CAF layout into one module so there is exactly one place
to reason about the Corpus Attention Filter.

## Acceptance contract (user-locked)

| # | Requirement | Result |
|---|---|---|
| 1 | `sf3/caf/` contains only `weighted_filter.py` + `__init__.py` | ☑ |
| 2 | `run_are` chain runs, `AREReport` fields unchanged | ☑ |
| 3 | All existing tests green, no new mock layer | ☑ 397/397 (was 396, +1 empty-input cascade coverage) |
| 4 | `ruff check` clean | ☑ |

## Merge target → new single module

```
sf3/caf/
├── __init__.py                    (36 lines, re-exports only)
└── weighted_filter.py             (510 lines, everything else)
```

The 7 retired files:

```
sf3/caf/layer1_sparse.py           → _compute_weights (MoSA stage)
sf3/caf/layer2_gate.py             → _compute_weights (Seer stage)
sf3/caf/layer3_router.py           → _compute_weights (Sparge stage)
sf3/caf/layer4_curriculum.py       → _compute_weights (SPC stage)
sf3/caf/pipeline.py                → process_batch + process_pipeline
sf3/caf/are_pipeline.py            → run_are + _upsert_edge + edge-store helpers
sf3/caf/weight_formula.py          → compute_signal_weight
```

No `import` aliases / shim modules were left behind — `grep -r
"sf3\.caf\.\(are_pipeline\|layer[1-4]_\|pipeline\|weight_formula\)"`
returns zero hits in source + tests after the cutover.

## Public surface (external API unchanged)

Every symbol the rest of the codebase previously imported from
`sf3.caf.are_pipeline` / `sf3.caf.pipeline` / `sf3.caf.weight_formula`
now lives at the package root:

```python
from sf3.caf import (
    AREReport,                # re-exported from sf3.schema
    CascadeStages,            # new dataclass: per-stage breakdown
    WeightedFilter,           # new class: merged 4-layer cascade
    compute_signal_weight,    # plan §3 weight formula
    get_edge_store,           # in-process edge cache (tests + CLI)
    process_batch,            # async wrapper over _compute_weights
    process_pipeline,         # stream batching over process_batch
    reset_edge_store,         # clear in-process edge cache
    run_are,                  # ARE round + AREReport
)
```

Private helpers (`_upsert_edge`, `_get_edge_index`,
`_reset_edge_index_for_tests`, `_reload_edge_store_from_disk`,
`_normalised_positions`) still live in `sf3.caf.weighted_filter`
and are imported directly by the tests that need them — they are
not re-exported at the package root (ruff F401).

## Internal merge: `_compute_weights`

The former 4-layer cascade is now a single private method on
`WeightedFilter` that returns a `CascadeStages` dataclass so ARE can
still populate its per-layer `AREReport` fields without needing a
second public API:

```python
@dataclass
class CascadeStages:
    l1_mosa: list[SkillNode]
    l2_seer: list[SkillNode]
    l3_routed: dict[int, list[SkillNode]]
    survivors: list[SkillNode]
    timing_ms: dict[str, float]

class WeightedFilter:
    def _compute_weights(
        self, nodes: list[SkillNode], *, t: int = 0
    ) -> CascadeStages: ...
```

The cascade is **strict** (layer N+1 consumes layer N's survivors),
matching the Sprint-9 ARE design rather than the Sprint-4 "parallel
ensemble" variant. The parallel variant was retired because:

* the `asyncio.gather` parallelism bought nothing with the mock
  paper routers (microseconds per call);
* its "each layer sees the full input" invariant is not what the
  ARE edge write-back wants (ARE needs cascade semantics);
* keeping two modes through one private method would have meant a
  branching `_compute_weights` with a `mode=` flag, which the user
  explicitly did not want ("一个 _compute_weights 私有方法").

`process_batch` now dispatches through the cascade the same way
`run_are` does; the Sprint-4 acceptance performance test
(`test_process_pipeline_100_nodes_under_2s`) stays green (~ms total,
well under the 2s budget).

## Status field physical-location note (carry-over from 12.3)

`skills.status` stays on the `skills` table, not `skill_metadata`.
The step 12.3 close log spelled out the rationale; this step did
not revisit it.

## Files changed

```
sf3/caf/__init__.py                       MODIFIED  (rewrote re-exports)
sf3/caf/weighted_filter.py                NEW       (510 lines, merged body)
sf3/caf/layer1_sparse.py                  DELETED
sf3/caf/layer2_gate.py                    DELETED
sf3/caf/layer3_router.py                  DELETED
sf3/caf/layer4_curriculum.py              DELETED
sf3/caf/pipeline.py                       DELETED
sf3/caf/are_pipeline.py                   DELETED
sf3/caf/weight_formula.py                 DELETED

sf3/cli/are.py                            import path
sf3/factory/lifecycle.py                  import path (2 call sites)
sf3/schema/__init__.py                    import path (1 call site)
sf3/schema/are_report.py                  docstring pointer
sf3/schema/reflect_report.py              docstring pointer
sf3/storage/edge_index.py                 docstring pointer
sf3/papers/mosa.py                        docstring pointer
sf3/papers/seer_attention.py              docstring pointer
sf3/papers/sparge_attn.py                 docstring pointer
sf3/papers/spc_net.py                     docstring pointer

tests/conftest.py                         import path (edge-store reset hook)
tests/integration/conftest.py             import path (edge-store reset hook)
tests/unit/caf/test_are_pipeline.py       import path (3 call sites) + docstrings
tests/unit/caf/test_caf.py                rewritten (probe WeightedFilter, not 4 layers)
tests/unit/factory/test_reflect.py        monkeypatch.setattr target (2 sites)

analysis_runs/step12_5_close_log.md       NEW       (this file)
```

## Tests

* **397/397 green**, `pytest -q` in ~7.7s (was 396; +1 from
  `test_weighted_filter_empty_input_returns_empty_stages` — a
  deliberately-added guard that the new `_compute_weights` returns
  an empty `CascadeStages` on an empty input without tripping any
  index errors).
* **No new mocks.** The test-body rewrites in `test_caf.py` all
  probe the merged `WeightedFilter._compute_weights` directly (same
  fixture builder, same assertions, just a different probing site).
* ruff clean.

## Residual-reference sweep

```
$ grep -rn "from sf3\.caf\.\(are_pipeline\|layer[1-4]_\|pipeline\|weight_formula\)|import sf3\.caf\.\(are_pipeline\|layer\|pipeline\|weight_formula\)" sf3/ tests/ --include="*.py"
(zero hits)
```

Historical docstring prose that still uses the old names was
rewritten to point at `sf3.caf.weighted_filter` everywhere I could
find. The only remaining textual matches are:

* the migration-path note at the top of `weighted_filter.py` (explains
  which old file became which part of the merged body — intentional);
* the `AREReport` field names `layer1_kept` / `layer2_kept` /
  `layer3_routed` / `layer4_curriculum` — those are part of the
  stable JSON contract for `analysis_runs/are_reports/*.json` and
  the ReflectReport embed, so renaming them would be a breaking
  external change.

## Step 12 overall status

```
✓ 12.1  arxiv cleanup + paper modules reworded           (b61808a)
✓ 12.4  README reset + USAGE.md                          (b61808a)
✓ 12.2  split SkillNode god row into 3 physical tables   (aaedfd5)
✓ 12.3  end-to-end integration test + soft-drift fix     (3058b3c)
✓ 12.5  CAF 4-layer → single WeightedFilter              (this commit)
```

Sprint 12 closes with: 7 files deleted, 1 file added, one public
surface replaced with itself (shape preserved), 397 tests green,
ruff clean.
