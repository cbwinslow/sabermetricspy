"""Copula joint probabilities and dependence fit (ADR-0087)."""

from __future__ import annotations

import numpy as np
import pytest
from scipy.stats import multivariate_normal, norm

from sabermetricspy.models.copula import (
    Family,
    bivariate_normal_cdf,
    cell_probabilities,
    fit_dependence,
    joint_probability,
)


@pytest.mark.parametrize("rho", [-0.8, -0.3, 0.2, 0.6, 0.95])
def test_bivariate_normal_matches_scipy(rho: float) -> None:
    rng = np.random.default_rng(1)
    a, b = rng.normal(size=20), rng.normal(size=20)
    ref = [
        multivariate_normal(mean=[0, 0], cov=np.array([[1.0, rho], [rho, 1.0]])).cdf([x, y])  # pyright: ignore[reportArgumentType]
        for x, y in zip(a, b, strict=True)
    ]
    assert np.allclose(bivariate_normal_cdf(a, b, rho), ref, atol=1e-6)


def test_zero_dependence_is_the_product_and_cells_sum_to_one() -> None:
    p, q = np.array([0.1, 0.5, 0.9]), np.array([0.3, 0.5, 0.2])
    assert np.allclose(joint_probability(p, q, 0.0), p * q)
    cases: list[tuple[Family, float]] = [("gaussian", 0.4), ("clayton", 1.5), ("gaussian", -0.5)]
    for family, theta in cases:
        cells = cell_probabilities(p, q, theta, family)
        assert np.allclose(cells.sum(axis=1), 1.0) and (cells >= -1e-12).all()


def test_joint_stays_inside_frechet_bounds_and_orders_with_rho() -> None:
    p = q = np.array([0.3])
    lo, hi = joint_probability(p, q, -0.999)[0], joint_probability(p, q, 0.999)[0]
    assert lo >= 0.0 and hi <= 0.3 + 1e-9 and lo < 0.09 < hi
    assert joint_probability(p, q, 0.3)[0] > 0.09 > joint_probability(p, q, -0.3)[0]


def test_fit_recovers_known_correlation() -> None:
    rng = np.random.default_rng(7)
    n, rho = 400_000, 0.45
    z = rng.multivariate_normal([0, 0], [[1, rho], [rho, 1]], size=n)
    p = np.full(n, 0.35)
    q = np.full(n, 0.6)
    fit = fit_dependence(p, q, z[:, 0] <= norm.ppf(0.35), z[:, 1] <= norm.ppf(0.6))
    assert fit.parameter == pytest.approx(rho, abs=0.01)
    assert fit.n_pairs == n


def test_fit_independent_data_gives_near_zero_and_clayton_agrees_on_sign() -> None:
    rng = np.random.default_rng(3)
    n = 200_000
    p, q = np.full(n, 0.4), np.full(n, 0.4)
    a, b = rng.random(n) < 0.4, rng.random(n) < 0.4
    assert abs(fit_dependence(p, q, a, b).parameter) < 0.02
    both = a | (rng.random(n) < 0.0)
    assert fit_dependence(p, q, both, both).parameter > 0.9
    assert fit_dependence(p, q, a, ~a, "clayton").parameter < 0


def test_bad_input() -> None:
    with pytest.raises(ValueError):
        bivariate_normal_cdf(0.0, 0.0, 1.0)
    with pytest.raises(ValueError):
        fit_dependence([0.5, 0.5], [0.5], [1, 0], [1, 0])
    with pytest.raises(ValueError):
        joint_probability(0.5, 0.5, -1.0, "clayton")
