"""Opt-in check: the open-data build of 2016 against values other people published (ADR-0088).

Downloads Retrosheet's 2015, 2016 and 2017 files from the Chadwick Bureau mirror (about 45 MB) and parses them with
retrosheetpy, which takes several minutes, so it runs only when SABERMETRICSPY_BUILD_REAL is set:

    SABERMETRICSPY_BUILD_REAL=1 uv run pytest tests/test_build_real_2016.py

The published numbers below are the FanGraphs Guts! and leaderboard values for 2016, kept here as outside values to compare
with (ADR-0066); nothing in the package reads them. Each tolerance is a little more than the gap measured on 2026-12-17
(see docs/VERIFICATION.md), so a change that widens a gap fails here. The wOBA weights are the known exception: FanGraphs does
not publish enough of its method to match, and the gaps below (up to 0.09 on the triple weight, 0.04 on the others and on the scale) are what the
documented method gives.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import pytest

import sabermetricspy as sp
import sabermetricspy.constants as consts
from sabermetricspy.constants import get_fip_park_factor, use_constants
from sabermetricspy.constants_build import build_constants

pytestmark = pytest.mark.skipif(
    not os.environ.get("SABERMETRICSPY_BUILD_REAL"),
    reason="set SABERMETRICSPY_BUILD_REAL=1 to download and build 2015-2017 (several minutes)",
)

# field: (published 2016 value, largest accepted difference)
_PUBLISHED: dict[str, tuple[float, float]] = {
    "lg_woba": (0.318, 0.001),
    "lg_r_per_pa": (0.118, 0.001),
    "lg_r_per_w": (9.778, 0.002),
    "c_fip": (3.147, 0.002),
    "lg_era": (4.18990, 0.001),
    "lg_era_al": (4.20786, 0.001),
    "lg_era_nl": (4.17200, 0.001),
    "r_cs": (-0.41, 0.006),
    "lg_obp": (0.321583, 0.0005),
    "lg_slg": (0.417411, 0.0005),
    "lg_k_pct": (0.211196, 0.0005),
    "lg_bb_pct": (0.081744, 0.0005),
    "lg_wrc_per_pa": (0.121576, 0.0005),
    "lg_wrc_per_pa_al": (0.120064, 0.0005),
    "lg_wrc_per_pa_nl": (0.123159, 0.0005),
    "lg_wsb": (0.002238, 0.0001),
    "kwera_constant": (5.743329, 0.001),
    "lg_hr_per_fb": (0.128123, 0.003),
    # wOBA weights and scale: the measured gap, about 1.5 times over.
    "w_bb": (0.691, 0.004),
    "w_hbp": (0.721, 0.004),
    "w_1b": (0.878, 0.012),
    "w_2b": (1.242, 0.008),
    "w_3b": (1.569, 0.025),
    "w_hr": (2.015, 0.045),
    "woba_scale": (1.212, 0.06),
}
# FanGraphs' FIP park factor column, 2016 (100 = neutral, whole numbers).
_FIP_PARK_2016 = {
    "ARI": 101, "ATL": 97, "BAL": 103, "BOS": 99, "CHC": 100, "CHW": 100, "CIN": 103, "CLE": 101,
    "COL": 107, "DET": 101, "HOU": 99, "KCR": 98, "LAA": 99, "LAD": 98, "MIA": 97, "MIL": 102,
    "MIN": 102, "NYM": 98, "NYY": 104, "OAK": 98, "PHI": 102, "PIT": 99, "SDP": 99, "SEA": 98,
    "SFG": 95, "STL": 99, "TBR": 97, "TEX": 104, "TOR": 100, "WSN": 100,
}  # fmt: skip


@pytest.fixture(scope="module")
def built(tmp_path_factory: pytest.TempPathFactory) -> Any:
    directory: Path = tmp_path_factory.mktemp("constants")
    before = consts._constants_override  # pyright: ignore[reportPrivateUsage]
    try:
        report = build_constants(directory, seasons=[2015, 2016, 2017], use=True)
        assert report.built == [2015, 2016, 2017]
        yield sp.get_woba_weights(2016)
    finally:
        use_constants(before)


@pytest.mark.parametrize("field", list(_PUBLISHED))
def test_each_constant_is_within_the_measured_gap_of_the_published_value(
    built: Any, field: str
) -> None:
    published, tolerance = _PUBLISHED[field]
    assert getattr(built, field) == pytest.approx(published, abs=tolerance)


def test_siera_is_not_built(built: Any) -> None:
    assert built.siera_constant is None


def test_fip_park_factors_follow_the_published_column(built: Any) -> None:
    gaps = {t: abs(get_fip_park_factor(t, 2016) - v) for t, v in _FIP_PARK_2016.items()}
    assert max(gaps.values()) <= 2.5  # measured 1.8 with these three seasons
    assert sum(gaps.values()) / len(gaps) <= 1.0  # measured 0.64
