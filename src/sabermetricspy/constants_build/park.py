"""Park factors from Retrosheet game logs (ADR-0088).

Per season, `season_park_table` turns one row per game (both teams' runs, home runs, FIP numerator and the game's outs)
into each team's home and road rates and raw factor with `park_split_factors`. `park_table` then follows the
FanGraphs Library article "5 Year Regressed Park Factors" (already implemented in `sabermetricspy.value.park`): the
composite factor `(raw + 1) / 2`, a games-weighted average of up to five seasons centred on the season (only seasons
the team played in the same park), and the regression `1 - (1 - factor) * X` that depends on the seasons used.

Three factors are built per team and season, all on the 100 scale: runs (`basic_1yr` from the season alone,
`basic_5yr` regressed over the window), home runs (`hr_factor`) and FIP (`fip_factor`, the raw ratio of home to road
FIP built the same way as the runs factor). Where each sits against published values is in docs/VERIFICATION.md.
"""

from __future__ import annotations

from collections.abc import Mapping

import polars as pl

from sabermetricspy.constants_build.sources import BuildError
from sabermetricspy.value.park import YEARS_TO_REGRESSION, park_split_factors

# Retrosheet team ids to the abbreviations the constants files use (one per franchise; see fetch.TEAM_ABBR).
TEAM_ABBR: dict[str, str] = {
    "ANA": "LAA",
    "CAL": "LAA",
    "ARI": "ARI",
    "ATH": "OAK",
    "ATL": "ATL",
    "BAL": "BAL",
    "BOS": "BOS",
    "CHA": "CHW",
    "CHN": "CHC",
    "CIN": "CIN",
    "CLE": "CLE",
    "COL": "COL",
    "DET": "DET",
    "FLO": "MIA",
    "HOU": "HOU",
    "KCA": "KCR",
    "LAN": "LAD",
    "MIA": "MIA",
    "MIL": "MIL",
    "MIN": "MIN",
    "MON": "WSN",
    "NYA": "NYY",
    "NYN": "NYM",
    "OAK": "OAK",
    "PHI": "PHI",
    "PIT": "PIT",
    "SDN": "SDP",
    "SEA": "SEA",
    "SFN": "SFG",
    "SLN": "STL",
    "TBA": "TBR",
    "TEX": "TEX",
    "TOR": "TOR",
    "WAS": "WSN",
}
WINDOW_HALF_WIDTH = 2
"""Seasons on each side of the target season in the regression window (five in all)."""

_FACTORS = ("runs", "hr", "fip")


def _raw(home: pl.Expr, road: pl.Expr, teams: pl.Expr) -> pl.Expr:
    return home * teams / ((teams - 1) * road + home)


def season_park_table(rows: pl.DataFrame, c_fip: float) -> pl.DataFrame:
    """One season's raw factors (1.00 is neutral): `team, park_id, teams, g_home, runs, hr, fip`.

    `rows` has one row per game with `season, home_team, visiting_team, park_id, runs, hr, fip_numerator, outs`
    (both teams combined). The FIP rate is `3 * numerator / outs + c_fip`, the FIP a pitcher would post in those
    games, so the ratio is on the FIP scale and not on its numerator alone.
    """
    split = park_split_factors(
        rows,
        {"runs": ("runs", None), "hr": ("hr", None), "fip": ("fip_numerator", "outs")},
    )
    if not isinstance(split, pl.DataFrame):  # pragma: no cover - the input is a polars frame
        raise BuildError("park_split_factors did not return a polars frame.")
    fip_home = pl.col("fip_home_num") / pl.col("fip_home_den") * 3.0 + c_fip
    fip_road = pl.col("fip_road_num") / pl.col("fip_road_den") * 3.0 + c_fip
    table = split.with_columns(
        _raw(fip_home, fip_road, pl.col("teams")).alias("fip_factor"),
    ).select(
        "team",
        "park_id",
        "teams",
        "g_home",
        pl.col("runs_factor").alias("runs"),
        pl.col("hr_factor").alias("hr"),
        pl.col("fip_factor").alias("fip"),
    )
    missing = table.filter(pl.any_horizontal(pl.col("runs", "hr", "fip").is_null()))
    if missing.height:
        raise BuildError(
            f"A park factor cannot be computed for {missing['team'].to_list()[:3]}: "
            "home or road games with no runs, home runs or outs. Use more games."
        )
    return table


def _regress(composite: float, years: int) -> float:
    return 1.0 - (1.0 - composite) * YEARS_TO_REGRESSION[min(years, 4)]


def park_table(
    tables: Mapping[int, pl.DataFrame], season: int, *, half_width: int = WINDOW_HALF_WIDTH
) -> pl.DataFrame:
    """Park factors for `season` on the 100 scale, one row per team.

    Columns: `team` (Retrosheet id), `abbr`, `park_id`, `seasons` (seasons in the window), `basic_1yr`, `basic_5yr`,
    `hr_factor`, `fip_factor` (the FIP factor over the window, whole-season composite, regressed like `basic_5yr`).
    """
    if season not in tables:
        raise BuildError(f"No park data for {season}.")
    current = tables[season]
    out: list[dict[str, object]] = []
    for row in current.iter_rows(named=True):
        window = []
        for s in range(season - half_width, season + half_width + 1):
            t = tables.get(s)
            if t is None:
                continue
            hit = t.filter((pl.col("team") == row["team"]) & (pl.col("park_id") == row["park_id"]))
            if hit.height:
                window.append(hit.row(0, named=True))
        games = sum(w["g_home"] for w in window)
        years = len(window)
        entry: dict[str, object] = {
            "team": row["team"],
            "abbr": TEAM_ABBR.get(str(row["team"])),
            "park_id": row["park_id"],
            "seasons": years,
        }
        if entry["abbr"] is None:
            raise BuildError(
                f"{season}: no abbreviation for team {row['team']!r}; add it to TEAM_ABBR."
            )
        entry["basic_1yr"] = 100.0 * (row["runs"] + 1.0) / 2.0
        for key, name in (("runs", "basic_5yr"), ("hr", "hr_factor"), ("fip", "fip_factor")):
            average = sum(w[key] * w["g_home"] for w in window) / games
            entry[name] = 100.0 * _regress((average + 1.0) / 2.0, years)
        out.append(entry)
    return pl.DataFrame(out).sort("abbr")


__all__ = ["TEAM_ABBR", "WINDOW_HALF_WIDTH", "park_table", "season_park_table"]
