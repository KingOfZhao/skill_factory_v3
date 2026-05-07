# Sprint 10.3 — `sf3 doctor --edges` (live log)

**Date**: 2026-05-08
Pre-existing `~/.skill_factory/edges.sqlite` from Sprint 10.2 with 2 rows
(SK-FIGMA-FLUTTER-V3-MONO ──▶ SK-SF3-META and SK-SF3-META ──▶
SK-FIGMA-FLUTTER-V3-ASSET).

## Goals

* Make the persisted edge store legible *without* spinning up the ARE
  pipeline. A user should be able to ask "what does my skill graph
  look like right now?" and get back a Graphviz DOT plus a top-K-by-ARW
  table.
* Use the Sprint 10.2 `updated_at` field so the visualisation can show
  freshness without a separate audit log.
* No `graphviz` Python dependency — `sf3` only writes DOT, the user
  runs `dot -Tpng` themselves if they want a raster image.

## CLI surface

```
sf3 doctor --edges
              [--top-k N]              (default 10)
              [--min-arw FLOAT]        (default 0.0; filters DOT + table)
              [--dot PATH]             (default analysis_runs/edge_graphs/edges-<ISO>.dot)
              [--json]                 (machine-readable output)
```

Locked with the user (2026-05-08):

* **Node label** — `SK-ID\nscore=0.91\nlock:content` (the lock line
  is omitted when no `lock:*` tag is present; multiple locks render
  in priority order `content / pre / post`).
* **Edge label** — `arw=0.83\nupdated=2026-05-07` (date-only).
* **DOT artefacts are gitignored** — `analysis_runs/edge_graphs/` and
  `analysis_runs/edge_graphs/edges-*.dot` were added to `.gitignore`.

## Code summary

* `sf3/factory/edge_doctor.py` (new):
  - `_dot_escape` — DOT label escaping (`\` / `"` / newline).
  - `_node_lock_summary` — sorted lock tags in priority order.
  - `render_node_label(node)` / `render_edge_label(edge)` — pure-fn
    label producers, easy to unit-test.
  - `render_edges_dot(edges, nodes, *, min_arw=0.0)` — full DOT
    document.
  - `top_k_arw_table(edges, *, top_k=10, min_arw=0.0)` — sorted
    descending, capped at `K`, dict shape ready for JSON / rich.

* `sf3/cli/doctor.py`:
  - new `--edges / --top-k / --min-arw / --dot` flags routed to
    `_run_edges_check`.
  - `_run_edges_check`: reads `EdgeIndex().list_all()` and
    `SQLiteIndex().list_all()`, writes DOT, prints top-K (or JSON).

* `sf3/storage/sqlite_index.py`:
  - new `SQLiteIndex.list_all()` — needed so the DOT renderer can
    look up `validation_score` + `lock:*` tags for every node.

* `.gitignore`:
  - `analysis_runs/edge_graphs/` + `edges-*.dot` patterns.

## Tests added (+12, 316 → 328)

`tests/unit/factory/test_edge_doctor.py`:

  - DOT escape: `"`, `\\`, newline.
  - Node label: basic, with `lock:content`, with all three locks
    (priority order).
  - Edge label: date-only, no time component.
  - Graph: digraph header + Helvetica defaults + per-node + per-edge
    labels.
  - `min_arw` filter: orphan nodes from filtered edges drop out.
  - Unknown nodes: edge references id we don't have a SkillNode for →
    falls back to the bare id label.
  - `top_k_arw_table`: descending sort, K cap, min_arw filter, row
    shape.

Pre-flight: 328 passed in 7.22s, ruff clean.

## Live verification

```
$ sf3 doctor --edges
─── sf3 doctor --edges ─────────────────────────────────
 2 / 2 edges (≥ ARW 0.00)
[✓] DOT written : analysis_runs/edge_graphs/edges-20260507T233313.dot
 render with : dot -Tpng edges-20260507T233313.dot -o edges.png
 node count  : 3
 top-10      :
    1. arw=0.8333  SK-FIGMA-FLUTTER-V3-MONO -> SK-SF3-META  updated=2026-05-07  (depends_on)
    2. arw=0.5000  SK-SF3-META              -> SK-FIGMA-FLUTTER-V3-ASSET  updated=2026-05-07  (depends_on)
```

Generated DOT:

```dot
digraph SkillNetwork {
  rankdir=LR;
  node [shape=box, fontname="Helvetica"];
  edge [fontname="Helvetica", fontsize=10];
  "SK-FIGMA-FLUTTER-V3-ASSET" [label="SK-FIGMA-FLUTTER-V3-ASSET\nscore=0.89"];
  "SK-FIGMA-FLUTTER-V3-MONO"  [label="SK-FIGMA-FLUTTER-V3-MONO\nscore=0.82"];
  "SK-SF3-META"               [label="SK-SF3-META\nscore=0.91\nlock:content"];
  "SK-FIGMA-FLUTTER-V3-MONO" -> "SK-SF3-META"               [label="arw=0.83\nupdated=2026-05-07"];
  "SK-SF3-META"              -> "SK-FIGMA-FLUTTER-V3-ASSET" [label="arw=0.50\nupdated=2026-05-07"];
}
```

Notice **`SK-SF3-META` carries `lock:content` directly in the label** —
that's the Sprint 10.1 tag surfacing in the visualisation. A skill
graph reader can tell at a glance which nodes are R9-protected.

`--min-arw` filter check:

| invocation | edge_count_after_filter |
|---|---:|
| (no filter)        | 2 |
| `--min-arw 0.7`    | 1 (only the 0.83 edge survives) |
| `--min-arw 0.99`   | 0 (`top_edges: []`, "no edges survived" warning) |

`--json` mode emits a compact dict suitable for piping into `jq` /
downstream tooling.

## Verification at commit time

  ruff check sf3 tests       → All checks passed!
  pytest -q                  → 328 passed in 7.22s   (+12 new tests)
  live `sf3 doctor --edges`  → 2 / 2 edges, DOT written, table printed
  `--min-arw` filter         → 0.0 → 2; 0.7 → 1; 0.99 → 0  ✓
  `--json` output            → matches the documented schema
  graphviz                   → not installed locally; user runs
                                `dot -Tpng` themselves (per spec)

The Sprint 10.3 stretch is now also complete — Sprint 10 ships
`lock:*` + R9 timing + persistent edges + `doctor --edges`.
