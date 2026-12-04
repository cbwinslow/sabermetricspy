"""VAA and HAA equal the exact arctangent at any angle, on every backend, and skip impossible trajectories."""

from __future__ import annotations

import math
from typing import Any

import duckdb
import narwhals as nw
import polars as pl
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from sabermetricspy.presets import prepare_statcast_pitches

# The drop from y = 50 ft to the front of the plate, doubled, as in the preset.
TWO_DY = 97.166


def _exact(v0: float, a: float, vy0: float, ay: float) -> float:
    """Angle in degrees from math.atan, the outside reference."""
    vy_f = -math.sqrt(vy0 * vy0 - TWO_DY * ay)
    return math.degrees(math.atan((v0 + a * (vy_f - vy0) / ay) / -vy_f))


def _frame(rows: list[dict[str, float]]) -> pl.DataFrame:
    return pl.DataFrame(
        rows, schema={k: pl.Float64 for k in ("vx0", "vy0", "vz0", "ax", "ay", "az")}
    )


def _row(vz0: float, vx0: float = 5.0, vy0: float = -130.0, ay: float = 28.0) -> dict[str, float]:
    return {"vx0": vx0, "vy0": vy0, "vz0": vz0, "ax": -8.0, "ay": ay, "az": -18.0}


@pytest.mark.parametrize("v0", [-5000.0, -320.0, -60.0, -5.0, 0.0, 5.0, 60.0, 320.0, 5000.0])
def test_any_angle_equals_the_exact_arctangent(v0: float) -> None:
    out = prepare_statcast_pitches(_frame([_row(vz0=v0, vx0=v0)]))
    assert out["vaa_sum"][0] == pytest.approx(_exact(v0, -18.0, -130.0, 28.0), abs=1e-4)
    assert out["haa_sum"][0] == pytest.approx(_exact(v0, -8.0, -130.0, 28.0), abs=1e-4)


@settings(max_examples=100, deadline=None)
@given(
    v0=st.floats(-1e4, 1e4),
    vy0=st.floats(-170.0, -70.0),  # slower than this can fail to reach the plate
    ay=st.floats(5.0, 40.0),
)
def test_angle_matches_the_exact_value_and_stays_within_90_degrees(
    v0: float, vy0: float, ay: float
) -> None:
    out = prepare_statcast_pitches(_frame([_row(vz0=v0, vy0=vy0, ay=ay)]))
    assert abs(out["vaa_sum"][0]) < 90.0
    assert out["vaa_sum"][0] == pytest.approx(_exact(v0, -18.0, vy0, ay), abs=1e-4)


@pytest.mark.parametrize("backend", ["polars", "lazy", "pandas", "pyarrow", "duckdb"])
def test_same_angles_and_no_helper_columns_on_every_backend(backend: str) -> None:
    rows = [_row(vz0=-6.0), _row(vz0=-320.0)]
    df = _frame(rows)
    native: Any = {
        "polars": lambda: df,
        "lazy": df.lazy,
        "pandas": df.to_pandas,
        "pyarrow": df.to_arrow,
        "duckdb": lambda: duckdb.from_arrow(df.to_arrow()),
    }[backend]()
    out = nw.from_native(prepare_statcast_pitches(native))
    got = (out.lazy().collect()).to_dict(as_series=False)
    expected = sorted(_exact(r["vz0"], -18.0, -130.0, 28.0) for r in rows)
    assert sorted(got["vaa_sum"]) == pytest.approx(expected, abs=1e-4)
    assert not [c for c in got if c.startswith("_")]


@pytest.mark.parametrize(
    "bad",
    [
        _row(vz0=-6.0, ay=0.0),  # no flight time can be solved
        _row(vz0=-6.0, vy0=-10.0, ay=28.0),  # the ball never reaches the plate
    ],
)
def test_impossible_trajectories_are_not_counted(bad: dict[str, float]) -> None:
    out = prepare_statcast_pitches(_frame([_row(vz0=-6.0), bad]))
    assert out["vaa_count"].to_list() == [1, 0]
    assert out["haa_count"].to_list() == [1, 0]
    assert out["vaa_sum"].to_list()[1] == 0.0
    assert math.isfinite(out["vaa_sum"].sum()) and math.isfinite(out["haa_sum"].sum())
