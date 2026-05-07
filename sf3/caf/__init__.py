"""sf3.caf — Corpus Attention Filter (4 layers, plan §6.5.2).

Two pipelines coexist on purpose — pick the right one for your call site:

* :func:`sf3.caf.pipeline.process_batch` — **parallel ensemble** (Sprint 4
  design, plan §6.5.2): Layers 1-3 run in parallel against the *original*
  node list via ``asyncio.gather``; Layer 4 takes the intersection. Use it
  when you want each layer to vote independently (general-purpose CLI).
* :func:`sf3.caf.are_pipeline.run_are` — **strict cascade**
  (Sprint 9 ARE): MoSA → SeerAttention → SpargeAttn → SPCNet, where each
  layer consumes the previous layer's output. Use it when you need real
  sparse routing and ``attention_residual_weight`` write-back to
  :class:`~sf3.schema.NetworkEdge`.
"""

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
