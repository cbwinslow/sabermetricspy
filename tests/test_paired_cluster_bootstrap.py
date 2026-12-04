"""paired_cluster_bootstrap against scipy.stats.bootstrap and a direct row-repeating implementation."""

from __future__ import annotations

from typing import Any, Literal

import numpy as np
import pandas as pd
import polars as pl
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from scipy.stats import bootstrap

from sabermetricspy.evaluation import log_loss, paired_cluster_bootstrap, rmse


def _data(seed: int = 7, rows: int = 300, clusters: int = 40) -> pl.DataFrame:
    rng = np.random.default_rng(seed)
    p = rng.uniform(0.05, 0.95, rows)
    return pl.DataFrame(
        {
            "g": rng.integers(0, clusters, rows),
            "y": (rng.random(rows) < p).astype(float),
            "a": np.clip(p + rng.normal(0, 0.2, rows), 0.01, 0.99),
            "b": np.clip(p + rng.normal(0, 0.05, rows), 0.01, 0.99),
            "w": rng.integers(1, 9, rows).astype(float),
        }
    )


def _direct(df: pl.DataFrame, loss: str) -> Any:
    """Return f(cluster indices) = loss(a) - loss(b) on the rows of those clusters, repeats included."""
    ids = np.unique(df["g"].to_numpy())
    rows = [np.flatnonzero(df["g"].to_numpy() == c) for c in ids]
    y, a, b, w = (df[c].to_numpy() for c in ("y", "a", "b", "w"))

    def score(f: np.ndarray, i: np.ndarray) -> float:
        if loss == "mae":
            return float(np.average(np.abs(f[i] - y[i]), weights=w[i]))
        if loss == "log_loss":
            ll = -(y[i] * np.log(f[i]) + (1 - y[i]) * np.log(1 - f[i]))
            return float(np.average(ll, weights=w[i]))
        mse = float(np.average((f[i] - y[i]) ** 2, weights=w[i]))
        return float(np.sqrt(mse)) if loss == "rmse" else mse

    def statistic(sample: np.ndarray) -> float:
        i = np.concatenate([rows[int(k)] for k in sample])
        return score(a, i) - score(b, i)

    return statistic, len(ids)


@pytest.mark.parametrize("loss", ["mse", "rmse", "mae", "log_loss"])
def test_matches_scipy_over_cluster_indices(
    loss: Literal["mse", "rmse", "mae", "log_loss"],
) -> None:
    df = _data()
    ours = paired_cluster_bootstrap(
        df, "y", "a", "b", cluster_col="g", loss=loss, weight_col="w", n_resamples=200, seed=11
    )
    statistic, n = _direct(df, loss)
    ref = bootstrap(
        (np.arange(n),),
        statistic,
        n_resamples=200,
        method="percentile",
        vectorized=False,
        rng=np.random.default_rng(11),
    )
    assert ours.n_clusters == n
    assert ours.difference == pytest.approx(statistic(np.arange(n)), abs=1e-12)
    assert np.sort(ours.draws) == pytest.approx(np.sort(ref.bootstrap_distribution), abs=1e-12)
    assert ours.ci_lower == pytest.approx(ref.confidence_interval.low, abs=1e-12)
    assert ours.ci_upper == pytest.approx(ref.confidence_interval.high, abs=1e-12)
    assert ours.std_err == pytest.approx(ref.standard_error, abs=1e-12)


def test_point_losses_match_the_scoring_functions() -> None:
    df = _data()
    cases: tuple[tuple[Literal["rmse", "log_loss"], Any], ...] = (
        ("rmse", rmse),
        ("log_loss", log_loss),
    )
    for name, fn in cases:
        out = paired_cluster_bootstrap(df, "y", "a", "b", cluster_col="g", loss=name)
        assert out.loss_a == pytest.approx(fn(df, "a", "y"), abs=1e-12)
        assert out.loss_b == pytest.approx(fn(df, "b", "y"), abs=1e-12)


def test_hand_computed_difference() -> None:
    df = pl.DataFrame(
        {"y": [0.0, 0.0, 0.0], "a": [1.0, 1.0, 2.0], "b": [0.0, 1.0, 0.0], "g": ["x", "x", "z"]}
    )
    out = paired_cluster_bootstrap(df, "y", "a", "b", cluster_col="g", n_resamples=50)
    assert out.loss_a == pytest.approx(2.0)
    assert out.loss_b == pytest.approx(1.0 / 3.0)
    assert (out.n_obs, out.n_clusters) == (3, 2)
    # Only cluster x (difference 0.5), only z (4), or one of each (5/3) can be drawn.
    assert set(np.round(out.draws, 10)) <= {0.5, 4.0, round(5.0 / 3.0, 10)}


@settings(max_examples=25, deadline=None)
@given(seed=st.integers(0, 10_000))
def test_swapping_forecasts_flips_the_sign(seed: int) -> None:
    df = _data(seed, rows=60, clusters=8)
    ab = paired_cluster_bootstrap(df, "y", "a", "b", cluster_col="g", n_resamples=40)
    ba = paired_cluster_bootstrap(df, "y", "b", "a", cluster_col="g", n_resamples=40)
    same = paired_cluster_bootstrap(df, "y", "a", "a", cluster_col="g", n_resamples=40)
    assert np.array(ab.draws) == pytest.approx(-np.array(ba.draws))
    assert ab.difference == pytest.approx(-ba.difference)
    assert set(same.draws) == {0.0}


def test_same_answer_across_backends_and_row_order() -> None:
    df = _data()
    frames: list[Any] = [df, pd.DataFrame(df.to_dict(as_series=False)), df.to_arrow(), df.reverse()]
    out = [
        paired_cluster_bootstrap(f, "y", "a", "b", cluster_col="g", n_resamples=50) for f in frames
    ]
    for other in out[1:]:
        assert np.array(other.draws) == pytest.approx(np.array(out[0].draws), abs=1e-12)


@pytest.mark.parametrize(
    ("change", "kwargs"),
    [
        ({"g": [1, 1]}, {}),
        ({"g": [1, None]}, {}),
        ({"a": [0.5, None]}, {}),
        ({"a": [0.5, 1.5]}, {"loss": "log_loss"}),
        ({"w": [1.0, 0.0]}, {"weight_col": "w"}),
        ({}, {"loss": "brier"}),
        ({}, {"n_resamples": 1}),
        ({}, {"confidence_level": 1.0}),
    ],
)
def test_invalid_input_raises(change: dict[str, list[Any]], kwargs: dict[str, Any]) -> None:
    base = {"y": [0.0, 1.0], "a": [0.4, 0.6], "b": [0.5, 0.5], "g": [1, 2], "w": [1.0, 1.0]}
    with pytest.raises(ValueError):
        paired_cluster_bootstrap(
            pl.DataFrame(base | change), "y", "a", "b", cluster_col="g", **kwargs
        )
