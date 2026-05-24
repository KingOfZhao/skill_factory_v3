"""AREReport — Attention-Residual-Engine round report (Sprint 9 Step 1).

Each call to :func:`sf3.caf.run_are` produces one ``AREReport``
that captures:

* per-layer retention counts (MoSA / SeerAttention / SpargeAttn / SPCNet)
* edges created / updated with ``attention_residual_weight``
* waste nodes revived via FAISS metaphor RVF threshold scan
* per-layer wall-clock timing in milliseconds

The report is persisted to ``analysis_runs/are_reports/are-<ISO>.json`` by
the ``sf3 are --run`` CLI and also returned in-process to callers (e.g. the
``validate_or_waste`` auto-hook gated by ``SF3_ARE_AUTO_RUN=1``).
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class AREReport(BaseModel):
    """One ARE round summary (immutable record)."""

    ran_at: datetime = Field(default_factory=datetime.utcnow)
    inputs: int = Field(..., ge=0, description="SkillNode count fed to ARE.")

    # Per-layer retention counts (Sprint-4 deterministic strategy: nodes that
    # survived ALL three layers go to Layer 4).
    layer1_kept: int = Field(default=0, ge=0, description="MoSA top-k retained.")
    layer2_kept: int = Field(default=0, ge=0, description="SeerAttention gate retained.")
    layer3_routed: int = Field(default=0, ge=0, description="SpargeAttn channels filled.")
    layer4_curriculum: int = Field(default=0, ge=0, description="SPCNet final retained.")

    # Edge bookkeeping (the attention_residual_weight write-back).
    edge_mode: str = Field(
        default="path",
        description="Edge generation strategy: 'path' (linear chain) or 'dag' (heat-diffusion).",
    )
    edges_visited: int = Field(default=0, ge=0)
    edges_created: int = Field(default=0, ge=0)
    edges_updated: int = Field(default=0, ge=0)

    # Waste revival via metaphor RVF cosine-threshold scan.
    waste_scanned: int = Field(default=0, ge=0)
    waste_revived_short: int = Field(
        default=0, ge=0, description="Waste hits ≥0.72 short-term threshold."
    )
    waste_revived_long: int = Field(
        default=0, ge=0, description="Waste hits ≥0.85 long-term threshold."
    )

    # Timing breakdown.
    timing_ms: dict[str, float] = Field(default_factory=dict)

    # Free-form notes (e.g. fallback paths, threshold overrides).
    notes: list[str] = Field(default_factory=list)

    # Per-edge weight diff for traceability (capped at top 50 deltas).
    weight_deltas: list[dict[str, Any]] = Field(default_factory=list)

    model_config = {
        "extra": "forbid",
        "validate_assignment": True,
    }
