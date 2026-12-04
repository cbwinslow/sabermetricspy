"""No metric may change its answer with the integer width of its count columns (ADR-0086)."""

from __future__ import annotations

import warnings
from typing import Any

import polars as pl
import pytest

import sabermetricspy as sp
from sabermetricspy.registry import REGISTRY
from sabermetricspy.schema import COUNT_COLUMNS

# Real-looking values for a losing team season and for a handful of games; unnamed columns get a small number.
TEAM = {
    "ab": 5678,
    "pa": 6300,
    "h": 1603,
    "b1": 1086,
    "b2": 333,
    "b3": 32,
    "hr": 152,
    "bb": 462,
    "ibb": 30,
    "ubb": 432,
    "hbp": 60,
    "sf": 45,
    "sh": 40,
    "so": 1400,
    "sb": 90,
    "cs": 30,
    "gidp": 116,
    "outs": 4350,
    "bf": 6200,
    "g": 162,
    "pitches": 24000,
    "r": 600,
    "rs": 600,
    "ra": 850,
    "er": 780,
    "w": 60,
    "l": 102,
}
GAMES = {
    "ab": 120,
    "pa": 127,
    "h": 60,
    "b1": 40,
    "b2": 12,
    "b3": 2,
    "hr": 6,
    "bb": 25,
    "ibb": 2,
    "ubb": 23,
    "hbp": 2,
    "sf": 2,
    "sh": 1,
    "so": 40,
    "sb": 5,
    "cs": 2,
    "gidp": 4,
    "outs": 100,
    "bf": 127,
    "g": 6,
    "pitches": 127,
    "r": 20,
    "rs": 20,
    "ra": 35,
    "er": 30,
    "w": 2,
    "l": 4,
}
CASES = {
    "team": (TEAM, 40, (pl.Int16, pl.UInt16, pl.Int32, pl.UInt32, pl.UInt64)),
    "games": (GAMES, 3, (pl.Int8, pl.UInt8)),
}
RC_COUNTS = {"h": 1603, "b2": 333, "b3": 32, "hr": 152, "bb": 462, "ab": 5678}


def _inputs(name: str) -> list[str]:
    optional = {c for reg in REGISTRY.resolve_dag([name]) for c in reg.spec.optional_columns}
    made = {spec.name for spec in REGISTRY.all_specs()}
    return sorted(set(REGISTRY.required_base_columns([name])) | (optional - made))


def _value(name: str, frame: pl.DataFrame) -> float | None:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        result = sp.calculate(frame, name, season=2024)
    return result.df[name].cast(pl.Float64).to_list()[0]


@pytest.mark.parametrize("name", sorted(spec.name for spec in REGISTRY.all_specs()))
def test_metric_ignores_integer_width(name: str) -> None:
    columns = _inputs(name)
    for label, (sizes, other, dtypes) in CASES.items():
        data = {c: [sizes.get(c, other)] for c in columns}
        expected = _value(name, pl.DataFrame(data, schema=dict.fromkeys(columns, pl.Int64)))
        for dtype in dtypes:
            got = _value(name, pl.DataFrame(data, schema=dict.fromkeys(columns, dtype)))
            assert got == pytest.approx(expected, rel=1e-9, nan_ok=True), f"{label} {dtype}"


def test_every_declared_input_is_a_known_count_column() -> None:
    made = {spec.name for spec in REGISTRY.all_specs()}
    inputs = {
        c for spec in REGISTRY.all_specs() for c in (*spec.required_columns, *spec.optional_columns)
    }
    assert inputs - made - COUNT_COLUMNS == set()


@pytest.mark.parametrize("backend", ["polars", "lazy", "pandas", "pyarrow", "duckdb"])
def test_runs_created_from_16_bit_counts_on_every_backend(backend: str) -> None:
    frame = pl.DataFrame(
        {k: [v] for k, v in RC_COUNTS.items()}, schema=dict.fromkeys(RC_COUNTS, pl.Int16)
    )
    native: Any = frame
    if backend == "lazy":
        native = frame.lazy()
    elif backend == "pandas":
        native = frame.to_pandas()
    elif backend == "pyarrow":
        native = frame.to_arrow()
    elif backend == "duckdb":
        duckdb = pytest.importorskip("duckdb")
        native = duckdb.from_arrow(frame.to_arrow())
    result = sp.calculate(native, "rc_basic", season=2024)
    out = result.to_polars()
    assert out["rc_basic"].to_list()[0] == pytest.approx(826.0, abs=0.5)


def test_only_count_columns_are_widened() -> None:
    frame = pl.DataFrame(
        {"season": [2024], "player_id": [7], **{k: [v] for k, v in RC_COUNTS.items()}},
        schema_overrides=dict.fromkeys(["season", "player_id", *RC_COUNTS], pl.Int16),
    )
    out = sp.calculate(frame, "rc_basic", season=2024).df
    assert out["season"].dtype == pl.Int16
    assert out["player_id"].dtype == pl.Int16
    assert out["h"].dtype == pl.Int64
