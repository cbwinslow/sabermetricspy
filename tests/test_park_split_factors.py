"""Split-season park factors: hand arithmetic, the home/road rules and the no-leak lag."""

from __future__ import annotations

from typing import Any

import duckdb
import narwhals as nw
import pandas as pd
import polars as pl
import pyarrow as pa
import pytest

from sabermetricspy.value.park import (
    lagged_park_factors,
    park_split_factors,
    raw_park_factor,
    shrink_to_neutral,
)

STATS = {"runs": ("runs", None), "hr": ("hr", "pa")}


def _rows() -> dict[str, list[Any]]:
    """2001: A and B each play two home games; A also hosts one elsewhere (park N), which counts for nobody."""
    games = [
        (2001, "A", "B", "PA", 10, 2, 40),
        (2001, "A", "B", "PA", 12, 2, 40),
        (2001, "A", "B", "N", 99, 9, 40),
        (2001, "B", "A", "PB", 8, 1, 40),
        (2001, "B", "A", "PB", 8, 0, 40),
    ]
    names = ["season", "home_team", "visiting_team", "park_id", "runs", "hr", "pa"]
    return {n: [g[i] for g in games] for i, n in enumerate(names)}


def _as_polars(frame: Any) -> pl.DataFrame:
    out = nw.from_native(frame)
    if isinstance(out, nw.LazyFrame):
        out = out.collect()
    return pl.DataFrame({c: out.get_column(c).to_list() for c in out.columns})


def _duck(data: dict[str, list[Any]]) -> Any:
    con = duckdb.connect()
    con.register("t", pa.table(data))
    return con.sql("SELECT * FROM t")


BACKENDS = {"polars": pl.DataFrame, "pandas": pd.DataFrame, "pyarrow": pa.table, "duckdb": _duck}


@pytest.mark.parametrize("backend", list(BACKENDS))
def test_split_factors_match_hand_arithmetic_and_skip_games_elsewhere(backend: str) -> None:
    out = _as_polars(park_split_factors(BACKENDS[backend](_rows()), STATS)).sort("team")
    a = out.row(0, named=True)
    assert (a["team"], a["park_id"], a["teams"], a["g_home"], a["g_road"]) == ("A", "PA", 2, 2, 2)
    # home 22 runs in 2 games, road 16 in 2: 11 * 2 / (1 * 8 + 11)
    assert a["runs_factor"] == pytest.approx(22 / 19, abs=1e-12)
    assert a["runs_factor"] == pytest.approx(raw_park_factor(11.0, 8.0, teams=2), abs=1e-12)
    # home 4 HR in 80 PA, road 1 in 80
    assert (a["hr_home_num"], a["hr_home_den"], a["hr_road_num"], a["hr_road_den"]) == (
        4,
        80,
        1,
        80,
    )
    assert a["hr_factor"] == pytest.approx(raw_park_factor(0.05, 0.0125, teams=2), abs=1e-12)
    b = out.row(1, named=True)
    assert b["runs_factor"] == pytest.approx(raw_park_factor(8.0, 11.0, teams=2), abs=1e-12)


def test_a_zero_denominator_gives_a_null_factor() -> None:
    data = _rows()
    data["pa"] = [0] * len(data["pa"])
    out = park_split_factors(pl.DataFrame(data), STATS)
    assert out["hr_factor"].null_count() == out.height


def _splits() -> dict[str, list[Any]]:
    return {
        "season": [2001, 2002, 2003, 2004],
        "park_id": ["P"] * 4,
        "g_home": [80, 40, 80, 80],
        "runs_factor": [1.30, 1.20, 1.10, 9.0],
        "runs_home_den": [80.0, 40.0, 80.0, 80.0],
    }


@pytest.mark.parametrize("backend", list(BACKENDS))
def test_lag_uses_only_earlier_seasons_with_weights_times_games(backend: str) -> None:
    out = _as_polars(lagged_park_factors(BACKENDS[backend](_splits()), ["runs"])).sort("season")
    got = {r["season"]: r for r in out.iter_rows(named=True)}
    assert 2001 not in got  # nothing earlier
    assert got[2002]["runs_avg"] == pytest.approx(1.30)
    # 2004 uses 2003, 2002, 2001 with weights 3, 2, 1 times games; its own 9.0 is never used
    expected = (3 * 80 * 1.10 + 2 * 40 * 1.20 + 1 * 80 * 1.30) / (3 * 80 + 2 * 40 + 1 * 80)
    assert got[2004]["runs_avg"] == pytest.approx(expected, abs=1e-12)
    assert (got[2004]["g_used"], got[2004]["seasons_used"], got[2004]["runs_n"]) == (200, 3, 200)


def test_changing_a_season_leaves_that_seasons_lagged_factor_unchanged() -> None:
    base = pl.DataFrame(_splits())
    changed = base.with_columns(
        pl.when(pl.col("season") == 2003)
        .then(5.0)
        .otherwise(pl.col("runs_factor"))
        .alias("runs_factor")
    )
    a, b = (lagged_park_factors(x, ["runs"]).sort("season") for x in (base, changed))
    same = a.filter(pl.col("season") <= 2003)["runs_avg"].to_list()
    assert same == b.filter(pl.col("season") <= 2003)["runs_avg"].to_list()
    assert (
        a.filter(pl.col("season") == 2004)["runs_avg"][0]
        != b.filter(pl.col("season") == 2004)["runs_avg"][0]
    )


def test_shrinking_keeps_more_with_more_data() -> None:
    assert shrink_to_neutral(1.30, trials=80, prior_trials=40) == pytest.approx(1.20)
    assert shrink_to_neutral(1.30, trials=0, prior_trials=40) == 1.0
    assert shrink_to_neutral(1.30, trials=50, prior_trials=0) == pytest.approx(1.30)
    assert shrink_to_neutral(1.30, trials=0, prior_trials=0) == 1.0
    many = shrink_to_neutral([1.30, float("nan")], trials=[80, 0], prior_trials=40)
    assert many == pytest.approx([1.20, 1.0])  # no data behind a factor means neutral


def test_invalid_input_is_rejected() -> None:
    with pytest.raises(ValueError, match="Missing columns"):
        park_split_factors(pl.DataFrame(_rows()), {"so": ("so", "pa")})
    with pytest.raises(ValueError):
        lagged_park_factors(pl.DataFrame(_splits()), ["runs"], weights=())
    with pytest.raises(ValueError):
        shrink_to_neutral(1.1, trials=-1, prior_trials=0)
