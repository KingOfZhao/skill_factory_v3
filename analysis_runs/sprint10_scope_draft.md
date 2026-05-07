# Sprint 10 — Scope Draft

Produced at Sprint 9 close (2026-05-07). This is a **draft for the
user to react to**, not a commitment. Shape, priority, and ordering
all still up for discussion.

## Candidate items (ordered by my current judgement of ROI)

### 1. `pin:content` tag mechanism (HIGH — inherited from Sprint 9)

**Why**: R9 rewrote SK-SF3-META's Chinese narrative into English on
its first reflect. The user reverted manually via
`register-meta --force`. Root cause: R9 has no concept of "hands off
this content." The meta-skill should declare `pin:content` once, and
every R9 invocation across the codebase must honour it.

**Surface**:
  - `sf3.factory.llm_rewriter.propose_content_rewrite(node)`: early
    return when `"pin:content" in node.tags`.
  - `sf3.factory.meta_skill.META_TAGS`: add `"pin:content"` so
    SK-SF3-META is pinned by default.
  - Unit test: `propose_content_rewrite` called on a
    `pin:content`-tagged node returns None and never touches the
    LLM provider.
  - Counterpart pin for `pre/post` (`pin:pre_post`) is cheap to add
    at the same time — recommend doing both in one PR.

**Effort**: ~1 afternoon. One new tag, two guard clauses, two tests.

### 2. Edge store persistence (HIGH)

**Why**: Today `_EDGE_STORE` is a module-level dict that dies with
the Python process. `sf3 are run` from one shell can't see ARW
written by `sf3 skill reflect` in another shell. Sprint 9 Step 3
smoke point 2 worked because it stayed in-process.

**Surface**:
  - `sf3/storage/edge_index.py` — SQLite table `network_edges`
    mirroring `NetworkEdge` fields + `(source_id, target_id, kind)`
    unique constraint.
  - Replace `_EDGE_STORE` dict with a thin read-through cache over
    the new table. Keep the in-memory dict for hot-path ARW upserts
    inside one run_are round; flush at the end.
  - Migration: initial population from whatever's in memory at upgrade
    time is fine (no prior persistence).
  - CLI surface stays unchanged; the "same corpus → 0 updates" noop
    invariant continues to hold because `_upsert_edge`'s 1e-9 gate
    still applies per-process.

**Effort**: 1-2 days. Touches are_pipeline + a new storage module +
a migration path.

### 3. `reflect --all` DAG-aware ordering (MEDIUM)

**Why**: Right now the batch picks by `signal_weight` or
`validation_score`; it has no idea of edges. If A depends_on B, we'd
want to reflect B first so A's subsequent ARE round sees B's updates.

**Surface**:
  - New `--order topo_desc` / `--order topo_asc` that uses the edge
    store to produce a topological sort.
  - Add a `batch.ordering_source: str` field to the summary so the
    markdown report explains the ordering regime in human terms.

**Effort**: depends on Sprint 10 item #2. If edge store is
persisted, ~half a day; if not, we're still reading the in-process
dict and the topological sort is only useful inside a single
invocation of `--all`.

### 4. Per-R9-call timing in the batch summary (LOW)

**Why**: Step 3.5 deep-llm live showed 149s for 3 nodes. We can only
infer the split between content and pre/post rule latency from
duration arithmetic. Would be nice to have `r9_timing: {rule:
duration_ms}` in `ReflectReport` for at-a-glance audit.

**Surface**:
  - Instrument `propose_content_rewrite` / `propose_prepost_rewrite`
    with `time.perf_counter` and tack the result onto the
    `PatchProposal` as a new field.
  - Thread through to ReflectReport → summary.md.

**Effort**: one afternoon once the timing field is in PatchProposal.

### 5. `sf3 doctor --edges` audit (LOW, stretch)

**Why**: The more SkillNodes we add, the harder it gets to eyeball
the ARE network. A `sf3 doctor --edges` that prints a Graphviz DOT
file + a short "top-K edges by ARW" table would be a nice reality-
check before bigger refactors.

**Effort**: one afternoon.

## Suggested shipping order

  Sprint 10.1 — #1 (pin:content) + #4 (timing). Small, safe,
                 user-visible improvements. Closes the R9/meta
                 incident properly.
  Sprint 10.2 — #2 (edge persistence). Largest piece; unlocks #3.
  Sprint 10.3 — #3 (DAG ordering) + #5 (doctor --edges) if time.

## Out-of-scope for Sprint 10 (explicit)

- Multi-provider R9 (beyond DeepSeek). The once-per-optimize gate
  plus the sanitise gate are provider-agnostic; we just haven't
  exercised OpenAI / Anthropic code paths. Push to Sprint 11.
- UI / dashboard. Still too early.
- Distributed edge store (Redis, etc.). Single-node SQLite is
  sufficient for the foreseeable node count.

## Questions pending user input

- Is `pin:content` the right name, or prefer `no_r9_content`?
- For edge persistence: should we denormalise `kind` into a separate
  column for indexing, or keep it as `TEXT` and rely on full-table
  scans (SkillNode count is small)?
- Is #3 (DAG ordering) worth it given batch reflects are normally
  small (<20 nodes)?
