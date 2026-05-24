"""sf3.caf.spectral — graph Laplacian analysis for the ARE network.

Step 13.2 — formalises the ARE edge graph as a weighted directed graph
and exposes spectral operations (connected components, heat-diffusion
influence propagation) via a pure-Python implementation (no numpy /
networkx dependency).

Mathematical foundation
-----------------------

Given the ARE edge graph G = (V, E, w) where V = skill node IDs,
E = directed edges from ``run_are``, w = attention_residual_weight:

* **Adjacency** A[i][j] = w(i→j) if (i,j) ∈ E else 0
* **Degree** D[i] = Σⱼ A[i][j]  (out-degree for directed graphs)
* **Laplacian** L = D − A  (combinatorial Laplacian)

Properties of L (undirected/symmetric case):
  - L is positive semi-definite
  - Row sums are zero: L·1 = 0
  - Number of zero eigenvalues = number of connected components
  - Heat diffusion: x(t+1) = (I − αL) · x(t)  for α ∈ (0, 1/d_max]

For directed graphs we symmetrise by averaging A and Aᵀ (common in
spectral graph theory on directed networks).
"""

from __future__ import annotations

from collections import defaultdict, deque
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from sf3.schema.network_edge import NetworkEdge


class SpectralAnalyzer:
    """Pure-Python graph Laplacian analyzer for the ARE edge network.

    Builds from a list of ``NetworkEdge`` objects and exposes:

    * Connected component discovery (BFS on the symmetrised graph).
    * Sparse Laplacian representation.
    * Heat-diffusion influence propagation (iterative matrix-free).
    * Algebraic connectivity estimate (Fiedler value via power iteration
      on L restricted to the largest component).
    """

    __slots__ = ("_adj", "_nodes", "_sym_adj")

    def __init__(self, edges: list[NetworkEdge]) -> None:
        # Directed adjacency: source → {target: weight}
        adj: dict[str, dict[str, float]] = defaultdict(dict)
        nodes: set[str] = set()
        for e in edges:
            w = e.attention_residual_weight if e.attention_residual_weight > 0 else e.weight
            adj[e.source_id][e.target_id] = w
            nodes.add(e.source_id)
            nodes.add(e.target_id)
        self._adj = dict(adj)
        self._nodes = nodes
        # Symmetrised adjacency (for spectral properties)
        self._sym_adj = self._symmetrise()

    # ── Public API ──────────────────────────────────────────────

    @property
    def node_ids(self) -> frozenset[str]:
        """All node IDs present in the graph."""
        return frozenset(self._nodes)

    @property
    def num_nodes(self) -> int:
        return len(self._nodes)

    @property
    def num_edges(self) -> int:
        """Number of directed edges."""
        return sum(len(targets) for targets in self._adj.values())

    def connected_components(self) -> list[set[str]]:
        """Find connected components via BFS on the symmetrised graph.

        Returns a list of node-ID sets, sorted largest-first.
        """
        visited: set[str] = set()
        components: list[set[str]] = []
        for node in self._nodes:
            if node in visited:
                continue
            comp = self._bfs(node)
            visited |= comp
            components.append(comp)
        components.sort(key=len, reverse=True)
        return components

    def degree(self, node_id: str) -> float:
        """Weighted out-degree of a node in the symmetrised graph."""
        return sum(self._sym_adj.get(node_id, {}).values())

    def laplacian_row(self, node_id: str) -> dict[str, float]:
        """Sparse Laplacian row for ``node_id``: L[i] = D[i,i] - A[i,:].

        Returns a dict mapping neighbour IDs → negative weight, plus
        ``node_id`` → degree (the diagonal element).
        """
        neighbours = self._sym_adj.get(node_id, {})
        row: dict[str, float] = {}
        deg = 0.0
        for nb, w in neighbours.items():
            row[nb] = -w
            deg += w
        row[node_id] = deg
        return row

    def heat_diffusion(
        self,
        source: str,
        *,
        steps: int = 10,
        alpha: float = 0.1,
    ) -> dict[str, float]:
        """Run heat diffusion from ``source`` for ``steps`` iterations.

        Implements  x(t+1) = (I − αL) · x(t)  in a matrix-free manner.
        ``alpha`` should be ≤ 1/d_max for stability.

        Returns a dict mapping node_id → heat value (influence score).
        Nodes not reachable from ``source`` will have heat ≈ 0.

        Mathematical guarantee:
            The total heat is conserved: Σ x(t) = 1 for all t
            (since L·1 = 0 for the symmetric Laplacian).
        """
        if source not in self._nodes:
            return {}
        # Initialise: unit heat at source
        x: dict[str, float] = dict.fromkeys(self._nodes, 0.0)
        x[source] = 1.0
        for _ in range(steps):
            x_new: dict[str, float] = dict(x)
            for node in self._nodes:
                lap_contrib = 0.0
                row = self._sym_adj.get(node, {})
                deg = sum(row.values())
                # L[node, node] * x[node] = deg * x[node]
                lap_contrib += deg * x[node]
                # L[node, nb] * x[nb] = -w * x[nb]
                for nb, w in row.items():
                    lap_contrib -= w * x[nb]
                x_new[node] = x[node] - alpha * lap_contrib
            x = x_new
        return x

    def influence_ranking(
        self, source: str, *, steps: int = 10, alpha: float = 0.1
    ) -> list[tuple[str, float]]:
        """Rank all nodes by influence from ``source`` (descending).

        Wraps :meth:`heat_diffusion` and returns sorted pairs.
        """
        heat = self.heat_diffusion(source, steps=steps, alpha=alpha)
        ranked = sorted(heat.items(), key=lambda kv: -kv[1])
        return ranked

    def harmonic_centrality(
        self, *, steps: int = 10, alpha: float = 0.08
    ) -> dict[str, float]:
        """Compute harmonic centrality for every node.

        For each node *u*, runs heat diffusion from *u* and sums how much
        heat every *other* node receives.  A node that spreads heat widely
        is "important".  The raw scores are min-max normalised to [0, 1]
        so callers can use them directly as position scores.

        Mathematical interpretation:
            ``c(u) = Σ_{v≠u} H(u→v)``  where ``H(u→v)`` is the heat at
            *v* after diffusing from *u* for ``steps`` iterations.
            This is the **out-influence** of *u* — how much of the
            network *u* can reach.

        Returns a dict mapping node_id → score ∈ [0, 1].
        Empty graph returns ``{}``.
        """
        if not self._nodes:
            return {}

        raw: dict[str, float] = {}
        for u in self._nodes:
            heat = self.heat_diffusion(u, steps=steps, alpha=alpha)
            raw[u] = sum(v for k, v in heat.items() if k != u)

        # Min-max normalise to [0, 1].
        if not raw:
            return {}
        lo = min(raw.values())
        hi = max(raw.values())
        span = hi - lo
        if span < 1e-15:
            # All nodes equally important → uniform score.
            return dict.fromkeys(raw, 1.0)
        return {nid: (v - lo) / span for nid, v in raw.items()}

    def algebraic_connectivity(self, *, max_iter: int = 100) -> float:
        """Estimate the Fiedler value (second-smallest eigenvalue of L).

        Uses inverse power iteration on L restricted to the largest
        connected component, deflated against the constant eigenvector.
        Returns 0.0 if the graph has fewer than 2 nodes or is disconnected
        into singletons.

        The Fiedler value measures how well-connected the graph is:
        - 0 → graph is disconnected (or trivial)
        - Large → tightly connected
        """
        comps = self.connected_components()
        if not comps or len(comps[0]) < 2:
            return 0.0
        comp = comps[0]
        nodes = sorted(comp)
        n = len(nodes)
        idx = {nid: i for i, nid in enumerate(nodes)}

        # Build dense L for the component (small graphs — acceptable)
        L = [[0.0] * n for _ in range(n)]
        for i, nid in enumerate(nodes):
            row = self._sym_adj.get(nid, {})
            deg = 0.0
            for nb, w in row.items():
                if nb in idx:
                    j = idx[nb]
                    L[i][j] = -w
                    deg += w
            L[i][i] = deg

        # ── Step 1: find λ_max via power iteration on L ────────
        # IMPORTANT: the constant vector 1/√n is the null eigenvector
        # of L (L·1 = 0), so we must start orthogonal to it.
        ones = [1.0 / n**0.5] * n
        v = [float(i) - (n - 1) / 2.0 for i in range(n)]
        # Project out the null-space component.
        proj = sum(v[i] * ones[i] for i in range(n))
        v = [v[i] - proj * ones[i] for i in range(n)]
        norm = sum(x * x for x in v) ** 0.5
        if norm < 1e-15:
            return 0.0
        v = [x / norm for x in v]

        lam_max = 0.0
        for _ in range(max_iter):
            w = self._matvec(L, v, n)
            norm = sum(x * x for x in w) ** 0.5
            if norm < 1e-15:
                break
            v = [x / norm for x in w]
            lam_max = sum(v[i] * self._matvec_elem(L, v, n, i) for i in range(n))

        if lam_max < 1e-12:
            return 0.0

        # ── Step 2: find λ_max - λ₂ via power iteration on M = λ_max I - L,
        # deflated against the constant eigenvector.  The largest
        # eigenvalue of deflated M is λ_max - λ₂ (the Fiedler gap).
        v = [(-1.0) ** i for i in range(n)]
        proj = sum(v[i] * ones[i] for i in range(n))
        v = [v[i] - proj * ones[i] for i in range(n)]
        norm = sum(x * x for x in v) ** 0.5
        if norm < 1e-15:
            return 0.0
        v = [x / norm for x in v]

        lam_shifted = 0.0
        for _ in range(max_iter):
            # w = (λ_max I - L) v
            Lv = self._matvec(L, v, n)
            w = [lam_max * v[i] - Lv[i] for i in range(n)]
            # Deflate: remove component along constant eigenvector
            proj = sum(w[i] * ones[i] for i in range(n))
            w = [w[i] - proj * ones[i] for i in range(n)]
            norm = sum(x * x for x in w) ** 0.5
            if norm < 1e-15:
                break
            v = [x / norm for x in w]
            lam_shifted = sum(
                v[i] * (lam_max * v[i] - self._matvec_elem(L, v, n, i))
                for i in range(n)
            )

        fiedler = lam_max - lam_shifted
        return max(0.0, fiedler)

    # ── Private helpers ─────────────────────────────────────────

    def _symmetrise(self) -> dict[str, dict[str, float]]:
        """Average A and Aᵀ to get a symmetric adjacency."""
        sym: dict[str, dict[str, float]] = defaultdict(dict)
        for src, targets in self._adj.items():
            for tgt, w in targets.items():
                avg = (w + self._adj.get(tgt, {}).get(src, 0.0)) / 2.0
                if avg > 0:
                    sym[src][tgt] = avg
                    sym[tgt][src] = avg
        return dict(sym)

    def _bfs(self, start: str) -> set[str]:
        """BFS on symmetrised adjacency."""
        visited: set[str] = {start}
        queue: deque[str] = deque([start])
        while queue:
            node = queue.popleft()
            for nb in self._sym_adj.get(node, {}):
                if nb not in visited:
                    visited.add(nb)
                    queue.append(nb)
        return visited

    @staticmethod
    def _matvec(L: list[list[float]], v: list[float], n: int) -> list[float]:
        """Dense matrix-vector multiply L·v."""
        return [sum(L[i][j] * v[j] for j in range(n)) for i in range(n)]

    @staticmethod
    def _matvec_elem(
        L: list[list[float]], v: list[float], n: int, i: int
    ) -> float:
        """Single element of L·v."""
        return sum(L[i][j] * v[j] for j in range(n))
