# Sprint 11 — Scope Draft

Produced at Sprint 10 close (2026-05-08). Same caveat as the Sprint 10
draft: this is a **proposal for the user to react to**, not a
commitment.

## Candidate items (ROI-ordered)

### 1. DAG-aware `reflect --all` ordering (HIGH — deferred from Sprint 10)

**Why**: The edge store is now persistent (Sprint 10.2). Today
`reflect --all` walks `signal_desc` / `score_asc` etc., ignoring
the actual graph topology. With ~10 nodes the difference is in the
noise; once we hit 30+ it'll matter — reflecting an upstream
`depends_on` source before its downstream consumer means the
consumer's next reflect already sees the upstream's R9 + ARE
deltas.

**Surface**:
  - New `--order topo_asc` / `--order topo_desc`. Both pull edges
    from `EdgeIndex.list_by_kind('depends_on')` and produce a
    topological sort over the requested corpus. Cycles fall back
    to `signal_desc` ordering with a warning logged into the batch
    summary.
  - `summary.batch.ordering_source` records which strategy resolved
    the order — useful for post-hoc analysis.

**Effort**: ~1 day. Most of the work is the cycle-handling
fallback + a couple of unit tests with hand-built corpora.

### 2. Multi-provider R9 live coverage (MEDIUM)

**Why**: R9 ships with provider-agnostic sanitise + once-per-optimize
gates, and the OpenAI / Anthropic provider modules exist, but only
DeepSeek has live evidence. A single live smoke per provider
(skipped without secrets) closes the loop.

**Surface**:
  - `.github/workflows/llm-smoke.yml` already supports a
    `model` input. Add a matrix over `{deepseek, openai, anthropic}`
    that skips when the matching provider secret is unset.
  - One `analysis_runs/r9_<provider>_smoke.md` per backend captures
    R9 timing + sanitise pass-rate so we know which providers
    actually round-trip the rewrite prompts cleanly.

**Effort**: ~half a day. Mostly CI scaffolding.

### 3. `sf3 doctor --edges --diff A.dot B.dot` (LOW)

**Why**: The Sprint 10.3 DOT export is great for "what does the
graph look like *now*?" but useless for "what changed since
yesterday?" Two-file diff would give us a colour-coded `red ARW
dropped`, `green ARW grew`, `blue new edge`, `gray dropped` view
without leaving the terminal.

**Surface**:
  - `sf3 doctor --edges --diff <file1> <file2>` parses two DOT
    files (regex on the existing `arw=...` literal is enough),
    emits a third DOT colourised by the deltas.
  - Ships under the same `--dot` flag for the output path.

**Effort**: ~half a day. Minimal parser since our DOT generator
emits a canonical shape.

### 4. Edge `kind` registry pattern (LOW, exploratory)

**Why**: `EdgeKind` is a closed `Literal` of five values today.
If Sprint 11+ wants to add `temporal_after`, `produces`, or
`measures`, we'd need a schema change every time. A small
registry (a la `papers/_registry.py`) lets external modules
declare new kinds without touching `network_edge.py`.

**Surface**:
  - `sf3.schema.network_edge_registry.register_kind(name, ...)`
  - `EdgeKind` becomes `str` with runtime validation against the
    registry; backward-compat for the five existing literals.

**Decision flag**: Only do this if we genuinely add an edge kind
in Sprint 11. Otherwise it's premature flexibility.

### 5. `sf3 doctor --edges --inspect SK-X` (LOW, stretch)

Single-node deep dive: print every edge involving SK-X, both
in-edges and out-edges, sorted by ARW. Useful while debugging
why a specific node isn't gaining signal. Effort: ~2 hours.

## Suggested shipping order

  Sprint 11.1 — #1 (DAG ordering). One large(ish) PR, well-scoped,
                deferred from Sprint 10 so it has accumulated context.
  Sprint 11.2 — #2 (multi-provider live coverage). Mostly CI work,
                low blast radius.
  Sprint 11.3 — #3 (--edges --diff) + #5 (--inspect) if time.
  Sprint 11.X — #4 (kind registry) ONLY if a new edge kind shows
                up organically in 11.1-11.3 work; otherwise punt.

## Out-of-scope for Sprint 11 (explicit)

- **PNG rendering inside `sf3`**. Confirmed in Sprint 10.3 user
  spec: we only emit DOT. Users run `dot -Tpng` themselves.
- **Edge weight learning**. The Sprint 9 ARE pipeline already
  produces ARWs; learning a separate edge weight is out of scope
  until a concrete consumer exists.
- **Distributed edge store**. SQLite covers 100k+ edges easily;
  no concrete need for Redis / Postgres yet.
- **UI / dashboard**. Premature. The DOT pipeline is the current
  visualisation story.

## Questions pending user input

- Is DAG ordering still wanted at the current corpus size (10
  nodes), or do we wait until corpus passes ~30?
- For the multi-provider smoke, OK to use mock fallbacks (so the
  CI job *always* runs even without secrets) or strictly real
  providers (CI job no-ops without secrets)?
- Naming bikeshed for the `--inspect` flag: `--inspect SK-X` vs
  `--node SK-X`?
