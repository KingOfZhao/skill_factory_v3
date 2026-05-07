"""sf3.caf.are_pipeline — Attention-Residual-Engine round (Sprint 9 Step 1).

The ARE round bridges the existing CAF 4-layer pipeline (MoSA × SeerAttention
× SpargeAttn × SPCNet, see :mod:`sf3.caf.pipeline`) with the SkillGraph edges
and the FAISS metaphor RVF revival policy:

1. Run :func:`sf3.caf.pipeline.process_batch` on the input SkillNodes —
   produces the post-curriculum survivor set ``layer4_kept``.
2. For every survivor, compute / refresh ``NetworkEdge.attention_residual_weight``
   between consecutive nodes (ranked by ``signal_weight``); the new weight is
   the Layer 4 normalised position score.
3. For every supplied ``WasteCorpusEntry``, run
   :func:`sf3.rvf.metaphor.scan_metaphor_with_threshold` and surface revival
   counts (short ≥0.72, long ≥0.85).
4. Emit an :class:`AREReport` with all bookkeeping.

The pipeline is **idempotent** — calling it twice on the same input only
updates ``attention_residual_weight`` (no duplicate edges) and re-scans the
same waste against the freshly-grown KG.
"""

from __future__ import annotations

import asyncio
import time
import uuid
from collections.abc import Iterable

from sf3.caf.pipeline import process_batch
from sf3.rvf.metaphor import scan_metaphor_with_threshold
from sf3.schema import (
    AREReport,
    NetworkEdge,
    SkillNode,
    WasteCorpusEntry,
)

# In-process edge store — Sprint 1 ships only the data-class for NetworkEdge,
# so we keep a module-level dict here and let the ``sf3 are`` CLI dump it.
# A real persistent edge index lands in Sprint 10 (skill graph backend).
_EDGE_STORE: dict[tuple[str, str], NetworkEdge] = {}


def _edge_key(source_id: str, target_id: str) -> tuple[str, str]:
    return (source_id, target_id)


def get_edge_store() -> dict[tuple[str, str], NetworkEdge]:
    """Expose the in-process edge store (read-only access for tests / CLI)."""
    return _EDGE_STORE


def reset_edge_store() -> None:
    """Reset the module-level edge store. Useful for tests."""
    _EDGE_STORE.clear()


def _upsert_edge(
    *,
    source: SkillNode,
    target: SkillNode,
    new_arw: float,
    deltas: list[dict],
) -> tuple[bool, bool]:
    """Insert or update an edge. Returns (created, updated)."""
    key = _edge_key(source.id, target.id)
    existing = _EDGE_STORE.get(key)
    if existing is None:
        edge = NetworkEdge(
            edge_id=f"E-{uuid.uuid4().hex[:8].upper()}",
            source_id=source.id,
            target_id=target.id,
            kind="depends_on",
            weight=1.0,
            attention_residual_weight=new_arw,
        )
        _EDGE_STORE[key] = edge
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
        Forwarded to :func:`sf3.caf.pipeline.process_batch`.
    """
    nodes_list = list(nodes)
    waste_list = list(waste or [])

    timing: dict[str, float] = {}

    # ── Layer 1-4 (re-uses existing CAF pipeline) ─────────────────
    t0 = time.perf_counter()
    survivors: list[SkillNode] = asyncio.run(
        process_batch(
            nodes_list,
            t=0,
            top_k=top_k,
            threshold=threshold,
            channels=channels,
            recall_cycle=recall_cycle,
        )
    )
    timing["caf_4layer_ms"] = (time.perf_counter() - t0) * 1000

    # NB: process_batch returns the layer-4 survivor list. We can't recover
    # per-layer counts cheaply (the existing API throws them away), so we
    # report layer4 = len(survivors) and best-effort approximate the others
    # by re-running the lightweight selectors. This keeps the public CAF API
    # stable; a richer per-layer telemetry surface is plan §6.5.2 P2.
    from sf3.caf.layer1_sparse import Layer1Sparse
    from sf3.caf.layer2_gate import Layer2Gate
    from sf3.caf.layer3_router import Layer3Router

    t0 = time.perf_counter()
    l1_kept = len(Layer1Sparse(top_k=top_k).select(nodes_list))
    l2_kept = len(Layer2Gate(threshold=threshold).filter(nodes_list))
    l3_routed_dict = Layer3Router(channels=channels).route(nodes_list)
    l3_routed = sum(len(v) for v in l3_routed_dict.values())
    timing["per_layer_telemetry_ms"] = (time.perf_counter() - t0) * 1000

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
        if result["passes_long_term"]:
            waste_revived_long += 1
            notes.append(
                f"waste {w.waste_id} → long-term revive "
                f"(cos={result['max_similarity']:.3f})"
            )
        elif result["passes_short_term"]:
            waste_revived_short += 1
            notes.append(
                f"waste {w.waste_id} → short-term inject "
                f"(cos={result['max_similarity']:.3f})"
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
