"""One season's constants from Retrosheet play-by-play and game logs (ADR-0088).

`add_run_values` turns an event table into run values: a 24-state run expectancy table is fitted from the season's own
events (`RunExpectancyMatrix`), and each event's run value is `runs on the event + RE after - RE before`. The wOBA
weights, scale and league wOBA come from `LinearWeightsEstimator` on the plate appearances that are in wOBA's
denominator. `summarize_season` adds everything else the metrics read: league runs per PA, runs per win, the FIP and
kwERA constants, league ERA and FIP, non-pitcher wRC per PA, league rates, HR per fly ball, stolen-base runs per
opportunity, and the totals behind them. Counts are summed before they are divided.

Definitions (recorded in docs/CONSTANTS.md):
- Run expectancy: mean runs to the end of the half-inning, by outs and bases, from every event of the season.
- wOBA plate appearances: batting events that are not intentional walks (14 only), catcher interference or sacrifice
  hits; every non-hit, non-walk, non-HBP event, including reached on error and sacrifice flies, is an out.
- Scale: league wOBA is set equal to league on-base percentage computed with unintentional walks.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import polars as pl
from pydantic import BaseModel, ConfigDict

from sabermetricspy.constants_build.park import season_park_table
from sabermetricspy.constants_build.sources import BuildError
from sabermetricspy.expectancy import LinearWeightsEstimator, RunExpectancyMatrix
from sabermetricspy.telemetry import profiled
from sabermetricspy.value.position_war import runs_per_win

_HALF = ["GAME_ID", "INN_CT", "BAT_HOME_ID"]
_EVENT_NAMES: dict[int, str] = {
    14: "walk",
    16: "hit_by_pitch",
    20: "single",
    21: "double",
    22: "triple",
    23: "home_run",
}
_WEIGHT_FIELDS: dict[str, str] = {
    "walk": "w_bb",
    "hit_by_pitch": "w_hbp",
    "single": "w_1b",
    "double": "w_2b",
    "triple": "w_3b",
    "home_run": "w_hr",
}
_SB_RUN_VALUE = 0.20
"""Run value of a stolen base; a fixed published constant (Tango; FanGraphs Library, "wSB"), not fitted."""
HR_PER_FB_LAST_SEASON = 2019
"""HR per fly ball agrees with the published values through 2019 (gap 0.002 or less) and runs 0.014 to 0.039 high from
2020, when Retrosheet's batted-ball coding changed; later seasons are left null."""
MIN_BATTED_BALL_COVERAGE = 0.95
"""Share of balls in play that must carry a batted-ball type before HR per fly ball is built for a season."""
KWERA_LAST_SEASON = 2020
"""The kwERA constant is Tango's definition (league ERA plus 12 x (SO - BB) / BFP); it matched the published values
through 2020 and not after (ADR-0067), so later seasons are left null and kwERA uses Tango's 5.40."""
_MAX_RUN_GAP = 0.001
"""Largest accepted relative gap between runs in the event files and in the game log."""


class SeasonBuild(BaseModel):
    """Everything computed for one season: the constants row, league totals and each team's raw park factors."""

    model_config = ConfigDict(frozen=True)

    season: int
    weights: dict[str, Any]
    league_war: dict[str, int]
    park: list[dict[str, Any]]
    notes: tuple[str, ...] = ()


def _base_state() -> pl.Expr:
    return (
        pl.when(pl.col("START_BASES_CD").cast(pl.Int64) & 1 > 0)
        .then(pl.lit("1"))
        .otherwise(pl.lit("-"))
        + pl.when(pl.col("START_BASES_CD").cast(pl.Int64) & 2 > 0)
        .then(pl.lit("2"))
        .otherwise(pl.lit("-"))
        + pl.when(pl.col("START_BASES_CD").cast(pl.Int64) & 4 > 0)
        .then(pl.lit("3"))
        .otherwise(pl.lit("-"))
    )


@profiled(category="expectancy")
def add_run_values(events: pl.DataFrame) -> pl.DataFrame:
    """Add `re_before`, `re_after`, `runs_on_play` and `run_value` to an event table, one row per event.

    Needs `GAME_ID, EVENT_ID, INN_CT, BAT_HOME_ID, OUTS_CT, START_BASES_CD, EVENT_RUNS_CT` (Chadwick names). The run
    expectancy table is fitted on this table's own events, so pass one season at a time.
    """
    ev = events.sort("GAME_ID", "EVENT_ID").with_columns(
        pl.col("EVENT_RUNS_CT").cast(pl.Int64).alias("runs_on_play"),
        pl.col("OUTS_CT").cast(pl.Int64).alias("outs_before"),
        _base_state().alias("base_state_before"),
    )
    ev = ev.with_columns(
        pl.col("runs_on_play")
        .reverse()
        .cum_sum()
        .reverse()
        .over(_HALF)
        .alias("runs_rest_of_inning")
    )
    matrix = RunExpectancyMatrix().fit(
        ev.select("outs_before", "base_state_before", "runs_rest_of_inning")
    )
    table = pl.DataFrame(
        [
            {
                "outs_before": int(k.split("|")[0]),
                "base_state_before": k.split("|")[1],
                "re_before": v,
            }
            for k, v in matrix.results.state_expectancy.items()
        ]
    )
    ev = ev.join(table, on=["outs_before", "base_state_before"], how="left", maintain_order="left")
    ev = ev.with_columns(pl.col("re_before").shift(-1).over(_HALF).fill_null(0.0).alias("re_after"))
    return ev.with_columns(
        (pl.col("runs_on_play") + pl.col("re_after") - pl.col("re_before")).alias("run_value")
    )


def _woba_plate_appearances(ev: pl.DataFrame) -> pl.DataFrame:
    keep = pl.col("BAT_EVENT_FL") & ~pl.col("SH_FL") & ~pl.col("EVENT_CD").is_in([15, 17])
    return ev.filter(keep).with_columns(
        pl.col("EVENT_CD").replace_strict(_EVENT_NAMES, default="out").alias("play_outcome")
    )


def _counts(frame: pl.DataFrame) -> dict[str, int]:
    """Batting-side counts of the rows in `frame` (all events of those batters or fielders)."""
    bat = pl.col("BAT_EVENT_FL")
    cd = pl.col("EVENT_CD")
    typed = pl.col("BATTEDBALL_CD")
    row = frame.select(
        bat.sum().alias("pa"),
        (bat & pl.col("AB_FL")).sum().alias("ab"),
        (bat & (cd == 20)).sum().alias("b1"),
        (bat & (cd == 21)).sum().alias("b2"),
        (bat & (cd == 22)).sum().alias("b3"),
        (bat & (cd == 23)).sum().alias("hr"),
        (bat & cd.is_in([14, 15])).sum().alias("bb"),
        (bat & (cd == 15)).sum().alias("ibb"),
        (bat & (cd == 16)).sum().alias("hbp"),
        (bat & (cd == 3)).sum().alias("so"),
        (bat & pl.col("SF_FL")).sum().alias("sf"),
        (bat & pl.col("SH_FL")).sum().alias("sh"),
        pl.col("EVENT_RUNS_CT").cast(pl.Int64).sum().alias("runs"),
        pl.col("EVENT_OUTS_CT").cast(pl.Int64).sum().alias("outs"),
        (bat & typed.is_in(["F", "P"])).sum().alias("fly"),
        (bat & typed.is_in(["G", "F", "L", "P"])).sum().alias("typed"),
    )
    return {k: int(v) for k, v in row.row(0, named=True).items()}


def _isum(frame: pl.DataFrame, column: str) -> int:
    return int(sum(frame[column].to_list()))


def _ratio(num: float, den: float, what: str) -> float:
    if den == 0:
        raise BuildError(f"{what}: the denominator is zero.")
    return num / den


@profiled(category="constants")
def summarize_season(
    events: pl.DataFrame,
    games: pl.DataFrame,
    season: int,
    *,
    notes: tuple[str, ...] = (),
) -> SeasonBuild:
    """Build one season's `WOBAWeights` row (as a dict), league totals and park inputs from its events and game log.

    `events` has the columns in `sources.EVENT_COLUMNS`; `games` is `sources.parse_game_logs` output. Raises
    `BuildError` when the event files and the game log disagree about the games played or about the runs scored.
    """
    log_ids = set(games["game_id"].to_list())
    event_ids = set(events["GAME_ID"].unique().to_list())
    extra = event_ids - log_ids
    if extra:
        raise BuildError(
            f"{season}: {len(extra)} games in the event files are not in the game log "
            f"(for example {sorted(extra)[:3]})."
        )
    in_log = events
    seen = event_ids
    if seen != log_ids:
        raise BuildError(
            f"{season}: {len(log_ids - seen)} of {len(log_ids)} game-log games have no events "
            f"(for example {sorted(log_ids - seen)[:3]})."
        )
    ev = add_run_values(in_log)

    league_of: dict[str, str] = {}
    for team, league in zip(games["home_team"], games["home_league"], strict=True):
        league_of[team] = league
    for team, league in zip(games["visiting_team"], games["visiting_league"], strict=True):
        league_of.setdefault(team, league)
    ev = ev.with_columns(
        pl.col("BAT_TEAM_ID").replace_strict(league_of, default=None).alias("bat_league"),
        pl.col("FLD_TEAM_ID").replace_strict(league_of, default=None).alias("fld_league"),
    )
    if ev["bat_league"].null_count() or ev["fld_league"].null_count():
        raise BuildError(f"{season}: events name a team that is not in the game log.")

    # Run values -> wOBA weights and scale.
    pa_rows = _woba_plate_appearances(ev)
    fit = LinearWeightsEstimator().fit(pa_rows.select("play_outcome", "run_value")).results
    weights = {field: fit.woba_weights[name] for name, field in _WEIGHT_FIELDS.items()}
    scale = fit.woba_scale

    def woba_sums(frame: pl.DataFrame) -> tuple[float, float]:
        sub = _woba_plate_appearances(frame)
        counts = sub.group_by("play_outcome").len()
        n = dict(zip(counts["play_outcome"], counts["len"], strict=True))
        numerator = sum(weights[_WEIGHT_FIELDS[k]] * n.get(k, 0) for k in _EVENT_NAMES.values())
        return float(numerator), float(sub.height)

    total = _counts(ev)
    d_all = total["ab"] + (total["bb"] - total["ibb"]) + total["sf"] + total["hbp"]
    woba_num, woba_den = woba_sums(ev)
    lg_woba = woba_num / woba_den
    if d_all != int(woba_den):
        raise BuildError(
            f"{season}: wOBA denominator {woba_den} differs from AB+uBB+SF+HBP {d_all}."
        )

    log_runs = _isum(games, "visiting_score") + _isum(games, "home_score")
    if abs(total["runs"] - log_runs) > _MAX_RUN_GAP * log_runs:
        raise BuildError(
            f"{season}: the event files have {total['runs']} runs, the game log {log_runs}."
        )

    by_fld = {lg: _counts(ev.filter(pl.col("fld_league") == lg)) for lg in ("AL", "NL")}
    non_pitcher = ev.filter(pl.col("BAT_FLD_CD") != 1)
    np_by_bat = {lg: _counts(non_pitcher.filter(pl.col("bat_league") == lg)) for lg in ("AL", "NL")}

    lg_r_per_pa = _ratio(total["runs"], total["pa"], "runs per PA")
    ip = total["outs"] / 3.0
    er = {
        lg: _isum(games.filter(pl.col("visiting_league") == lg), "vis_ind_er")
        + _isum(games.filter(pl.col("home_league") == lg), "home_ind_er")
        for lg in ("AL", "NL")
    }
    er["MLB"] = er["AL"] + er["NL"]
    lg_era = _ratio(9.0 * er["MLB"], ip, "league ERA")

    def fip_numerator(c: Mapping[str, int]) -> float:
        return 13.0 * c["hr"] + 3.0 * (c["bb"] + c["hbp"]) - 2.0 * c["so"]

    c_fip = lg_era - fip_numerator(total) / ip

    def np_wrc_per_pa(frame: pl.DataFrame) -> float:
        num, den = woba_sums(frame)
        return (num / den - lg_woba) / scale + lg_r_per_pa

    fly = total["fly"]
    coverage = total["typed"] / max(1, total["ab"] - total["so"] + total["sf"] + total["sh"])
    hr_per_fb: float | None = None
    row_notes = list(notes)
    if season > KWERA_LAST_SEASON:
        row_notes.append(
            f"kwERA constant not built after {KWERA_LAST_SEASON}; kwERA uses Tango's 5.40."
        )
    if season > HR_PER_FB_LAST_SEASON:
        row_notes.append(
            f"HR per fly ball and league xFIP not built after {HR_PER_FB_LAST_SEASON}: Retrosheet's batted-ball "
            "types no longer agree with the published values."
        )
    elif coverage >= MIN_BATTED_BALL_COVERAGE and fly > 0:
        hr_per_fb = total["hr"] / fly
    else:
        row_notes.append(
            f"HR per fly ball not built: batted-ball types cover {coverage:.1%} of balls in play "
            f"(needs {MIN_BATTED_BALL_COVERAGE:.0%})."
        )

    sb = _isum(games, "vis_sb") + _isum(games, "home_sb")
    cs = _isum(games, "vis_cs") + _isum(games, "home_cs")
    r_cs = -(2.0 * total["runs"] / total["outs"] + 0.075)
    opportunities = total["b1"] + (total["bb"] - total["ibb"]) + total["hbp"]
    lg_wsb = (sb * _SB_RUN_VALUE + cs * r_cs) / opportunities

    def era(league: str) -> float:
        return 27.0 * er[league] / by_fld[league]["outs"]

    def fip(league: str) -> float:
        c = by_fld[league]
        return fip_numerator(c) / (c["outs"] / 3.0) + c_fip

    row: dict[str, Any] = {
        "season": season,
        "league": "MLB",
        "lg_woba": lg_woba,
        "woba_scale": scale,
        **weights,
        "r_sb": _SB_RUN_VALUE,
        "r_cs": r_cs,
        "lg_r_per_pa": lg_r_per_pa,
        "lg_r_per_w": runs_per_win(float(total["runs"]), ip),
        "c_fip": c_fip,
        "lg_era": lg_era,
        "lg_era_al": era("AL"),
        "lg_era_nl": era("NL"),
        "lg_fip": lg_era,
        "lg_fip_al": fip("AL"),
        "lg_fip_nl": fip("NL"),
        "lg_xfip": lg_era if hr_per_fb is not None else None,
        "lg_hr_per_fb": hr_per_fb,
        "kwera_constant": (
            lg_era + 12.0 * (total["so"] - total["bb"]) / total["pa"]
            if season <= KWERA_LAST_SEASON
            else None
        ),
        "lg_obp": (
            total["b1"] + total["b2"] + total["b3"] + total["hr"] + total["bb"] + total["hbp"]
        )
        / (total["ab"] + total["bb"] + total["hbp"] + total["sf"]),
        "lg_slg": (total["b1"] + 2 * total["b2"] + 3 * total["b3"] + 4 * total["hr"]) / total["ab"],
        "lg_k_pct": total["so"] / total["pa"],
        "lg_bb_pct": total["bb"] / total["pa"],
        "lg_wrc_per_pa": np_wrc_per_pa(non_pitcher),
        "lg_wsb": lg_wsb,
        "siera_constant": None,
    }
    for lg in ("AL", "NL"):
        key = lg.lower()
        row[f"lg_wrc_per_pa_{key}"] = np_wrc_per_pa(non_pitcher.filter(pl.col("bat_league") == lg))
        row[f"lg_bb_pct_{key}"] = np_by_bat[lg]["bb"] / np_by_bat[lg]["pa"]
        row[f"lg_k_pct_{key}"] = np_by_bat[lg]["so"] / np_by_bat[lg]["pa"]
        row[f"lg_pit_bb_pct_{key}"] = by_fld[lg]["bb"] / by_fld[lg]["pa"]
        row[f"lg_pit_k_pct_{key}"] = by_fld[lg]["so"] / by_fld[lg]["pa"]

    # Park inputs: one row per game with both teams' runs, HR and FIP numerator, and the game's outs.
    outs_by_game = ev.group_by("GAME_ID").agg(
        pl.col("EVENT_OUTS_CT").cast(pl.Int64).sum().alias("outs")
    )
    game_rows = (
        games.join(outs_by_game, left_on="game_id", right_on="GAME_ID", how="inner")
        .with_columns(
            (pl.col("visiting_score") + pl.col("home_score")).alias("runs"),
            (pl.col("vis_hr") + pl.col("home_hr")).alias("hr"),
            (
                13 * (pl.col("vis_hr") + pl.col("home_hr"))
                + 3
                * (pl.col("vis_bb") + pl.col("home_bb") + pl.col("vis_hbp") + pl.col("home_hbp"))
                - 2 * (pl.col("vis_so") + pl.col("home_so"))
            ).alias("fip_numerator"),
        )
        .select(
            "season",
            "home_team",
            "visiting_team",
            "park_id",
            "runs",
            "hr",
            "fip_numerator",
            "outs",
        )
    )
    league_war = {
        "games": games.height,
        "pa": total["pa"],
        "runs": total["runs"],
        "outs": total["outs"],
    }
    return SeasonBuild(
        season=season,
        weights={k: (round(v, 6) if isinstance(v, float) else v) for k, v in row.items()},
        league_war=league_war,
        park=season_park_table(game_rows, c_fip).to_dicts(),
        notes=tuple(row_notes),
    )


__all__ = [
    "KWERA_LAST_SEASON",
    "MIN_BATTED_BALL_COVERAGE",
    "SeasonBuild",
    "add_run_values",
    "summarize_season",
]
