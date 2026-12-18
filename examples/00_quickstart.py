"""Quickstart: run this file as it is. It needs no data download and no constants table.

The players are made up. Plain rate statistics (AVG, OBP, SLG, OPS, ISO, BABIP) need only counts.
Metrics such as wOBA, wRC+ and FIP also need seasonal constants; see docs/CONSTANTS.md for how to get them.

    uv run python examples/00_quickstart.py
"""

import sys

import polars as pl

import sabermetricspy as sp
from sabermetricspy import Metric

sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]  # Windows consoles need this for tables

batting = pl.DataFrame(
    {
        "player_id": ["ann", "bob", "cy"],
        "season": [2024, 2024, 2024],
        "ab": [520, 480, 380],
        "h": [150, 120, 95],
        "b2": [30, 22, 15],
        "b3": [2, 1, 3],
        "hr": [25, 12, 8],
        "bb": [60, 55, 30],
        "hbp": [5, 8, 6],
        "sf": [5, 7, 4],
        "so": [110, 90, 80],
    }
)

result = sp.calculate(
    batting,
    metrics=[Metric.AVG, Metric.OBP, Metric.SLG, Metric.OPS, Metric.ISO, Metric.BABIP],
    by=["player_id", "season"],
)

with pl.Config(tbl_cols=-1, tbl_width_chars=160):
    print(result.df.select("player_id", "avg", "obp", "slg", "ops", "iso", "babip"))

print()
print(result.summary())  # every formula, its source and the columns it used
