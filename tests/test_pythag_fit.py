"""Fitting the Pythagorean exponent: recovery of a known value, agreement with the library metric, input checks."""

from typing import Any

import numpy as np
import pandas as pd
import polars as pl
import pytest

from sabermetricspy.value.pythag import fit_pythag_exponent


def _teams(z: float, form: str = "pythagenpat") -> pl.DataFrame:
    """Winning percentages generated exactly from an exponent."""
    rng = np.random.default_rng(1)
    rs, ra = rng.uniform(550, 900, 60), rng.uniform(550, 900, 60)
    g = np.full(60, 162.0)
    gamma = ((rs + ra) / g) ** z if form == "pythagenpat" else z
    return pl.DataFrame(
        {"rs": rs, "ra": ra, "g": g, "win_pct": rs**gamma / (rs**gamma + ra**gamma)}
    )


@pytest.mark.parametrize(("form", "truth"), [("pythagenpat", 0.281), ("fixed", 1.87)])
def test_recovers_the_exponent_that_made_the_data(form: str, truth: float) -> None:
    fit = fit_pythag_exponent(_teams(truth, form), form=form)  # type: ignore[arg-type]
    assert fit.exponent == pytest.approx(truth, abs=1e-9)
    assert fit.rmse == pytest.approx(0.0, abs=1e-12)
    assert fit.n == 60


def test_hand_value_for_one_team() -> None:
    # 800 scored, 700 allowed, exponent 2: 640000 / (640000 + 490000)
    one = pl.DataFrame({"rs": [800], "ra": [700], "g": [162], "win_pct": [640000 / 1130000]})
    assert fit_pythag_exponent(one, form="fixed").exponent == pytest.approx(2.0, abs=1e-9)


def test_grid_widens_until_the_best_value_is_inside() -> None:
    fit = fit_pythag_exponent(_teams(0.40))
    assert fit.exponent == pytest.approx(0.40, abs=1e-9)
    assert fit.grid_high > 0.40


def test_pandas_matches_polars() -> None:
    frame = _teams(0.281)
    assert fit_pythag_exponent(pd.DataFrame(frame.to_dict(as_series=False))) == fit_pythag_exponent(
        frame
    )


@pytest.mark.parametrize(
    "bad",
    [
        {"rs": [0], "ra": [700], "g": [162], "win_pct": [0.5]},
        {"rs": [700], "ra": [700], "g": [0], "win_pct": [0.5]},
        {"rs": [700], "ra": [700], "g": [162], "win_pct": [None]},
    ],
)
def test_bad_rows_raise(bad: dict[str, Any]) -> None:
    with pytest.raises(ValueError):
        fit_pythag_exponent(pl.DataFrame(bad, strict=False))


def test_unknown_form_and_grid_raise() -> None:
    with pytest.raises(ValueError):
        fit_pythag_exponent(_teams(0.281), form="other")  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        fit_pythag_exponent(_teams(0.281), grid=(0.3, 0.2, 0.001))
