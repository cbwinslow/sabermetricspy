"""Metrics that need no seasonal constants must work on a fresh install with no constants table."""

from pathlib import Path

import polars as pl
import pytest

import sabermetricspy as sp
from sabermetricspy import Metric, constants
from sabermetricspy.types.context import ConstantsNotFoundError


@pytest.fixture
def no_constants(monkeypatch: pytest.MonkeyPatch) -> None:
    """Behave like a fresh install: no constants folder exists."""

    def missing() -> Path:
        raise ConstantsNotFoundError(
            "No seasonal constants found. Run `sabermetrics constants update`."
        )

    monkeypatch.setattr(constants, "constants_dir", missing)
    monkeypatch.setattr(constants, "_TABLES", {})


def _batting() -> pl.DataFrame:
    return pl.DataFrame(
        {
            "player_id": ["a", "b"],
            "season": [2024, 2024],
            "ab": [500, 400],
            "h": [150, 100],
            "b2": [30, 20],
            "b3": [2, 1],
            "hr": [25, 10],
            "bb": [60, 40],
            "hbp": [5, 3],
            "sf": [5, 4],
        }
    )


def test_plain_rate_stats_work_without_constants(no_constants: None) -> None:
    res = sp.calculate(
        _batting(),
        metrics=[Metric.AVG, Metric.OBP, Metric.SLG, Metric.OPS],
        by=["player_id", "season"],
    )
    row = res.df.filter(pl.col("player_id") == "a").row(0, named=True)
    assert row["avg"] == pytest.approx(150 / 500)


def test_a_metric_that_needs_constants_still_says_how_to_get_them(no_constants: None) -> None:
    with pytest.raises(ConstantsNotFoundError, match="constants update"):
        sp.calculate(_batting(), metrics=[Metric.WOBA], by=["player_id", "season"])
