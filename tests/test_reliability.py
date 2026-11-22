"""Stabilization helpers recover a known stabilization point from simulated players."""

from __future__ import annotations

import numpy as np
import pytest

from sabermetricspy.uncertainty.reliability import (
    effective_sample_size,
    shrinkage_weight,
    spearman_brown,
    split_half_reliability,
    stabilization_from_reliability,
    variance_components_n50,
)


def _players(n50: float, players: int = 6000, mean: float = 0.3, seed: int = 11):
    """Beta-binomial players whose true stabilization point is `n50` by construction (alpha + beta)."""
    rng = np.random.default_rng(seed)
    p = rng.beta(mean * n50, (1 - mean) * n50, players)
    n = rng.integers(200, 800, players)
    return p, n, rng


def test_spearman_brown_known_values() -> None:
    assert spearman_brown(0.5) == pytest.approx(2 * 0.5 / 1.5)
    assert spearman_brown(0.0) == 0.0
    assert spearman_brown(1.0) == pytest.approx(1.0)
    assert spearman_brown(0.5, factor=1.0) == pytest.approx(0.5)
    assert np.isnan(spearman_brown(float("nan")))


def test_stabilization_from_reliability_round_trips() -> None:
    n50 = 120.0
    for n in (50.0, 120.0, 600.0):
        r = n / (n + n50)
        assert stabilization_from_reliability(r, n) == pytest.approx(n50)
    assert np.isnan(stabilization_from_reliability(0.0, 100.0))
    assert np.isnan(stabilization_from_reliability(-0.1, 100.0))


def test_shrinkage_weight_is_half_at_the_stabilization_point() -> None:
    assert shrinkage_weight(100.0, 100.0) == pytest.approx(0.5)
    assert shrinkage_weight(np.array([0.0, 100.0, 1e9]), 100.0) == pytest.approx([0.0, 0.5, 1.0])


@pytest.mark.parametrize("n50", [60.0, 200.0, 600.0])
def test_split_half_recovers_the_true_stabilization_point(n50: float) -> None:
    p, n, rng = _players(n50)
    half = n // 2
    a = rng.binomial(half, p) / half
    b = rng.binomial(half, p) / half
    res = split_half_reliability(a, b)
    # reliability at the full sample (about 2 * mean half size) implies n50
    got = stabilization_from_reliability(res.r_full, float(np.mean(2 * half)))
    assert got == pytest.approx(n50, rel=0.25)


@pytest.mark.parametrize("n50", [60.0, 200.0, 600.0])
def test_variance_components_recovers_the_true_stabilization_point(n50: float) -> None:
    p, n, rng = _players(n50)
    means = rng.binomial(n, p) / n
    league = float(np.sum(means * n) / np.sum(n))
    got = variance_components_n50(means, n, league * (1 - league))
    assert got == pytest.approx(n50, rel=0.25)


def test_no_skill_gives_infinite_stabilization_point() -> None:
    rng = np.random.default_rng(3)
    n = rng.integers(200, 800, 4000)
    means = rng.binomial(n, 0.3) / n
    got = variance_components_n50(means, n, 0.3 * 0.7)
    assert np.isinf(got) or got > 5000.0


def test_split_half_guards() -> None:
    assert np.isnan(split_half_reliability(np.array([1.0, 2.0]), np.array([1.0, 2.0])).r_half)
    assert np.isnan(split_half_reliability(np.ones(10), np.arange(10.0)).r_half)
    with pytest.raises(ValueError):
        split_half_reliability(np.ones(3), np.ones(4))
    res = split_half_reliability(np.array([1.0, 2.0, 3.0, np.nan]), np.array([1.1, 2.1, 2.9, 5.0]))
    assert res.n_players == 3 and res.r_half > 0.99


def test_effective_sample_size_is_the_harmonic_mean() -> None:
    assert effective_sample_size(np.array([100.0, 100.0])) == pytest.approx(100.0)
    assert effective_sample_size(np.array([100.0, 400.0])) == pytest.approx(160.0)
    assert np.isnan(effective_sample_size(np.array([float("nan")])))


@pytest.mark.parametrize("n50", [50.0, 150.0, 500.0])
def test_split_half_with_skewed_sample_sizes_needs_the_harmonic_mean(n50: float) -> None:
    """Sample sizes are strongly skewed (as in real seasons); the harmonic mean recovers the truth and the arithmetic mean does not."""
    rng = np.random.default_rng(5)
    players = 20000
    p = rng.beta(0.3 * n50, 0.7 * n50, players)
    n = np.clip(np.exp(rng.normal(np.log(300), 0.9, players)), 40, 4000).astype(int)
    half = n // 2
    res = split_half_reliability(rng.binomial(half, p) / half, rng.binomial(half, p) / half)
    good = stabilization_from_reliability(res.r_full, effective_sample_size(2 * half))
    bad = stabilization_from_reliability(res.r_full, float(np.mean(2 * half)))
    assert good == pytest.approx(n50, rel=0.15)
    assert abs(bad - n50) > abs(good - n50)
