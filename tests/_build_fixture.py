"""A two-game season small enough to work by hand, for the open-data builder tests.

Game A (HOM hosts VIS) and game B (VIS hosts HOM) are the same four half-innings with the teams swapped. VIS is AL,
HOM is NL. In each game the visitors bat first:

    top 1:    single, home run (2 runs), out, out, out          rest-of-inning runs 2, 2, 0, 0, 0
    bottom 1: out, out, out
    top 2:    walk, out, out, out
    bottom 2: single, out, out, out

Run expectancy (mean runs to the end of the half-inning, per state): 0 outs empty 2/5, 0 outs runner on first 2/3,
every other state 0. That gives run values single 4/15, home run 26/15, walk 4/15 and an out averaging -8/45, so
the weights are single 80/146, home run 344/146, walk 80/146 and the scale 180/146 (league OBP is 1/4; the tests
show the arithmetic).
"""

from __future__ import annotations

import polars as pl

from sabermetricspy.constants_build.sources import EVENT_COLUMNS

SEASON = 2016
# (inning, bat_home, outs_before, start_bases, event_cd, outs_on_event, runs_on_event, batted_ball)
_GAME: list[tuple[int, int, int, int, int, int, int, str]] = [
    (1, 0, 0, 0, 20, 0, 0, "G"),
    (1, 0, 0, 1, 23, 0, 2, "F"),
    (1, 0, 0, 0, 2, 1, 0, "G"),
    (1, 0, 1, 0, 2, 1, 0, "G"),
    (1, 0, 2, 0, 2, 1, 0, "G"),
    (1, 1, 0, 0, 2, 1, 0, "G"),
    (1, 1, 1, 0, 2, 1, 0, "G"),
    (1, 1, 2, 0, 2, 1, 0, "G"),
    (2, 0, 0, 0, 14, 0, 0, ""),
    (2, 0, 0, 1, 2, 1, 0, "G"),
    (2, 0, 1, 1, 2, 1, 0, "G"),
    (2, 0, 2, 1, 2, 1, 0, "G"),
    (2, 1, 0, 0, 20, 0, 0, "G"),
    (2, 1, 0, 1, 2, 1, 0, "G"),
    (2, 1, 1, 1, 2, 1, 0, "G"),
    (2, 1, 2, 1, 2, 1, 0, "G"),
]
GAMES = [("HOM", "VIS", "20160401"), ("VIS", "HOM", "20160402")]
"""(home team, visiting team, date); every game is game number 0."""


def game_id(home: str, date: str) -> str:
    return f"{home}{date}0"


def events(*, drop_game: str | None = None, extra_runs: int = 0) -> pl.DataFrame:
    """The event table for both games, with every column in `EVENT_COLUMNS`."""
    rows: list[dict[str, object]] = []
    for home, visitor, date in GAMES:
        gid = game_id(home, date)
        if gid == drop_game:
            continue
        for n, (inn, bat_home, outs, bases, cd, ev_outs, runs, bb) in enumerate(_GAME, start=1):
            batting, fielding = (home, visitor) if bat_home else (visitor, home)
            rows.append(
                {
                    "GAME_ID": gid,
                    "EVENT_ID": n,
                    "INN_CT": inn,
                    "BAT_HOME_ID": bat_home,
                    "OUTS_CT": outs,
                    "START_BASES_CD": bases,
                    "EVENT_CD": cd,
                    "EVENT_OUTS_CT": ev_outs,
                    "EVENT_RUNS_CT": runs + (extra_runs if n == 1 else 0),
                    "BAT_EVENT_FL": True,
                    "AB_FL": cd != 14,
                    "SH_FL": False,
                    "SF_FL": False,
                    "BAT_FLD_CD": 8,
                    "BATTEDBALL_CD": bb,
                    "BAT_TEAM_ID": batting,
                    "FLD_TEAM_ID": fielding,
                    "RUN1_SB_FL": False,
                    "RUN2_SB_FL": False,
                    "RUN3_SB_FL": False,
                }
            )
    return pl.DataFrame(rows).select(list(EVENT_COLUMNS))


def game_log_text() -> str:
    """Retrosheet game-log lines (161 fields) for the two games."""
    lines = []
    for home, visitor, date in GAMES:
        fields = ["0"] * 161
        fields[0], fields[1] = date, "0"
        fields[3], fields[4] = visitor, "AL" if visitor == "VIS" else "NL"
        fields[6], fields[7] = home, "AL" if home == "VIS" else "NL"
        fields[16] = "PARK1" if home == "HOM" else "PARK2"
        # Visitors hit the home run (and score 2); the walk is one per half-inning pair of the top 2nd.
        fields[9], fields[10] = "2", "0"
        fields[21 + 4] = "1"  # visiting home runs
        fields[21 + 9] = "1"  # visiting walks
        fields[49 + 18] = "2"  # home pitchers' earned runs
        lines.append(",".join(fields))
    return "\n".join(lines) + "\n"
