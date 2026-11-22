"""Reliability and stabilization points for player rate statistics.

A rate measured on `n` observations has reliability `r(n) = n / (n + n50)`: the share of the spread between
players that is true talent rather than luck. `n50` is the stabilization point, the sample size at which
reliability is 0.5 (Carleton, 2012 onward, FanGraphs and Baseball Prospectus). A player with `n` observations
is regressed toward the league mean with weight `n / (n + n50)` on his own rate (Tango, Lichtman and Dolphin,
*The Book*, 2007).

Three independent ways to get `n50` are provided so they can be checked against each other:

- `split_half_reliability` and `stabilization_from_reliability` (two halves of each player's sample; pass `effective_sample_size` as `n`);
- `variance_components_n50` (spread of player means against the luck expected from sample size);
- `EmpiricalBayesShrinker` (beta-binomial maximum likelihood; its `stabilization_trials` is `alpha + beta`).
"""

from __future__ import annotations

from typing import Any

import numpy as np
from pydantic import BaseModel, ConfigDict

from sabermetricspy.telemetry import profiled

_Array = np.ndarray[Any, Any]


class SplitHalfResult(BaseModel):
    """Frozen split-half reliability: half-sample correlation and its Spearman-Brown full-sample value."""

    model_config = ConfigDict(frozen=True)

    n_players: int
    r_half: float
    r_full: float


def spearman_brown(r: float, factor: float = 2.0) -> float:
    """Reliability of a sample `factor` times as long, from reliability `r` (Spearman 1910, Brown 1910).

    `r_new = factor * r / (1 + (factor - 1) * r)`. Returns NaN when `r` is NaN or the denominator is not positive.
    """
    denom = 1.0 + (factor - 1.0) * r
    if np.isnan(r) or denom <= 0.0:
        return float("nan")
    return float(factor * r / denom)


def stabilization_from_reliability(r: float, n: float) -> float:
    """Stabilization point `n50` implied by reliability `r` measured at sample size `n`.

    Under `r(n) = n / (n + n50)`, `n50 = n * (1 - r) / r`. Non-positive or NaN `r` gives NaN (no signal found).
    """
    if np.isnan(r) or r <= 0.0 or n <= 0.0:
        return float("nan")
    return float(n * (1.0 - min(r, 1.0)) / r)


def effective_sample_size(n: _Array) -> float:
    """Sample size to plug into `stabilization_from_reliability` when players have unequal sample sizes.

    The correlation pooled over players behaves as if everyone had the harmonic mean of the sample sizes, because the luck
    variance of a player's rate is proportional to `1 / n_i`. Using the arithmetic mean overstates the sample size and so
    overstates the stabilization point when sample sizes are skewed.
    """
    nn = np.asarray(n, dtype=np.float64)
    nn = nn[~np.isnan(nn) & (nn > 0)]
    if len(nn) == 0:
        return float("nan")
    return float(len(nn) / np.sum(1.0 / nn))


def shrinkage_weight(n: float | _Array, n50: float) -> float | _Array:
    """Weight on a player's own rate, `n / (n + n50)`; the remainder goes to the league mean."""
    return n / (n + n50)


@profiled(category="uncertainty")
def split_half_reliability(first: _Array, second: _Array) -> SplitHalfResult:
    """Correlate two independent halves of each player's sample and apply Spearman-Brown.

    `first[i]` and `second[i]` are the same statistic for player `i` on non-overlapping halves of his sample.
    Pairs with a NaN are dropped. Fewer than three pairs or a constant half gives NaN.
    """
    a = np.asarray(first, dtype=np.float64)
    b = np.asarray(second, dtype=np.float64)
    if a.shape != b.shape:
        raise ValueError("The two halves must have the same length.")
    keep = ~(np.isnan(a) | np.isnan(b))
    a, b = a[keep], b[keep]
    if len(a) < 3 or np.std(a) == 0.0 or np.std(b) == 0.0:
        return SplitHalfResult(n_players=len(a), r_half=float("nan"), r_full=float("nan"))
    r_half = float(np.corrcoef(a, b)[0, 1])
    return SplitHalfResult(n_players=len(a), r_half=r_half, r_full=spearman_brown(r_half))


@profiled(category="uncertainty")
def variance_components_n50(means: _Array, n: _Array, obs_var: float | _Array) -> float:
    """Stabilization point from the spread of player means against the luck expected from sample size.

    Each player's mean has variance `obs_var / n_i` from luck alone. The true-talent variance is the observed
    variance of the means minus the average luck variance, both weighted by `n_i`, and
    `n50 = obs_var / true_variance`. A non-positive true variance means no measurable skill and gives `inf`.
    `obs_var` is the per-observation variance (for a rate, `p * (1 - p)` at the league mean).
    """
    m = np.asarray(means, dtype=np.float64)
    nn = np.asarray(n, dtype=np.float64)
    ov = np.broadcast_to(np.asarray(obs_var, dtype=np.float64), m.shape)
    keep = ~(np.isnan(m) | np.isnan(ov)) & (nn > 0)
    m, nn, ov = m[keep], nn[keep], ov[keep]
    if len(m) < 3:
        return float("nan")
    w = nn / nn.sum()
    grand = float(np.sum(w * m))
    observed = float(np.sum(w * (m - grand) ** 2))
    luck = float(np.sum(w * ov / nn))
    true_var = observed - luck
    if true_var <= 0.0:
        return float("inf")
    return float(np.sum(w * ov) / true_var)
