"""Property tests for SpectralAnalyzer (step 13.2).

Tests the mathematical guarantees of the graph Laplacian:
- Laplacian row sums are zero
- Heat diffusion conserves total heat
- Connected components are a valid partition
- Algebraic connectivity ≥ 0
"""

from __future__ import annotations

from datetime import datetime

from hypothesis import given, settings
from hypothesis import strategies as st

from sf3.caf.spectral import SpectralAnalyzer
from sf3.schema.network_edge import NetworkEdge

# ---------------------------------------------------------------------------
# Strategies
# ---------------------------------------------------------------------------

_NODE_IDS = st.text(
    alphabet=st.characters(whitelist_categories=("L", "N")),
    min_size=2,
    max_size=8,
)

_WEIGHT = st.floats(min_value=0.01, max_value=1.0)


@st.composite
def edge_lists(draw: st.DrawFn) -> list[NetworkEdge]:
    """Generate a list of random NetworkEdges."""
    n_edges = draw(st.integers(min_value=1, max_value=15))
    edges = []
    now = datetime.utcnow()
    for i in range(n_edges):
        src = draw(_NODE_IDS)
        tgt = draw(_NODE_IDS.filter(lambda x, s=src: x != s))
        w = draw(_WEIGHT)
        arw = draw(_WEIGHT)
        edges.append(
            NetworkEdge(
                edge_id=f"E-{i}-{src[:3]}{tgt[:3]}",
                source_id=src,
                target_id=tgt,
                kind="depends_on",
                weight=w,
                attention_residual_weight=arw,
                created_at=now,
                updated_at=now,
            )
        )
    return edges


# ---------------------------------------------------------------------------
# Laplacian row sum = 0
# ---------------------------------------------------------------------------


@given(edges=edge_lists())
@settings(max_examples=100)
def test_laplacian_row_sum_zero(edges: list[NetworkEdge]) -> None:
    """L·1 = 0: every row of the Laplacian sums to zero."""
    sa = SpectralAnalyzer(edges)
    for nid in sa.node_ids:
        row = sa.laplacian_row(nid)
        total = sum(row.values())
        assert abs(total) < 1e-10, f"Row sum for {nid} = {total}"


# ---------------------------------------------------------------------------
# Heat diffusion conserves total heat
# ---------------------------------------------------------------------------


@given(edges=edge_lists())
@settings(max_examples=80)
def test_heat_conservation(edges: list[NetworkEdge]) -> None:
    """Total heat is conserved: Σ x(t) ≈ 1 after diffusion."""
    sa = SpectralAnalyzer(edges)
    if sa.num_nodes == 0:
        return
    source = next(iter(sa.node_ids))
    # Use small alpha for stability
    alpha = 0.05
    heat = sa.heat_diffusion(source, steps=5, alpha=alpha)
    total = sum(heat.values())
    assert abs(total - 1.0) < 0.05, f"Total heat = {total}, expected ≈ 1.0"


# ---------------------------------------------------------------------------
# Connected components form a valid partition
# ---------------------------------------------------------------------------


@given(edges=edge_lists())
@settings(max_examples=100)
def test_components_partition(edges: list[NetworkEdge]) -> None:
    """Components are disjoint and cover all nodes."""
    sa = SpectralAnalyzer(edges)
    comps = sa.connected_components()
    all_nodes: set[str] = set()
    for comp in comps:
        assert len(comp & all_nodes) == 0, "Components overlap"
        all_nodes |= comp
    assert all_nodes == sa.node_ids


# ---------------------------------------------------------------------------
# Algebraic connectivity ≥ 0
# ---------------------------------------------------------------------------


@given(edges=edge_lists())
@settings(max_examples=80)
def test_algebraic_connectivity_nonneg(edges: list[NetworkEdge]) -> None:
    """Fiedler value (λ₂) is non-negative."""
    sa = SpectralAnalyzer(edges)
    fiedler = sa.algebraic_connectivity(max_iter=50)
    assert fiedler >= -1e-10, f"Fiedler = {fiedler} < 0"


# ---------------------------------------------------------------------------
# Deterministic smoke tests
# ---------------------------------------------------------------------------


def _make_edge(src: str, tgt: str, arw: float = 0.5) -> NetworkEdge:
    now = datetime.utcnow()
    return NetworkEdge(
        edge_id=f"E-{src}-{tgt}",
        source_id=src,
        target_id=tgt,
        kind="depends_on",
        weight=1.0,
        attention_residual_weight=arw,
        created_at=now,
        updated_at=now,
    )


def test_linear_chain_two_components() -> None:
    """A→B→C and D→E should give 2 components."""
    edges = [
        _make_edge("A", "B"),
        _make_edge("B", "C"),
        _make_edge("D", "E"),
    ]
    sa = SpectralAnalyzer(edges)
    comps = sa.connected_components()
    assert len(comps) == 2
    assert {"A", "B", "C"} in comps
    assert {"D", "E"} in comps


def test_single_node_no_edges() -> None:
    """Empty edge list → empty graph."""
    sa = SpectralAnalyzer([])
    assert sa.num_nodes == 0
    assert sa.connected_components() == []
    assert sa.algebraic_connectivity() == 0.0


def test_heat_diffusion_source_gets_most() -> None:
    """Source node retains the most heat in a short diffusion."""
    edges = [_make_edge("A", "B"), _make_edge("B", "C"), _make_edge("C", "A")]
    sa = SpectralAnalyzer(edges)
    heat = sa.heat_diffusion("A", steps=2, alpha=0.1)
    assert heat["A"] >= heat["B"]
    assert heat["A"] >= heat["C"]


def test_influence_ranking_order() -> None:
    """Influence ranking is sorted descending."""
    edges = [_make_edge("X", "Y"), _make_edge("Y", "Z")]
    sa = SpectralAnalyzer(edges)
    ranking = sa.influence_ranking("X", steps=5, alpha=0.1)
    scores = [s for _, s in ranking]
    assert scores == sorted(scores, reverse=True)


# ---------------------------------------------------------------------------
# Harmonic centrality (Sprint 16)
# ---------------------------------------------------------------------------


@given(edges=edge_lists())
@settings(max_examples=80)
def test_harmonic_centrality_range(edges: list[NetworkEdge]) -> None:
    """Harmonic centrality scores are in [0, 1]."""
    sa = SpectralAnalyzer(edges)
    hc = sa.harmonic_centrality(steps=5, alpha=0.05)
    for nid, score in hc.items():
        assert 0.0 - 1e-10 <= score <= 1.0 + 1e-10, f"{nid}: {score}"


@given(edges=edge_lists())
@settings(max_examples=80)
def test_harmonic_centrality_max_is_one(edges: list[NetworkEdge]) -> None:
    """At least one node has harmonic centrality = 1.0 (max normalised)."""
    sa = SpectralAnalyzer(edges)
    if sa.num_nodes < 2:
        return
    hc = sa.harmonic_centrality(steps=5, alpha=0.05)
    assert max(hc.values()) >= 1.0 - 1e-10


def test_harmonic_centrality_empty_graph() -> None:
    """Empty graph → empty harmonic centrality."""
    sa = SpectralAnalyzer([])
    assert sa.harmonic_centrality() == {}


def test_harmonic_centrality_triangle() -> None:
    """Symmetric triangle → all nodes equally central."""
    edges = [_make_edge("A", "B"), _make_edge("B", "C"), _make_edge("C", "A")]
    sa = SpectralAnalyzer(edges)
    hc = sa.harmonic_centrality(steps=10, alpha=0.08)
    assert len(hc) == 3
    # All should be equal (uniform = 1.0)
    for score in hc.values():
        assert abs(score - 1.0) < 1e-10
