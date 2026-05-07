"""CAFConfig — runtime configuration for the 4-layer Corpus Attention Filter.

Plan §6.5.2 (Sprint 4): the CAF pipeline runs 4 layers:
  1. MoSARouter        (paper: mosa)        — sparse k-of-n selection
  2. SeerGate          (paper: seer_attention) — gated filtering
  3. SparseRouter      (paper: sparge_attn)   — channel routing
  4. SPCNet            (paper: spc_net)       — curriculum (serial post)

Layers 1-3 run in parallel (`asyncio.gather`, plan §6.5.2 fixed the gather bug
from the original report). Layer 4 is serial because it depends on the
combined output of layers 1-3.

Sprint 1 ships only the config data-class. Real pipeline arrives in Sprint 4.
"""

from __future__ import annotations

from pydantic import BaseModel, Field


class CAFConfig(BaseModel):
    # Layer 1 — MoSA (paper: mosa)
    mosa_k_values: dict[str, int] = Field(
        default_factory=lambda: {"top_k": 8},
        description="MoSA top-k routing parameters (Sprint 4).",
    )
    # Layer 2 — SeerAttention
    seer_threshold: float = Field(default=0.5, ge=0.0, le=1.0)
    # Layer 3 — SpargeAttn channel routing
    sparge_channels: int = Field(default=4, ge=1, le=64)
    # Layer 4 — SPCNet curriculum
    spc_recall_cycle: int = Field(default=100, ge=1)

    # Pipeline control
    batch_size: int = Field(default=100, ge=1, description="Plan §6.5.2 batch size.")
    queue_depth: int = Field(default=1000, ge=1, description="Plan §6.5.2 queue depth.")

    model_config = {
        "extra": "forbid",
        "validate_assignment": True,
    }
