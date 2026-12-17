"""Dependence between two yes/no events through a copula (Gaussian or Clayton).

Two events with probabilities `p` and `q` have a joint probability `P(both)` that independence puts at `p * q`. A copula
keeps the two probabilities and adds one dependence parameter; `fit_dependence` chooses it so the model's expected number of
"both" equals the observed number (moment matching: for the Gaussian copula this is the tetrachoric correlation).

References: Pearson (1900) for the tetrachoric correlation; Nelsen (2006), *An Introduction to Copulas*, for the Gaussian
and Clayton families.
"""

from __future__ import annotations

from typing import Any, Literal, cast

import numpy as np
from numpy.typing import NDArray
from pydantic import BaseModel, ConfigDict
from scipy.optimize import brentq
from scipy.stats import norm

from sabermetricspy.telemetry import profiled

_NODES, _WEIGHTS = np.polynomial.legendre.leggauss(48)
_EPS = 1e-12
Family = Literal["gaussian", "clayton"]


class DependenceFit(BaseModel):
    """Frozen result of `fit_dependence`."""

    model_config = ConfigDict(frozen=True)

    family: str
    parameter: float
    n_pairs: int
    n_both: int
    expected_both_independent: float


def _clip(x: Any) -> NDArray[np.float64]:
    return np.clip(np.asarray(x, dtype=float), _EPS, 1.0 - _EPS)


def bivariate_normal_cdf(a: Any, b: Any, rho: float) -> NDArray[np.float64]:
    """`P(Z1 <= a, Z2 <= b)` for standard normals with correlation `rho` (|rho| < 1), vectorized.

    Uses `Phi(a) Phi(b) + integral_0^rho phi2(a, b; r) dr` with 48-point Gauss-Legendre quadrature on `r`.
    """
    if not -1.0 < rho < 1.0:
        raise ValueError("rho must be strictly between -1 and 1.")
    a, b = np.broadcast_arrays(np.asarray(a, dtype=float), np.asarray(b, dtype=float))
    r = 0.5 * rho * (_NODES + 1.0)
    w = 0.5 * rho * _WEIGHTS
    aa, bb = a[..., None], b[..., None]
    dens = np.exp(-(aa**2 - 2.0 * r * aa * bb + bb**2) / (2.0 * (1.0 - r**2))) / (
        2.0 * np.pi * np.sqrt(1.0 - r**2)
    )
    return norm.cdf(a) * norm.cdf(b) + (dens * w).sum(axis=-1)


def _frechet(
    p: NDArray[np.float64], q: NDArray[np.float64], joint: NDArray[np.float64]
) -> NDArray[np.float64]:
    return np.clip(joint, np.maximum(0.0, p + q - 1.0), np.minimum(p, q))


@profiled(category="models")
def joint_probability(
    p: Any, q: Any, parameter: float, family: Family = "gaussian"
) -> NDArray[np.float64]:
    """Probability that both events happen, given their probabilities and one dependence parameter.

    `gaussian`: `parameter` is the latent correlation in (-1, 1); `P = Phi2(Phi^-1(p), Phi^-1(q); rho)`.
    `clayton`: `parameter` is theta > -1 (not 0); `P = C(p, q) = max(p^-theta + q^-theta - 1, 0)^(-1/theta)`, with lower-tail dependence.
    Zero dependence returns `p * q`. The result is kept inside the Frechet bounds.
    """
    pp, qq = np.broadcast_arrays(_clip(p), _clip(q))
    if parameter == 0.0:
        return pp * qq
    if family == "gaussian":
        joint = bivariate_normal_cdf(norm.ppf(pp), norm.ppf(qq), parameter)
    elif family == "clayton":
        if parameter <= -1.0:
            raise ValueError("clayton theta must be above -1.")
        joint = np.maximum(pp**-parameter + qq**-parameter - 1.0, 0.0) ** (-1.0 / parameter)
    else:
        raise ValueError(f"unknown family {family!r}")
    return _frechet(pp, qq, joint)


@profiled(category="models")
def cell_probabilities(
    p: Any, q: Any, parameter: float, family: Family = "gaussian"
) -> NDArray[np.float64]:
    """Four-cell probabilities `[both, first only, second only, neither]`, shape `(n, 4)`; each row sums to 1."""
    pp, qq = np.broadcast_arrays(_clip(p), _clip(q))
    both = joint_probability(pp, qq, parameter, family)
    return np.stack([both, pp - both, qq - both, 1.0 - pp - qq + both], axis=-1)


@profiled(category="models")
def fit_dependence(
    p: Any, q: Any, first: Any, second: Any, family: Family = "gaussian"
) -> DependenceFit:
    """Choose the dependence parameter so the expected number of "both" equals the observed number.

    `p`, `q` are the two events' probabilities per pair; `first`, `second` are 0/1 outcomes. Observed counts at the Frechet
    bounds return the bound's parameter edge (rho of +/-0.999, clayton theta 40 or -0.999) instead of failing.
    """
    pp, qq = _clip(p), _clip(q)
    y1, y2 = np.asarray(first, dtype=float), np.asarray(second, dtype=float)
    if not (pp.shape == qq.shape == y1.shape == y2.shape):
        raise ValueError("p, q, first and second must have one entry per pair.")
    if pp.size == 0:
        raise ValueError("no pairs to fit.")
    observed = float((y1 * y2).sum())
    lo, hi = (-0.999, 0.999) if family == "gaussian" else (-0.999, 40.0)

    def gap(theta: float) -> float:
        return float(joint_probability(pp, qq, theta, family).sum()) - observed

    if gap(lo) >= 0.0:
        theta = lo
    elif gap(hi) <= 0.0:
        theta = hi
    else:
        theta = float(cast("float", brentq(gap, lo, hi, xtol=1e-10)))
    return DependenceFit(
        family=family,
        parameter=theta,
        n_pairs=int(pp.size),
        n_both=int(observed),
        expected_both_independent=float((pp * qq).sum()),
    )
