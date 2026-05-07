"""sf3.caf — Corpus Attention Filter (4 layers, plan §6.5.2)."""

from sf3.caf.layer1_sparse import Layer1Sparse
from sf3.caf.layer2_gate import Layer2Gate
from sf3.caf.layer3_router import Layer3Router
from sf3.caf.layer4_curriculum import Layer4Curriculum
from sf3.caf.pipeline import process_batch, process_pipeline
from sf3.caf.weight_formula import compute_signal_weight

__all__ = [
    "Layer1Sparse",
    "Layer2Gate",
    "Layer3Router",
    "Layer4Curriculum",
    "process_batch",
    "process_pipeline",
    "compute_signal_weight",
]
