"""caf/weight_formula.py — `signal_weight` derivation (plan §3 + §11).

Plan §3 hint: signal_weight = base × exp(-t / τ) × boost.
"""

from __future__ import annotations

import math

from sf3.schema import SkillNode


def compute_signal_weight(
    node: SkillNode,
    *,
    t: int = 0,
    base: float | None = None,
) -> float:
    """Plan §3 weight formula: ``base * exp(-t/tau) * boost_factor``."""
    base_v = base if base is not None else node.signal_weight
    tau = max(1, int(node.time_decay_tau))
    decay = math.exp(-t / tau)
    return float(min(1.0, max(0.0, base_v * decay * node.boost_factor)))
