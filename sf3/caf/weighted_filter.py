"""sf3.caf.weighted_filter — single-file Corpus Attention Filter.

Step 12.5 collapses the old 7-file CAF into this one module:

* ``layer1_sparse.py``      → ``WeightedFilter._compute_weights`` (MoSA stage)
* ``layer2_gate.py``        → ``WeightedFilter._compute_weights`` (Seer stage)
* ``layer3_router.py``      → ``WeightedFilter._compute_weights`` (Sparge stage)
* ``layer4_curriculum.py``  → ``WeightedFilter._compute_weights`` (SPC stage)
* ``pipeline.py``           → ``process_batch`` / ``process_pipeline``
* ``are_pipeline.py``       → ``run_are`` + edge write-back helpers
* ``weight_formula.py``     → ``compute_signal_weight``

The external contract is unchanged: :func:`run_are` still returns an
:class:`~sf3.schema.AREReport` with the same field set; :func:`process_batch`
/ :func:`process_pipeline` still take the same kwargs; :func:`compute_signal_weight`
still applies ``base * exp(-t/tau) * boost_factor``.

Internally, both pipelines now converge on a single **strict cascade** —
each layer consumes the previous layer's survivors, so
``len(l1) ≥ len(l2) ≥ len(l3_flat) ≥ len(survivors)``. This is the Sprint-9
ARE design; the Sprint-4 "parallel ensemble" variant was retired because its
asyncio.gather-level parallelism bought nothing with the mock paper routers
and added an invariant (each layer scans the full input) that the ARE
write-back path already does not want.

Storage & idempotency invariants (same as old ``are_pipeline.py``):

* ``_EDGE_STORE`` is a per-process cache of ``EdgeIndex`` (SQLite) rows.
* Each :func:`run_are` call reloads the cache from disk at the top so a
  writer in another process becomes visible without a manual refresh.
* ``_upsert_edge`` with an ARW delta < 1e-9 is a no-op — the SQLite row's
  ``updated_at`` is **not** bumped, so "when was this edge last actually
  changed" stays meaningful for ``doctor --edges``.
"""

from __future__ import annotations

import asyncio
import math
import os
import time
import uuid
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime

from sf3.papers.mosa import MoSARouter
from sf3.papers.seer_attention import SeerGate
from sf3.papers.sparge_attn import SparseRouter
from sf3.papers.spc_net import SPCNet
from sf3.rvf.metaphor import scan_metaphor_with_threshold
from sf3.schema import (
    AREReport,
    NetworkEdge,
    SkillNode,
    WasteCorpusEntry,
)
from sf3.storage.edge_index import EdgeIndex

# ---------------------------------------------------------------------------
# WeightedFilter — merged 4-layer cascade + weight formula
# ---------------------------------------------------------------------------


@dataclass
class CascadeStages:
    """Per-stage view returned by :meth:`WeightedFilter._compute_weights`.

    Kept as a dataclass (not a NamedTuple) so callers can mutate
    ``timing_ms`` in place while the cascade runs.
    """

    l1_mosa: list[SkillNode] = field(default_factory=list)
    l2_seer: list[SkillNode] = field(default_factory=list)
    l3_routed: dict[int, list[SkillNode]] = field(default_factory=dict)
    survivors: list[SkillNode] = field(default_factory=list)
    timing_ms: dict[str, float] = field(default_factory=dict)


class WeightedFilter:
    """Merged 4-layer CAF. One instance per ``run_are`` / ``process_batch`` call.

    The four paper-backed routers (MoSA / Seer / Sparge / SPCNet) are
    constructed once in ``__init__`` so we don't re-instantiate them on every
    ``_compute_weights`` call. The cascade itself is a single linear function.
    """

    def __init__(
        self,
        *,
        top_k: int = 8,
        threshold: float = 0.5,
        channels: int = 4,
        recall_cycle: int = 100,
    ) -> None:
        self.top_k = top_k
        self.threshold = threshold
        self.channels = channels
        self.recall_cycle = recall_cycle
        self._mosa = MoSARouter(k_values={"top_k": top_k})
        self._seer = SeerGate(threshold=threshold)
        self._sparge = SparseRouter(channels=channels)
        self._spc = SPCNet(recall_cycle=recall_cycle)

    # ── Core: the merged cascade ───────────────────────────────────
    def _compute_weights(
        self, nodes: list[SkillNode], *, t: int = 0
    ) -> CascadeStages:
        """Run the 4-layer strict cascade on ``nodes``.

        Each layer consumes the previous layer's survivors:

        1. **MoSA top-k** — keep the top ``self.top_k`` nodes by
           ``signal_weight`` (1-based rank).
        2. **SeerGate threshold** — on whatever stage 1 kept, drop any node
           whose ``signal_weight`` falls below ``self.threshold``.
        3. **Sparge channel routing** — on whatever stage 2 kept, partition
           the ids across ``self.channels`` channels.
        4. **SPCNet curriculum** — flatten stage 3 back into one list,
           sort by ``signal_weight`` descending, and side-effect every
           survivor's ``recall_cycle`` to ``self.recall_cycle``.

        Returns a :class:`CascadeStages` with the per-stage views and
        per-layer timing in milliseconds. Callers that only want the
        final survivor list read ``.survivors``.
        """
        stages = CascadeStages()
        if not nodes:
            return stages

        # Layer 1 — MoSA top-k by signal_weight.
        t0 = time.perf_counter()
        scores = [n.signal_weight for n in nodes]
        idx = self._mosa.select(scores)
        stages.l1_mosa = [nodes[i] for i in idx]
        stages.timing_ms["layer1_mosa_ms"] = (time.perf_counter() - t0) * 1000

        # Layer 2 — SeerGate threshold on stage 1 survivors.
        t0 = time.perf_counter()
        scored = [(n.id, n.signal_weight) for n in stages.l1_mosa]
        kept_ids = {sid for sid, _ in self._seer.filter(scored)}
        stages.l2_seer = [n for n in stages.l1_mosa if n.id in kept_ids]
        stages.timing_ms["layer2_seer_ms"] = (time.perf_counter() - t0) * 1000

        # Layer 3 — Sparge channel routing on stage 2 survivors.
        t0 = time.perf_counter()
        ids = [n.id for n in stages.l2_seer]
        routed_ids = self._sparge.route(ids)
        by_id = {n.id: n for n in stages.l2_seer}
        stages.l3_routed = {
            ch: [by_id[i] for i in id_list] for ch, id_list in routed_ids.items()
        }
        stages.timing_ms["layer3_sparge_ms"] = (time.perf_counter() - t0) * 1000

        # Layer 4 — SPCNet curriculum (flatten + sort + recall_cycle side-effect).
        t0 = time.perf_counter()
        flattened = [n for ch_nodes in stages.l3_routed.values() for n in ch_nodes]
        survivors = sorted(flattened, key=lambda n: -n.signal_weight)
        for n in survivors:
            n.recall_cycle = self._spc.recall_cycle
        # Invoke the paper's own adjust fn so any telemetry it wants to emit
        # (it's a mock today; kept for parity with the pre-merge behaviour).
        self._spc.curriculum_adjust(
            [],  # placeholder — the old Layer4 also passed an empty list here
            [(n.id, n.signal_weight) for n in stages.l2_seer],
            {ch: [n.id for n in lst] for ch, lst in stages.l3_routed.items()},
            t,
        )
        stages.survivors = survivors
        stages.timing_ms["layer4_spc_ms"] = (time.perf_counter() - t0) * 1000
        return stages

    # ── Weight formula — plan §3: base * exp(-t/tau) * boost ───────
    @staticmethod
    def compute_signal_weight(
        node: SkillNode, *, t: int = 0, base: float | None = None
    ) -> float:
        """Plan §3 weight formula (clamped to [0, 1])."""
        base_v = base if base is not None else node.signal_weight
        tau = max(1, int(node.time_decay_tau))
        decay = math.exp(-t / tau)
        return float(min(1.0, max(0.0, base_v * decay * node.boost_factor)))


# ---------------------------------------------------------------------------
# Free-function wrappers — the public API the rest of the codebase imports
# ---------------------------------------------------------------------------


def compute_signal_weight(
    node: SkillNode, *, t: int = 0, base: float | None = None
) -> float:
    """Plan §3 weight formula (module-level convenience wrapper)."""
    return WeightedFilter.compute_signal_weight(node, t=t, base=base)


async def process_batch(
    nodes: list[SkillNode],
    *,
    t: int = 0,
    top_k: int = 8,
    threshold: float = 0.5,
    channels: int = 4,
    recall_cycle: int = 100,
) -> list[SkillNode]:
    """Run the 4-layer cascade on a single batch.

    Signature + return contract match the pre-12.5 ``caf.pipeline.process_batch``
    so every existing call site keeps working. Internally this is a single
    synchronous cascade dispatched via :func:`asyncio.to_thread`.
    """
    if not nodes:
        return []
    filt = WeightedFilter(
        top_k=top_k,
        threshold=threshold,
        channels=channels,
        recall_cycle=recall_cycle,
    )
    stages = await asyncio.to_thread(filt._compute_weights, nodes, t=t)
    return stages.survivors


async def process_pipeline(
    all_nodes: list[SkillNode],
    *,
    batch_size: int = 100,
    queue_depth: int = 1000,
    **kwargs,
) -> list[SkillNode]:
    """Stream-process a large list of nodes in batches.

    Same as the pre-12.5 ``caf.pipeline.process_pipeline`` — the only
    change is the import path.
    """
    if not all_nodes:
        return []
    sem = asyncio.Semaphore(max(1, queue_depth // batch_size))
    batches = [
        all_nodes[i : i + batch_size]
        for i in range(0, len(all_nodes), batch_size)
    ]

    async def _worker(batch: list[SkillNode], t: int) -> list[SkillNode]:
        async with sem:
            return await process_batch(batch, t=t, **kwargs)

    tasks = [_worker(b, t) for t, b in enumerate(batches)]
    out_lists = await asyncio.gather(*tasks)
    return [n for batch in out_lists for n in batch]


# ---------------------------------------------------------------------------
# ARE edge write-back — EdgeIndex + in-memory cache
# ---------------------------------------------------------------------------

# In-process edge cache. Sprint 10.2 promoted the persistence layer to
# :class:`EdgeIndex` (SQLite); the dict below is now a per-process cache
# that ``run_are`` reloads from disk on every call so cross-process writes
# become visible without a manual refresh.
_EDGE_STORE: dict[tuple[str, str], NetworkEdge] = {}
_EDGE_INDEX: EdgeIndex | None = None


def _edge_key(source_id: str, target_id: str) -> tuple[str, str]:
    return (source_id, target_id)


def _get_edge_index() -> EdgeIndex:
    """Lazy-initialise the SQLite-backed EdgeIndex.

    Honours ``SF3_EDGES_PATH`` so unit tests can redirect to ``tmp_path``.
    Cached at module level so the DDL runs once per process.
    """
    global _EDGE_INDEX
    if _EDGE_INDEX is None:
        env = os.environ.get("SF3_EDGES_PATH", "").strip()
        path = env or "~/.skill_factory/edges.sqlite"
        _EDGE_INDEX = EdgeIndex(path=path)
    return _EDGE_INDEX


def _reset_edge_index_for_tests() -> None:
    """Drop the cached EdgeIndex handle. Tests call this between
    ``monkeypatch.setenv("SF3_EDGES_PATH", ...)`` runs.
    """
    global _EDGE_INDEX
    _EDGE_INDEX = None


def _reload_edge_store_from_disk() -> None:
    """Replace ``_EDGE_STORE``'s contents with whatever ``EdgeIndex`` holds.

    Called at the top of :func:`run_are` so a fresh process or a
    cross-process write becomes visible.
    """
    _EDGE_STORE.clear()
    for edge in _get_edge_index().list_all():
        _EDGE_STORE[_edge_key(edge.source_id, edge.target_id)] = edge


def get_edge_store() -> dict[tuple[str, str], NetworkEdge]:
    """Expose the in-process edge cache (read-only access for tests / CLI).

    Returns the *cached* dict only. To pull the current SQLite state
    into the cache first, call :func:`_reload_edge_store_from_disk` or
    run any ``run_are`` round.
    """
    return _EDGE_STORE


def reset_edge_store() -> None:
    """Reset the in-memory edge cache. Does NOT touch SQLite."""
    _EDGE_STORE.clear()


def _upsert_edge(
    *,
    source: SkillNode,
    target: SkillNode,
    new_arw: float,
    deltas: list[dict],
) -> tuple[bool, bool]:
    """Insert or update a ``depends_on`` edge. Returns ``(created, updated)``.

    Sprint 10.2 invariants:

    * a successful upsert flushes immediately to SQLite and bumps
      ``updated_at``;
    * an ARW no-op (|delta| < 1e-9) skips the disk write so the "when was
      this edge last actually changed" signal stays meaningful for
      ``doctor --edges``.
    """
    key = _edge_key(source.id, target.id)
    existing = _EDGE_STORE.get(key)
    now = datetime.utcnow()
    if existing is None:
        edge = NetworkEdge(
            edge_id=f"E-{uuid.uuid4().hex[:8].upper()}",
            source_id=source.id,
            target_id=target.id,
            kind="depends_on",
            weight=1.0,
            attention_residual_weight=new_arw,
            created_at=now,
            updated_at=now,
        )
        _EDGE_STORE[key] = edge
        _get_edge_index().upsert(edge)
        deltas.append(
            {
                "edge_id": edge.edge_id,
                "source_id": source.id,
                "target_id": target.id,
                "before": 0.0,
                "after": new_arw,
            }
        )
        return True, False

    before = existing.attention_residual_weight
    if abs(before - new_arw) < 1e-9:
        return False, False
    existing.attention_residual_weight = new_arw
    existing.updated_at = now
    _get_edge_index().upsert(existing)
    deltas.append(
        {
            "edge_id": existing.edge_id,
            "source_id": source.id,
            "target_id": target.id,
            "before": before,
            "after": new_arw,
        }
    )
    return False, True


def _normalised_positions(nodes: list[SkillNode]) -> dict[str, float]:
    """Map each node id to a [0, 1] score by 1-based descending rank.

    Top-ranked node → 1.0; lowest-ranked → 1/N. Ties broken by node id for
    deterministic ARE rounds (idempotency).
    """
    if not nodes:
        return {}
    ordered = sorted(nodes, key=lambda n: (-n.signal_weight, n.id))
    n = len(ordered)
    return {node.id: 1.0 - i / n for i, node in enumerate(ordered)}


def _harmonic_positions(
    nodes: list[SkillNode],
    prior_edges: list[NetworkEdge],
    *,
    blend: float = 0.6,
) -> dict[str, float]:
    """Topology-aware position scoring (Sprint 16).

    Blends rank-based scores with spectral harmonic centrality from the
    prior edge graph.  When no prior edges exist (cold start), falls back
    to pure rank.

    Parameters
    ----------
    blend
        Weight of harmonic centrality vs rank.  0.0 = pure rank,
        1.0 = pure harmonic. Default 0.6 favours topology.

    Returns dict mapping node_id → score ∈ (0, 1].
    """
    rank_scores = _normalised_positions(nodes)
    if not prior_edges:
        return rank_scores

    from sf3.caf.spectral import SpectralAnalyzer

    sa = SpectralAnalyzer(prior_edges)
    harmonic = sa.harmonic_centrality(steps=10, alpha=0.08)

    # Merge: for nodes present in the harmonic map, blend; otherwise rank.
    merged: dict[str, float] = {}
    for nid, r_score in rank_scores.items():
        h_score = harmonic.get(nid)
        if h_score is not None:
            merged[nid] = blend * h_score + (1.0 - blend) * r_score
        else:
            merged[nid] = r_score

    # Re-normalise to [1/N, 1.0] to match the original contract.
    if not merged:
        return merged
    lo = min(merged.values())
    hi = max(merged.values())
    span = hi - lo
    n = len(nodes)
    if span < 1e-15:
        return rank_scores
    return {
        nid: 1.0 / n + (1.0 - 1.0 / n) * (v - lo) / span
        for nid, v in merged.items()
    }


# ---------------------------------------------------------------------------
# run_are — the public ARE entry point (signature unchanged since Sprint 9)
# ---------------------------------------------------------------------------


def run_are(
    nodes: Iterable[SkillNode],
    waste: Iterable[WasteCorpusEntry] | None = None,
    *,
    top_k: int = 8,
    threshold: float = 0.5,
    channels: int = 4,
    recall_cycle: int = 100,
) -> AREReport:
    """Run one ARE round and emit an :class:`AREReport`.

    Parameters (identical to the pre-12.5 API)
    ------------------------------------------
    nodes
        SkillNodes to feed through the merged 4-layer cascade.
    waste
        Optional WasteCorpusEntry iterable to scan via the metaphor RVF
        threshold lookup (short-term < 7d @ 0.72; long-term ≥ 7d @ 0.85).
        Defaults to no scan when ``None``.
    top_k, threshold, channels, recall_cycle
        Knobs for the four cascade layers.

    The round is **idempotent**: same inputs + same ``signal_weight``
    produce the same ``attention_residual_weight`` so re-runs don't churn
    edges (``edges_created == edges_updated == 0`` on the second run).
    """
    nodes_list = list(nodes)
    waste_list = list(waste or [])

    # Sprint 10.2 — pull persisted edges into the in-memory cache so this
    # round sees the same baseline a previous run (possibly from a different
    # process) committed to disk.
    _reload_edge_store_from_disk()

    # ── Run the merged 4-layer cascade ───────────────────────────
    filt = WeightedFilter(
        top_k=top_k,
        threshold=threshold,
        channels=channels,
        recall_cycle=recall_cycle,
    )
    stages = filt._compute_weights(nodes_list, t=0)
    timing = dict(stages.timing_ms)

    l1_kept = len(stages.l1_mosa)
    l2_kept = len(stages.l2_seer)
    l3_routed = sum(len(ch) for ch in stages.l3_routed.values())
    survivors = stages.survivors

    # ── Edge bookkeeping — write attention_residual_weight ────────
    t0 = time.perf_counter()
    deltas: list[dict] = []
    edges_created = 0
    edges_updated = 0
    edges_visited = 0

    use_dag = os.environ.get("SF3_ARE_DAG", "").strip().lower() in (
        "1", "true", "yes",
    )
    edge_mode = "dag" if use_dag else "path"

    if use_dag and len(survivors) >= 2:
        # ── DAG mode (Sprint 15/16): heat-diffusion influence edges ──
        # Build a temporary SpectralAnalyzer from the existing persisted
        # edges, then run heat diffusion from each survivor to discover
        # pairwise influence.  Create an edge for every pair where the
        # influence score exceeds a minimum threshold.
        from sf3.caf.spectral import SpectralAnalyzer
        from sf3.storage.edge_index import EdgeIndex

        prior_edges = EdgeIndex().list_all()
        sa = SpectralAnalyzer(prior_edges)

        # Sprint 16: use harmonic centrality for ARW scoring when prior
        # graph exists; otherwise fall back to rank-based scoring.
        arw_scores = _harmonic_positions(survivors, prior_edges)

        # For survivors not yet in the prior graph we still want edges,
        # so we fall back to ARW-average for pairs that the spectral
        # analyzer cannot reach.
        _INF_THRESHOLD = 0.01  # Minimum heat-diffusion influence to create an edge
        ranked = sorted(survivors, key=lambda n: (-n.signal_weight, n.id))

        for src in ranked:
            if sa.num_nodes > 0 and src.id in sa._nodes:  # noqa: SLF001
                heat = sa.heat_diffusion(src.id, steps=10, alpha=0.08)
            else:
                heat = {}
            for tgt in ranked:
                if tgt.id == src.id:
                    continue
                influence = heat.get(tgt.id, 0.0)
                if influence >= _INF_THRESHOLD:
                    edges_visited += 1
                    new_arw = influence * (arw_scores[src.id] + arw_scores[tgt.id]) / 2.0
                    created, updated = _upsert_edge(
                        source=src, target=tgt, new_arw=new_arw, deltas=deltas,
                    )
                    edges_created += int(created)
                    edges_updated += int(updated)
                elif (arw_scores[src.id] + arw_scores[tgt.id]) / 2.0 > 0.5:
                    # Fallback: high-ARW pair not yet in the graph — seed edge
                    edges_visited += 1
                    new_arw = (arw_scores[src.id] + arw_scores[tgt.id]) / 2.0
                    created, updated = _upsert_edge(
                        source=src, target=tgt, new_arw=new_arw, deltas=deltas,
                    )
                    edges_created += int(created)
                    edges_updated += int(updated)
    else:
        # ── Path mode (legacy): consecutive linear chain ──────────
        arw_scores = _normalised_positions(survivors)
        ranked = sorted(survivors, key=lambda n: (-n.signal_weight, n.id))
        for src, tgt in zip(ranked, ranked[1:], strict=False):
            edges_visited += 1
            new_arw = (arw_scores[src.id] + arw_scores[tgt.id]) / 2.0
            created, updated = _upsert_edge(
                source=src, target=tgt, new_arw=new_arw, deltas=deltas
            )
            edges_created += int(created)
            edges_updated += int(updated)
    timing["edge_writeback_ms"] = (time.perf_counter() - t0) * 1000

    # ── Metaphor RVF threshold scan (NLP-layer revival) ───────────
    t0 = time.perf_counter()
    waste_revived_short = 0
    waste_revived_long = 0
    notes: list[str] = []
    for w in waste_list:
        result = scan_metaphor_with_threshold(w)
        if not result["passes"]:
            continue
        cos = result["max_similarity"]
        thr = result["applied_threshold"]
        age = result["age_days"]
        if result["is_aged"]:
            waste_revived_long += 1
            notes.append(
                f"waste {w.waste_id} → long-term revive "
                f"(age={age}d, cos={cos:.3f}≥{thr})"
            )
        else:
            waste_revived_short += 1
            notes.append(
                f"waste {w.waste_id} → short-term inject "
                f"(age={age}d, cos={cos:.3f}≥{thr})"
            )
    timing["metaphor_scan_ms"] = (time.perf_counter() - t0) * 1000

    # Cap top-50 weight deltas (largest |after - before|).
    deltas.sort(key=lambda d: abs(d["after"] - d["before"]), reverse=True)

    return AREReport(
        inputs=len(nodes_list),
        layer1_kept=l1_kept,
        layer2_kept=l2_kept,
        layer3_routed=l3_routed,
        layer4_curriculum=len(survivors),
        edge_mode=edge_mode,
        edges_visited=edges_visited,
        edges_created=edges_created,
        edges_updated=edges_updated,
        waste_scanned=len(waste_list),
        waste_revived_short=waste_revived_short,
        waste_revived_long=waste_revived_long,
        timing_ms={k: round(v, 3) for k, v in timing.items()},
        notes=notes,
        weight_deltas=deltas[:50],
    )
