"""Fit the exponent of the Pythagorean winning percentage from past team seasons (Davenport and Woolner 1999;
Smyth and Patriot 2001; Miller 2007 for the derivation of the form).
"""

from __future__ import annotations

from typing import Any, Literal

import narwhals as nw
import numpy as np
from narwhals.typing import IntoDataFrame
from pydantic import BaseModel, ConfigDict

from sabermetricspy.telemetry import profiled


class PythagFit(BaseModel):
    """The least-squares exponent: `z` in (runs per game) ** z for Pythagenpat, or the exponent itself if fixed."""

    model_config = ConfigDict(frozen=True)

    form: str
    exponent: float
    rmse: float
    n: int
    grid_low: float
    grid_high: float


def _win_pct(rs: np.ndarray, ra: np.ndarray, gamma: np.ndarray | float) -> np.ndarray:
    return 1.0 / (1.0 + (ra / rs) ** gamma)


@profiled(category="valuation")
def fit_pythag_exponent(
    df: IntoDataFrame,
    *,
    rs_col: str = "rs",
    ra_col: str = "ra",
    games_col: str = "g",
    win_pct_col: str = "win_pct",
    form: Literal["pythagenpat", "fixed"] = "pythagenpat",
    grid: tuple[float, float, float] | None = None,
) -> PythagFit:
    """The exponent that minimises squared error of winning percentage, searched on a grid.

    `grid` is (low, high, step); the default is (0.2, 0.35, 0.001) for Pythagenpat and (1.5, 2.2, 0.001) for a fixed
    exponent. While the best value sits on an edge, the grid is widened by its own width on that side (up to ten
    times). Rows need positive runs scored, runs allowed and games; anything else raises `ValueError`.
    """
    if form not in ("pythagenpat", "fixed"):
        raise ValueError("form must be 'pythagenpat' or 'fixed'.")
    low, high, step = grid or ((0.2, 0.35, 0.001) if form == "pythagenpat" else (1.5, 2.2, 0.001))
    if not (step > 0 and high > low):
        raise ValueError("grid must be (low, high, step) with high above low and a positive step.")
    frame: Any = nw.from_native(df, eager_only=True)
    columns = [frame[c].to_numpy().astype(float) for c in (rs_col, ra_col, games_col, win_pct_col)]
    rs, ra, games, actual = columns
    if len(rs) == 0 or not all(np.isfinite(c).all() for c in columns):
        raise ValueError("Need at least one row and no missing values.")
    if (rs <= 0).any() or (ra <= 0).any() or (games <= 0).any():
        raise ValueError("Runs scored, runs allowed and games must be positive.")
    per_game = (rs + ra) / games

    def error(value: float) -> float:
        gamma = per_game**value if form == "pythagenpat" else value
        return float(np.mean((_win_pct(rs, ra, gamma) - actual) ** 2))

    width = high - low
    for _ in range(11):
        values = low + step * np.arange(round((high - low) / step) + 1)
        errors = np.array([error(float(v)) for v in values])
        best = int(np.argmin(errors))
        if 0 < best < len(values) - 1:
            return PythagFit(
                form=form,
                exponent=round(float(values[best]), 10),
                rmse=float(np.sqrt(errors[best])),
                n=len(rs),
                grid_low=float(values[0]),
                grid_high=float(values[-1]),
            )
        low, high = (low - width, high) if best == 0 else (low, high + width)
    raise ValueError("The best exponent stayed on the edge of the grid; check the inputs.")
