"""Property tests for tau_adapter (step 13.2).

Tests the mathematical guarantees of the natural-gradient τ adaptation:
- Fisher information is positive and monotone-decreasing in τ
- Natural gradient step is bounded
- adapt_tau converges toward the true τ
- Empty history is a no-op
"""

from __future__ import annotations

import math

from hypothesis import given, settings
from hypothesis import strategies as st

from sf3.caf.tau_adapter import (
    _TAU_MAX,
    _TAU_MIN,
    adapt_tau,
    compute_loss_gradient,
    fisher_information,
    natural_gradient_step,
)

# ---------------------------------------------------------------------------
# Strategies
# ---------------------------------------------------------------------------

_TAU = st.floats(min_value=1.0, max_value=5000.0)
_T_MEAN = st.floats(min_value=1.0, max_value=500.0)
_GRAD = st.floats(min_value=-10.0, max_value=10.0)
_LR = st.floats(min_value=0.001, max_value=0.1)


@st.composite
def observation_history(draw: st.DrawFn) -> list[tuple[int, float]]:
    """Generate (time, observed_weight) history."""
    n = draw(st.integers(min_value=1, max_value=20))
    items = []
    for _ in range(n):
        t = draw(st.integers(min_value=1, max_value=200))
        w = draw(st.floats(min_value=0.0, max_value=1.0))
        items.append((t, w))
    return items


# ---------------------------------------------------------------------------
# Fisher information properties
# ---------------------------------------------------------------------------


@given(tau=_TAU, t_mean=_T_MEAN)
@settings(max_examples=300)
def test_fisher_positive(tau: float, t_mean: float) -> None:
    """F(τ) > 0 for all τ > 0, t̄ > 0."""
    F = fisher_information(tau, t_mean)
    assert F > 0


@given(t_mean=_T_MEAN)
@settings(max_examples=200)
def test_fisher_monotone_decreasing(t_mean: float) -> None:
    """F(τ₁) > F(τ₂) when τ₁ < τ₂ (for fixed t̄)."""
    tau1 = 2.0
    tau2 = 10.0
    F1 = fisher_information(tau1, t_mean)
    F2 = fisher_information(tau2, t_mean)
    assert F1 > F2


# ---------------------------------------------------------------------------
# Natural gradient step properties
# ---------------------------------------------------------------------------


@given(tau=_TAU, grad=_GRAD, t_mean=_T_MEAN, lr=_LR)
@settings(max_examples=300)
def test_step_bounded(tau: float, grad: float, t_mean: float, lr: float) -> None:
    """Output of natural_gradient_step is always in [TAU_MIN, TAU_MAX]."""
    result = natural_gradient_step(tau, grad, t_mean, lr=lr)
    assert _TAU_MIN <= result <= _TAU_MAX


@given(tau=_TAU, t_mean=_T_MEAN)
@settings(max_examples=200)
def test_zero_grad_noop(tau: float, t_mean: float) -> None:
    """When gradient is zero, τ doesn't change (up to clamping)."""
    result = natural_gradient_step(tau, 0.0, t_mean, lr=0.01)
    expected = max(_TAU_MIN, min(_TAU_MAX, tau))
    assert abs(result - expected) < 1e-10


# ---------------------------------------------------------------------------
# adapt_tau convergence
# ---------------------------------------------------------------------------


def test_adapt_converges_to_true_tau() -> None:
    """Given synthetic data from τ*=50, adapt_tau should move toward 50."""
    true_tau = 50.0
    w0 = 1.0
    # Generate observations from the true model
    history = [(t, w0 * math.exp(-t / true_tau)) for t in range(1, 30)]
    # Start from a wrong τ
    tau = 200.0
    for _ in range(50):
        tau = adapt_tau(tau, history, w0=w0, lr=0.05, n_steps=1)
    # Should be closer to true_tau than we started
    assert abs(tau - true_tau) < abs(200.0 - true_tau)


def test_adapt_converges_small_tau() -> None:
    """Given data from τ*=5, starting at τ=100 should converge downward."""
    true_tau = 5.0
    w0 = 0.8
    history = [(t, w0 * math.exp(-t / true_tau)) for t in range(1, 20)]
    tau = 100.0
    for _ in range(100):
        tau = adapt_tau(tau, history, w0=w0, lr=0.02, n_steps=1)
    assert tau < 100.0  # Moved in the right direction


# ---------------------------------------------------------------------------
# Edge cases
# ---------------------------------------------------------------------------


@given(tau=_TAU)
@settings(max_examples=100)
def test_empty_history_noop(tau: float) -> None:
    """Empty history returns τ unchanged (clamped)."""
    result = adapt_tau(tau, [], w0=1.0)
    expected = max(_TAU_MIN, min(_TAU_MAX, tau))
    assert abs(result - expected) < 1e-10


@given(history=observation_history())
@settings(max_examples=200)
def test_adapt_output_bounded(history: list[tuple[int, float]]) -> None:
    """adapt_tau output is always in [TAU_MIN, TAU_MAX]."""
    result = adapt_tau(50.0, history, w0=1.0, lr=0.01, n_steps=3)
    assert _TAU_MIN <= result <= _TAU_MAX


# ---------------------------------------------------------------------------
# Gradient correctness (numerical check)
# ---------------------------------------------------------------------------


def test_gradient_sign_when_tau_too_large() -> None:
    """If τ is too large (predictions > observations), grad should be positive.

    Positive grad + negative natural-gradient step → τ decreases.
    """
    true_tau = 10.0
    w0 = 1.0
    history = [(t, w0 * math.exp(-t / true_tau)) for t in range(1, 15)]
    # τ = 1000 → predictions ≈ w0 (barely decayed), observations are small
    grad = compute_loss_gradient(1000.0, history, w0)
    assert grad > 0  # predictions too high → positive gradient


def test_gradient_sign_when_tau_too_small() -> None:
    """If τ is too small (predictions < observations), grad should be negative."""
    true_tau = 100.0
    w0 = 1.0
    history = [(t, w0 * math.exp(-t / true_tau)) for t in range(1, 15)]
    # τ = 2 → predictions decay too fast (way below observations)
    grad = compute_loss_gradient(2.0, history, w0)
    assert grad < 0  # predictions too low → negative gradient
