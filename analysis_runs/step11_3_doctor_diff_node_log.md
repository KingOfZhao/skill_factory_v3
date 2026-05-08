# Sprint 11.3 — `doctor --edges --diff` + `doctor --node SK-X` (close log)

**Goal**: surface ARE-store changes between runs (added / removed /
weight_up / weight_down) and let the operator drill into a single
node's neighbourhood without writing a DOT and rendering it externally.

## What landed

### `sf3 doctor --edges --diff`
- Every `--edges` run now writes a sidecar JSON snapshot beside the
  DOT (`edges-<ISO>.json`). The JSON is the structured equivalent of
  the DOT — one entry per edge, with `edge_id`, `source_id`,
  `target_id`, `kind`, `attention_residual_weight`, `updated_at`.
- `--diff` finds the most recent prior `edges-*.json` (excluding the
  one we're about to write), classifies every edge against it, and
  renders the result.

**Diff classes** (sorted in this order):
- `added` — new edge_id ⇒ green `+`
- `removed` — edge_id gone ⇒ red `-`
- `weight_up` — same edge, ARW increased ⇒ green `+`
- `weight_down` — same edge, ARW decreased ⇒ red `-`
- `unchanged` — hidden by default; summarised as `(N unchanged)` or
  fully listed via `--show-unchanged`

**Colour heuristic**: ANSI escapes when `sys.stdout.isatty()` is true
AND `NO_COLOR` is unset; otherwise pure ASCII `+`/`-` sigils. The
sigil set is identical between the two modes so a no-colour reader
gets the gist.

**Sample line** (no-colour mode):
```
+ E-121DE913      arw=0.7375 -> 0.9375  (+0.2000)   SK-FIGMA-FLUTTER-V3-MONO -> SK-SF3-META  (depends_on, weight_up)
```

**Baseline path**: when no prior JSON exists in
`analysis_runs/edge_graphs/`, `--diff` warns "this run is the baseline;
re-run --edges --diff after the next ARE round" and exits cleanly.

### `sf3 doctor --node SK-X`
- Loads the SkillNode + every edge whose source or target is the
  node, splits into upstream (in-edges) and downstream (out-edges),
  sorts by ARW desc with `edge_id` asc tie-break, caps each list at
  `--top-k` (default 10) and surfaces the truncated remainder as
  `... and N more`.
- Prints `validation_score`, `signal_weight`, and `tags` in the
  header so the operator sees the node's own health alongside its
  neighbourhood.
- `--json` returns the same data structured for piping.
- Unknown id ⇒ `[!] unknown SkillNode id: ...` and exit 1.

**Upstream / downstream convention** (locked in
`sf3/factory/node_inspector.py` docstring): graph-arrow direction.
That is: in-edge ⇒ "upstream of SK-Y", out-edge ⇒ "downstream of
SK-Y". For `kind=depends_on` this means "upstream" lists nodes that
depend on SK-Y; the renderer prints the edge `kind` on every line so
a reader can re-derive semantic direction if needed.

### Hardening

- Timestamp in the auto-generated DOT/JSON path is now millisecond
  precision (`%Y%m%dT%H%M%S` + `microsecond // 1000`). Two
  invocations within the same wall-clock second no longer overwrite
  each other's snapshots — caught during live verify when a back-to-
  back `--edges` then `--edges --diff` collided on
  `edges-20260508T013520.dot/json`.
- `.gitignore` extended to also exclude `edges-*.json`.

## Modules touched

```
sf3/cli/doctor.py                       +  --diff / --show-unchanged / --node flags
                                         +  _run_edges_check now writes JSON snapshot
                                            and (optionally) renders diff
                                         +  _run_node_check (new)
sf3/factory/edge_doctor.py              +  snapshot_to_dict / load_snapshot
                                         +  find_latest_snapshot
                                         +  diff_edges (5 classes, deterministic order)
                                         +  render_diff_terminal (color + ASCII fallback)
sf3/factory/node_inspector.py (new)     NodeInspection dataclass, inspect_node,
                                         to_dict, render_node_inspection
.gitignore                              +  analysis_runs/edge_graphs/edges-*.json
```

## Tests

- `tests/unit/factory/test_edge_doctor.py` — extended with
  Sprint 11.3 sections: snapshot round-trip,
  `find_latest_snapshot` (none / empty / lex-last / exclude-self),
  `diff_edges` for added / removed / weight_up / weight_down /
  unchanged + sort-order assertion, `render_diff_terminal`
  no-colour sigils + ANSI escapes + unchanged summary +
  `--show-unchanged` + empty input + delta formatting.
- `tests/unit/factory/test_node_inspector.py` (new) — unknown
  node ⇒ None, in/out separation, ARW desc with `edge_id` asc
  tie-break, top-K cap with `more` count, no-edges fixture,
  one-direction fixture, `to_dict` shape, render covers
  validation_score / signal_weight / tags / `(none)` placeholder /
  `... and N more` truncation badge / edge order, frozen dataclass.

`pytest -q` → **373 passed** (was 344, +29).
`ruff check sf3 tests` clean.

## Live verification

Production edge store: 7 `depends_on` edges
(`MONO -> META -> ASSET -> PIXDIFF -> URLP -> XLATE -> 28A57450 -> 3D1B203F`).

```
[1] sf3 doctor --edges                      # write baseline JSON
    -> edges-20260508T013602626.json (7 edges)

[2] sf3 doctor --edges --diff               # rerun, no real changes
    -> diff vs edges-20260508T013602626.json
       (7 unchanged, --show-unchanged to expand)

[3] sf3 skill reflect --all --order topo_asc
    -> Σ Δ score = 0.0  (idempotent on stable corpus)

[4] sf3 doctor --edges --diff               # ARE re-ran but no flips
    -> diff vs edges-20260508T013603975.json
       (7 unchanged, --show-unchanged to expand)

[demo] hand-craft a doctored baseline (lower one ARW, raise another,
       inject a phantom edge) to surface every diff class:
    NO_COLOR=1 sf3 doctor --edges --diff
    -> - E-PHANTOM     arw=0.4242                      ... (depends_on, removed)
       + E-121DE913    arw=0.7375 -> 0.9375  (+0.2000) ... (depends_on, weight_up)
       - E-1BF0CE2A    arw=0.7875 -> 0.6875  (-0.1000) ... (depends_on, weight_down)
       (5 unchanged, --show-unchanged to expand)

[5] sf3 doctor --node SK-SF3-META
    SkillNode SK-SF3-META
      validation_score : 0.910
      signal_weight    : 0.900
      tags             : domain:meta/self, kind:orchestrator,
                         lock:content, ...
      Upstream (in-edges, top 1 by ARW desc):
        arw=0.9375  E-121DE913  SK-FIGMA-FLUTTER-V3-MONO -> SK-SF3-META
                    (depends_on, updated=2026-05-08)
      Downstream (out-edges, top 1 by ARW desc):
        arw=0.8125  E-20E2E576  SK-SF3-META -> SK-FIGMA-FLUTTER-V3-ASSET
                    (depends_on, updated=2026-05-08)

[6] sf3 doctor --node SK-DOES-NOT-EXIST
    [!] unknown SkillNode id: SK-DOES-NOT-EXIST   (exit 1)

[7] sf3 doctor --node SK-SF3-META --json
    -> structured top/more shape, ready for jq
```

The doctored baseline + its `.live_unchanged_backup` were removed at
the end of the verify; only the legitimate live snapshots survive.
ARE store untouched throughout (verified by comparing live JSON to
the unchanged backup before deletion).

## Caveats / followups

- ARE is idempotent on a stable corpus — running `reflect --all` does
  NOT by itself produce visible diffs. Real diffs will land when
  upstream skill content / scores actually change between runs. The
  doctored-baseline demo above is the "synthetic" verification path.
- `find_latest_snapshot` lex-sorts on filename. With the new
  millisecond suffix this still works because a 15-char name (legacy
  `YYYYmmddTHHMMSS`) sorts before any 18-char name with the same
  prefix (since `.` < any digit). Old snapshots from Sprint 10.3 are
  treated as the oldest possible baseline, which is correct.
- Terminal renderer is "good-enough plain ANSI", not Rich. If the
  doctor output ever needs tables / panels we can swap in the same
  Rich infrastructure used elsewhere; the pure helpers
  (`diff_edges` / `inspect_node`) don't care.

## Sprint 11 status after 11.3

| Item | Status |
|---|---|
| 11.1 DAG-aware reflect ordering | ✓ done (commit `bba3a3d`) |
| 11.2 multi-provider R9 smoke | skipped (user: only one live provider — DeepSeek; revisit when a second one is needed) |
| 11.3 doctor --edges --diff + --node | ✓ done (this commit) |
| edge kind registry pattern | skipped (user: wait until a real new kind shows up) |

Per the user's plan, the next phase is an **observation period** —
Sprint 10 + 11 added meta_skill / lock:* tags / EdgeIndex /
doctor --edges (+ diff) / DAG ordering / --node, all of which need a
few real ARE rounds to settle before more code lands.
