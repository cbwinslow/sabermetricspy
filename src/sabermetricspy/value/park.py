"""Park factor calculation following the FanGraphs Library "5 Year Regressed Park Factors" article.

https://library.fangraphs.com/park-factors-5-year-regressed/ gives, with home and road runs per game H and R
and T teams in the league:

    raw PF   = H * T / ((T - 1) * R + H)
    iPF      = (raw PF + 1) / 2                     (the composite factor, applied to composite statistics)
    final PF = 1 - (1 - iPF) * X                    (X by the number of seasons of data used)

The article centers a window of up to five seasons on the season in question; choosing that window needs
multi-season home and road splits, so it is left to the caller. Factors here use 1.00 as neutral.

From per-game rows, `park_split_factors` builds each team-season's home and road totals and its raw factor,
`lagged_park_factors` averages a park's factors over earlier seasons only, and `shrink_to_neutral` pulls an
average toward 1.00 by the number of games (or other trials) behind it.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

import narwhals as nw
import numpy as np
from narwhals.typing import IntoFrame

from sabermetricspy.telemetry import profiled

# Share of the distance from neutral that is kept, by seasons of data (4 or more share the last value).
YEARS_TO_REGRESSION: dict[int, float] = {1: 0.6, 2: 0.7, 3: 0.8, 4: 0.9}


@profiled(category="valuation")
def raw_park_factor(home_runs_per_game: float, road_runs_per_game: float, *, teams: int) -> float:
    """Raw park factor H*T / ((T-1)*R + H) from home and road runs per game and the team count."""
    if road_runs_per_game <= 0 or home_runs_per_game < 0 or teams < 2:
        raise ValueError(
            "Need positive road runs per game, non-negative home runs per game, teams >= 2."
        )
    return home_runs_per_game * teams / ((teams - 1) * road_runs_per_game + home_runs_per_game)


@profiled(category="valuation")
def composite_park_factor(raw_factor: float) -> float:
    """Composite (halved) factor (raw + 1) / 2, the scale FanGraphs applies to wRC+, ERA- and similar."""
    return (raw_factor + 1.0) / 2.0


@profiled(category="valuation")
def regress_park_factor(composite_factor: float, *, years: int) -> float:
    """Regress a composite factor toward 1.00: 1 - (1 - factor) * X, with X from the seasons of data used."""
    if years < 1:
        raise ValueError("years must be at least 1.")
    x = YEARS_TO_REGRESSION[min(years, 4)]
    return 1.0 - (1.0 - composite_factor) * x


@profiled(category="valuation")
def park_split_factors(
    games: IntoFrame,
    stats: Mapping[str, tuple[str, str | None]],
    *,
    season_col: str = "season",
    home_col: str = "home_team",
    away_col: str = "visiting_team",
    park_col: str = "park_id",
) -> Any:
    """Home and road totals and raw park factors, one row per team-season.

    `games` has one row per game. `stats` maps a name to `(numerator column, denominator column)`; both columns
    already add the two teams, and a denominator of `None` means a rate per game. A team's park is where it
    played most home games that season (ties: the smallest park id). Its home games are its home games there;
    its road games are its games as the visitor at the opponent's own park, so games anywhere else enter neither
    side. Counts are summed before dividing. `factor = h * T / ((T - 1) * r + h)` (`raw_park_factor`), with `h`
    and `r` the home and road rates and `T` the number of home teams that season; it is null when a denominator
    or both rates are zero.

    Returns the input's dataframe type with `season, team, park_id, teams, g_home, g_road` and, per statistic,
    `<name>_home_num, <name>_home_den, <name>_road_num, <name>_road_den, <name>_factor`.
    """
    if not stats:
        raise ValueError("stats must name at least one statistic.")
    frame: Any = nw.from_native(games)
    value_cols = sorted({c for pair in stats.values() for c in pair if c is not None})
    needed = [season_col, home_col, away_col, park_col, *value_cols]
    missing = [c for c in needed if c not in frame.collect_schema().names()]
    if missing:
        raise ValueError(f"Missing columns: {missing}.")
    g = frame.select(
        nw.col(season_col).alias("season"),
        nw.col(home_col).alias("team"),
        nw.col(away_col).alias("visitor"),
        nw.col(park_col).alias("park_id"),
        *[nw.col(c).cast(nw.Float64).alias(f"_{c}") for c in value_cols],
    )
    counts = g.group_by("season", "team", "park_id").agg(nw.len().alias("n"))
    most = counts.group_by("season", "team").agg(nw.col("n").max().alias("n"))
    primary = (
        counts.join(most, on=["season", "team", "n"], how="inner")
        .group_by("season", "team")
        .agg(nw.col("park_id").min())
    )
    at_home_park = g.join(primary, on=["season", "team", "park_id"], how="inner")

    def totals(by: str, side: str) -> Any:
        sums = [nw.col(f"_{c}").sum().alias(f"{side}_{c}") for c in value_cols]
        return at_home_park.group_by("season", by).agg(nw.len().alias(f"g_{side}"), *sums)

    teams = primary.group_by("season").agg(nw.len().alias("teams"))
    out = (
        primary.join(teams, on="season", how="inner")
        .join(totals("team", "home"), on=["season", "team"], how="inner")
        .join(
            totals("visitor", "road").rename({"visitor": "team"}),
            on=["season", "team"],
            how="inner",
        )
    )
    columns: list[Any] = []
    for name, (num, den) in stats.items():
        for side in ("home", "road"):
            columns.append(nw.col(f"{side}_{num}").alias(f"{name}_{side}_num"))
            source = f"g_{side}" if den is None else f"{side}_{den}"
            columns.append(nw.col(source).cast(nw.Float64).alias(f"{name}_{side}_den"))
    out = out.with_columns(*columns)
    factors: list[Any] = []
    for name in stats:
        home = nw.col(f"{name}_home_num") / nw.col(f"{name}_home_den")
        road = nw.col(f"{name}_road_num") / nw.col(f"{name}_road_den")
        bottom = (nw.col("teams") - 1) * road + home
        defined = (nw.col(f"{name}_home_den") > 0) & (nw.col(f"{name}_road_den") > 0) & (bottom > 0)
        factors.append(
            nw.when(defined).then(home * nw.col("teams") / bottom).alias(f"{name}_factor")
        )
    stat_cols = [
        f"{n}_{s}"
        for n in stats
        for s in ("home_num", "home_den", "road_num", "road_den", "factor")
    ]
    out = out.with_columns(*factors).select(
        "season", "team", "park_id", "teams", "g_home", "g_road", *stat_cols
    )
    return nw.to_native(out)


@profiled(category="valuation")
def lagged_park_factors(
    splits: IntoFrame, stats: Sequence[str], *, weights: Sequence[float] = (3.0, 2.0, 1.0)
) -> Any:
    """For each park and season, the average raw factor of the seasons before it (never the season itself).

    `splits` is the output of `park_split_factors`. `weights[0]` applies to the season before, `weights[1]` to
    two before, and so on; each season also counts in proportion to its home games. Seasons in which the park was
    not a primary home park are skipped.

    Returns `season, park_id, seasons_used, g_used` and, per statistic, `<name>_avg` (the weighted average) and
    `<name>_n` (the unweighted home denominator behind it: games, or plate appearances, and so on). A park and
    season with no earlier data has no row. Rows also appear for seasons after the last one in `splits`.
    """
    if not weights or any(w <= 0 for w in weights):
        raise ValueError("weights must be positive and not empty.")
    if not stats:
        raise ValueError("stats must name at least one statistic.")
    frame: Any = nw.from_native(splits)
    parts = []
    for lag, weight in enumerate(weights, start=1):
        columns: list[Any] = [
            (nw.col("season") + lag).alias("season"),
            nw.col("park_id"),
            nw.col("g_home").cast(nw.Float64).alias("_g"),
        ]
        for name in stats:
            used = ~nw.col(f"{name}_factor").is_null()
            share = weight * nw.col("g_home").cast(nw.Float64)
            columns += [
                nw.when(used)
                .then(share * nw.col(f"{name}_factor"))
                .otherwise(0.0)
                .alias(f"_{name}_sum"),
                nw.when(used).then(share).otherwise(0.0).alias(f"_{name}_weight"),
                nw.when(used).then(nw.col(f"{name}_home_den")).otherwise(0.0).alias(f"{name}_n"),
            ]
        parts.append(frame.select(*columns))
    sums = [nw.col("_g").sum().alias("g_used"), nw.len().alias("seasons_used")]
    for name in stats:
        sums += [
            nw.col(f"_{name}_sum").sum(),
            nw.col(f"_{name}_weight").sum(),
            nw.col(f"{name}_n").sum(),
        ]
    out = nw.concat(parts, how="vertical").group_by("season", "park_id").agg(*sums)
    out = out.with_columns(
        *[
            nw.when(nw.col(f"_{name}_weight") > 0)
            .then(nw.col(f"_{name}_sum") / nw.col(f"_{name}_weight"))
            .alias(f"{name}_avg")
            for name in stats
        ]
    )
    per_stat = [f"{n}_{s}" for n in stats for s in ("avg", "n")]
    return nw.to_native(out.select("season", "park_id", "seasons_used", "g_used", *per_stat))


@profiled(category="valuation")
def shrink_to_neutral(factor: Any, *, trials: Any, prior_trials: float) -> Any:
    """1 + (factor - 1) * trials / (trials + prior_trials): the share kept grows with the data behind the factor.

    `factor` and `trials` may be numbers or equal-length arrays. With no trials the result is 1.00.
    """
    f, n = np.asarray(factor, dtype=float), np.asarray(trials, dtype=float)
    if np.any(n < 0) or prior_trials < 0:
        raise ValueError("trials and prior_trials must not be negative.")
    bottom = n + prior_trials
    kept = np.divide(n, bottom, out=np.zeros_like(bottom), where=bottom > 0)
    out = np.where(kept > 0, 1.0 + (f - 1.0) * kept, 1.0)
    return float(out) if out.ndim == 0 else out
