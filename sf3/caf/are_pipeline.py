"""sf3.caf.are_pipeline — Attention-Residual-Engine round (Sprint 9 Step 1).

The ARE round runs a **real** sparse-routing cascade against the existing
four CAF papers and writes attention residuals back to SkillGraph edges::

    nodes ─MoSA(top-k)─▶ nodes_1 ─Seer(gate)─▶ nodes_2
           ─Sparge(channels)─▶ nodes_3 ─SPC(curriculum)─▶ survivors
           ─▶ NetworkEdge.attention_residual_weight

Each later layer consumes the survivors of the previous one — so
``len(nodes_1) ≥ len(nodes_2) ≥ len(nodes_3) ≥ len(survivors)``. The
``sf3.caf.pipeline.process_batch`` helper is kept untouched (it implements
the Sprint-4 "parallel + AND" ensemble used elsewhere) — ARE bypasses it
to land the cascade design without breaking that ensemble's other callers.

For every supplied :class:`WasteCorpusEntry`, the round also calls
:func:`sf3.rvf.metaphor.scan_metaphor_with_threshold` with **age-gated**
thresholds (fresh < 7 days → 0.72, aged ≥ 7 days → 0.85).

The pipeline is **idempotent**: same inputs, same ``signal_weight`` → same
``attention_residual_weight`` → no edge churn on a re-run.
"""

from __future__ import annotations

import os
import time
import uuid
from collections.abc import Iterable
from datetime import datetime

from sf3.caf.layer1_sparse import Layer1Sparse
from sf3.caf.layer2_gate import Layer2Gate
from sf3.caf.layer3_router import Layer3Router
from sf3.caf.layer4_curriculum import Layer4Curriculum
from sf3.rvf.metaphor import scan_metaphor_with_threshold
from sf3.schema import (
    AREReport,
    NetworkEdge,
    SkillNode,
    WasteCorpusEntry,
)
from sf3.storage.edge_index import EdgeIndex

# In-process edge store — a per-run scratch cache. Sprint 10.2 promotes
# the persistent layer to ``EdgeIndex`` (sf3.storage.edge_index); the dict
# below is now a *cache* of that table for the current run_are call only.
# It is reloaded from SQLite at the start of every run_are so writes from a
# different process become visible without needing a manual refresh.
_EDGE_STORE: dict[tuple[str, str], NetworkEdge] = {}
_EDGE_INDEX: EdgeIndex | None = None


def _edge_key(source_id: str, target_id: str) -> tuple[str, str]:
    return (source_id, target_id)


def _get_edge_index() -> EdgeIndex:
    """Lazy-initialise the SQLite-backed EdgeIndex.

    The path can be overridden via the ``SF3_EDGES_PATH`` env var, which
    is what unit tests do to redirect to ``tmp_path``. ``EdgeIndex`` is
    cached at module level so we don't re-run the DDL on every upsert.
    """
    global _EDGE_INDEX
    if _EDGE_INDEX is None:
        env = os.environ.get("SF3_EDGES_PATH", "").strip()
        path = env or "~/.skill_factory/edges.sqlite"
        _EDGE_INDEX = EdgeIndex(path=path)
    return _EDGE_INDEX


def _reset_edge_index_for_tests() -> None:
    """Drop the cached EdgeIndex handle so the next call re-reads
    ``SF3_EDGES_PATH``. Tests call this between monkeypatch.setenv runs.
    """
    global _EDGE_INDEX
    _EDGE_INDEX = None


def _reload_edge_store_from_disk() -> None:
    """Replace _EDGE_STORE's contents with whatever EdgeIndex holds.

    Called at the top of run_are so a fresh process or a cross-process
    write becomes visible.
    """
    _EDGE_STORE.clear()
    for edge in _get_edge_index().list_all():
        _EDGE_STORE[_edge_key(edge.source_id, edge.target_id)] = edge


def get_edge_store() -> dict[tuple[str, str], NetworkEdge]:
    """Expose the in-process edge store (read-only access for tests / CLI).

    Note: returns the *cached* dict only. To pull the current SQLite
    state into the cache first, call :func:`_reload_edge_store_from_disk`
    or run any ``run_are`` round.
    """
    return _EDGE_STORE


def reset_edge_store() -> None:
    """Reset the in-memory edge cache. Does NOT touch SQLite — tests that
    need a clean SQLite should override ``SF3_EDGES_PATH`` to a tmp file.
    """
    _EDGE_STORE.clear()


def _upsert_edge(
    *,
    source: SkillNode,
    target: SkillNode,
    new_arw: float,
    deltas: list[dict],
) -> tuple[bool, bool]:
    """Insert or update an edge. Returns (created, updated).

    Sprint 10.2: every successful upsert is immediately flushed to the
    SQLite-backed :class:`EdgeIndex` and bumps ``updated_at``. ARW
    no-ops (delta < 1e-9) skip the disk write — they would have been
    rejected by the in-memory equality check anyway and skipping the
    timestamp update keeps "when was this edge last actually changed?"
    semantically meaningful.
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

    Top-ranked node ➜ 1.0; lowest-ranked ➜ 1/N. Ties broken by node id for
    deterministic ARE rounds (idempotency).
    """
    if not nodes:
        return {}
    ordered = sorted(nodes, key=lambda n: (-n.signal_weight, n.id))
    n = len(ordered)
    return {node.id: 1.0 - i / n for i, node in enumerate(ordered)}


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

    Parameters
    ----------
    nodes
        SkillNodes to feed through the CAF 4-layer pipeline.
    waste
        Optional WasteCorpusEntry iterable to scan via the metaphor RVF
        threshold lookup. Defaults to no scan when ``None``.
    top_k, threshold, channels, recall_cycle
        Knobs for the four cascade layers (MoSA top_k / Seer threshold /
        Sparge channels / SPC recall_cycle).
    """
    nodes_list = list(nodes)
    waste_list = list(waste or [])

    # Sprint 10.2: pull persisted edges into the in-memory cache so this
    # round's _upsert_edge calls see the same baseline a previous run
    # (possibly from a different process) committed to disk.
    _reload_edge_store_from_disk()

    timing: dict[str, float] = {}

    # ── Real cascade: each layer consumes the previous layer's output ─────
    # Layer 1 (MoSA): top-k by signal_weight from the full input.
    t0 = time.perf_counter()
    nodes_1 = Layer1Sparse(top_k=top_k).select(nodes_list)
    timing["layer1_mosa_ms"] = (time.perf_counter() - t0) * 1000

    # Layer 2 (SeerAttention): gate threshold on whatever Layer 1 kept.
    t0 = time.perf_counter()
    nodes_2 = Layer2Gate(threshold=threshold).filter(nodes_1)
    timing["layer2_seer_ms"] = (time.perf_counter() - t0) * 1000

    # Layer 3 (SpargeAttn): channel routing on whatever Layer 2 kept.
    t0 = time.perf_counter()
    routed = Layer3Router(channels=channels).route(nodes_2)
    nodes_3 = [n for ch_nodes in routed.values() for n in ch_nodes]
    l3_routed = len(nodes_3)
    timing["layer3_sparge_ms"] = (time.perf_counter() - t0) * 1000

    # Layer 4 (SPCNet): curriculum on the cascade survivors.
    # Pass nodes_3 as all three list/dict args so the existing
    # Layer4Curriculum.curriculum_adjust intersection is a no-op (since
    # nodes_3 ⊆ nodes_2 ⊆ nodes_1 by construction in this cascade).
    t0 = time.perf_counter()
    survivors = Layer4Curriculum(recall_cycle=recall_cycle).curriculum_adjust(
        nodes_3, nodes_3, {0: nodes_3}, t=0
    )
    timing["layer4_spc_ms"] = (time.perf_counter() - t0) * 1000

    l1_kept = len(nodes_1)
    l2_kept = len(nodes_2)

    # ── Edge bookkeeping (write attention_residual_weight) ────────
    t0 = time.perf_counter()
    deltas: list[dict] = []
    arw_scores = _normalised_positions(survivors)
    edges_created = 0
    edges_updated = 0
    edges_visited = 0
    # Connect consecutive survivors (ranked) with `depends_on` edges. The
    # ARE weight on each edge is the average of source / target ARW scores.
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

    # ── Metaphor RVF threshold scan (NLP layer revival) ───────────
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
