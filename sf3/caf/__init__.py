"""sf3.caf — Corpus Attention Filter (merged, plan §6.5.2 + Sprint 9 ARE).

Step 12.5 collapsed the old 7-file layer-by-layer layout into a single
module :mod:`sf3.caf.weighted_filter`. The public surface is unchanged —
every symbol the rest of the codebase used to import from
``sf3.caf.are_pipeline`` / ``sf3.caf.pipeline`` / ``sf3.caf.weight_formula``
is still available at the package root.
"""

from sf3.caf.spectral import SpectralAnalyzer
from sf3.caf.tau_adapter import adapt_tau
from sf3.caf.weighted_filter import (
    AREReport,
    CascadeStages,
    WeightedFilter,
    compute_signal_weight,
    get_edge_store,
    process_batch,
    process_pipeline,
    reset_edge_store,
    run_are,
)

__all__ = [
    # Merged class + stage dataclass
    "WeightedFilter",
    "CascadeStages",
    # Public pipelines
    "process_batch",
    "process_pipeline",
    "run_are",
    "AREReport",
    # Weight formula
    "compute_signal_weight",
    # Edge-store API (tests + CLI)
    "get_edge_store",
    "reset_edge_store",
    # Sprint 13.2 / 14 — spectral analysis + tau adaptation
    "SpectralAnalyzer",
    "adapt_tau",
]
