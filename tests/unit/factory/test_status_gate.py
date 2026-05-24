"""Property tests for status_for_score (step 13.1).

Monotonicity + boundary coverage + exhaustive range.
"""

from __future__ import annotations

from hypothesis import given, settings
from hypothesis import strategies as st

from sf3.factory.lifecycle import status_for_score

STATUS_RANK: dict[str, int] = {"quarantined": 0, "draft": 1, "active": 2}
VALID_STATUSES = frozenset(STATUS_RANK)


# ---------------------------------------------------------------------------
# Monotonicity — the core mathematical guarantee
# ---------------------------------------------------------------------------


@given(
    s1=st.floats(min_value=0.0, max_value=1.0),
    s2=st.floats(min_value=0.0, max_value=1.0),
)
@settings(max_examples=500)
def test_monotone(s1: float, s2: float) -> None:
    """s₁ ≤ s₂  ⟹  rank(gate(s₁)) ≤ rank(gate(s₂))."""
    if s1 <= s2:
        assert STATUS_RANK[status_for_score(s1)] <= STATUS_RANK[status_for_score(s2)]


# ---------------------------------------------------------------------------
# Exhaustive range — every score maps to a valid status
# ---------------------------------------------------------------------------


@given(s=st.floats(min_value=0.0, max_value=1.0))
@settings(max_examples=300)
def test_range_valid(s: float) -> None:
    """Every score in [0, 1] produces a valid SkillStatus."""
    assert status_for_score(s) in VALID_STATUSES


# ---------------------------------------------------------------------------
# Idempotency — same input, same output
# ---------------------------------------------------------------------------


@given(s=st.floats(min_value=0.0, max_value=1.0))
@settings(max_examples=300)
def test_idempotent(s: float) -> None:
    """Applying the gate twice yields the same result."""
    assert status_for_score(s) == status_for_score(s)


# ---------------------------------------------------------------------------
# Boundary correctness (deterministic edge cases)
# ---------------------------------------------------------------------------


def test_boundary_active() -> None:
    assert status_for_score(0.85) == "active"
    assert status_for_score(0.90) == "active"
    assert status_for_score(1.0) == "active"


def test_boundary_draft() -> None:
    assert status_for_score(0.50) == "draft"
    assert status_for_score(0.70) == "draft"
    assert status_for_score(0.849) == "draft"


def test_boundary_quarantined() -> None:
    assert status_for_score(0.0) == "quarantined"
    assert status_for_score(0.30) == "quarantined"
    assert status_for_score(0.499) == "quarantined"


def test_just_below_thresholds() -> None:
    """One ULP below a threshold stays in the lower bucket."""
    import struct

    def prev_float(x: float) -> float:
        """Return the next smaller representable float."""
        b = struct.pack(">d", x)
        i = int.from_bytes(b, "big")
        return struct.unpack(">d", (i - 1).to_bytes(8, "big"))[0]

    assert status_for_score(prev_float(0.85)) == "draft"
    assert status_for_score(prev_float(0.50)) == "quarantined"
