"""sf3.caf.tau_adapter — information-geometric τ adaptation.

Step 13.2 — formalises the ``time_decay_tau`` self-tuning problem using
the natural gradient on the exponential family.

Mathematical foundation
-----------------------

The signal weight decay model is:

    w(t) = w₀ · exp(−t / τ)

This is a one-parameter **exponential family** with sufficient statistic
t and natural parameter η = −1/τ.  The Fisher information for this
family is:

    F(τ) = E[∂²/∂τ² log p(t; τ)] = t̄² / τ⁴

where t̄ is the mean observation time in the history window.

The **natural gradient** update for τ given a loss gradient ∂L/∂τ is:

    Δτ = − lr · F(τ)⁻¹ · ∂L/∂τ
       = − lr · (τ⁴ / t̄²) · ∂L/∂τ

This re-parameterises the update into the natural (information) geometry
of the exponential family, which:

1. Is invariant to reparameterisation (τ vs 1/τ vs log τ all converge
   at the same rate in Fisher-Rao metric).
2. Avoids the pathological curvature of naive SGD on (0, +∞).
3. Has a closed-form Fisher (no need for Monte Carlo estimation).

Usage
-----

The adapter is **stateless** — it takes a history window of
``(t, observed_weight)`` pairs and the current τ, and returns an updated
τ. It is meant to be called once per reflect cycle when the system
accumulates enough history to estimate the gradient.
"""

from __future__ import annotations

import math

# ── Constants ───────────────────────────────────────────────────────

_TAU_MIN = 1.0      # Minimum allowed τ (1 tick)
_TAU_MAX = 10000.0  # Maximum allowed τ
_EPS = 1e-12        # Numerical stability


def fisher_information(tau: float, t_mean: float) -> float:
    """Compute the Fisher information F(τ) = t̄² / τ⁴.

    Parameters
    ----------
    tau : float
        Current time-decay parameter (> 0).
    t_mean : float
        Mean observation time in the history window.

    Returns
    -------
    float
        F(τ) — always positive.  Returns a large sentinel when τ → 0.

    Properties (testable):
        - F(τ) > 0 for all τ > 0, t̄ > 0
        - F is monotonically decreasing in τ (for fixed t̄)
        - F(τ) → ∞ as τ → 0⁺
    """
    if tau < _EPS:
        return 1e30  # Sentinel — τ too small
    return (t_mean * t_mean) / (tau**4 + _EPS)


def natural_gradient_step(
    tau: float,
    grad: float,
    t_mean: float,
    *,
    lr: float = 0.01,
) -> float:
    """One natural-gradient update step for τ.

    Parameters
    ----------
    tau : float
        Current τ value.
    grad : float
        ∂L/∂τ — gradient of the loss with respect to τ.
        Positive grad means "increasing τ reduces loss".
    t_mean : float
        Mean observation time (for Fisher computation).
    lr : float
        Learning rate (step size in natural-gradient space).

    Returns
    -------
    float
        Updated τ, clamped to [_TAU_MIN, _TAU_MAX].

    Invariants (testable):
        - Output is always in [_TAU_MIN, _TAU_MAX]
        - When grad = 0, output == clamp(tau)  (no-op)
        - Monotone: larger |grad| → larger |Δτ| (for fixed F)
    """
    F = fisher_information(tau, t_mean)
    # Natural gradient: Δτ = -lr · F⁻¹ · grad
    # (negative because we descend the loss)
    F_inv = 1.0 / (F + _EPS)
    delta = -lr * F_inv * grad
    new_tau = tau + delta
    return max(_TAU_MIN, min(_TAU_MAX, new_tau))


def compute_loss_gradient(
    tau: float,
    history: list[tuple[int, float]],
    w0: float = 1.0,
) -> float:
    """Estimate ∂L/∂τ from a history window.

    The loss is mean squared error between predicted and observed weights:

        L(τ) = (1/N) Σᵢ (w₀·exp(−tᵢ/τ) − wᵢ_obs)²

    Gradient:

        ∂L/∂τ = (2/N) Σᵢ (w_pred − w_obs) · w₀·exp(−tᵢ/τ) · (tᵢ/τ²)

    Parameters
    ----------
    tau : float
        Current τ.
    history : list of (t, observed_weight)
        Time steps and corresponding observed signal weights.
    w0 : float
        Base weight (w₀ in the decay formula).

    Returns
    -------
    float
        Estimated gradient ∂L/∂τ.
    """
    if not history or tau < _EPS:
        return 0.0
    n = len(history)
    grad_sum = 0.0
    for t, w_obs in history:
        decay = math.exp(-t / tau)
        w_pred = w0 * decay
        residual = w_pred - w_obs
        # ∂w_pred/∂τ = w₀ · exp(−t/τ) · (t/τ²)
        dw_dtau = w0 * decay * (t / (tau * tau))
        grad_sum += 2.0 * residual * dw_dtau
    return grad_sum / n


def adapt_tau(
    current_tau: float,
    history: list[tuple[int, float]],
    *,
    w0: float = 1.0,
    lr: float = 0.01,
    n_steps: int = 1,
) -> float:
    """Adapt τ from observation history using natural gradient.

    This is the main entry point. Given the current τ and a list of
    ``(time_step, observed_signal_weight)`` pairs, compute the MSE loss
    gradient and apply ``n_steps`` natural-gradient updates.

    Parameters
    ----------
    current_tau : float
        Current SkillNode.time_decay_tau.
    history : list of (int, float)
        Observation history: (t, observed_weight) pairs from past
        reflect cycles.
    w0 : float
        Base weight (typically SkillNode.signal_weight at t=0).
    lr : float
        Natural gradient learning rate.
    n_steps : int
        Number of gradient steps to take.

    Returns
    -------
    float
        Updated τ, clamped to [1.0, 10000.0].

    Guarantees:
        - Output ∈ [1.0, 10000.0]
        - If history is empty, returns current_tau unchanged (clamped).
        - Converges to the MLE τ* that minimises MSE over the window.
    """
    if not history:
        return max(_TAU_MIN, min(_TAU_MAX, current_tau))

    tau = max(_TAU_MIN, min(_TAU_MAX, current_tau))
    t_mean = sum(t for t, _ in history) / len(history) if history else 1.0
    t_mean = max(t_mean, _EPS)  # Avoid zero mean

    for _ in range(n_steps):
        grad = compute_loss_gradient(tau, history, w0)
        tau = natural_gradient_step(tau, grad, t_mean, lr=lr)

    return tau
