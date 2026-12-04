"""Elo rating (logistic form), one update and a chronological run over a sequence of games.

Source: Elo, "The Rating of Chessplayers, Past and Present" (1978; 2nd ed. 1986, ch. 8.4, the logistic form with base 10
and scale 400): E_A = 1 / (1 + 10 ** ((R_B - R_A) / 400)) and R' = R + K (S - E). Home advantage (points added to the
home rating before the expected score) and the between-season pull toward the mean are common sports extensions, not
part of Elo's method; both default to off. `k` has no default (ADR-0080).
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from typing import Any

import numpy as np
from pydantic import BaseModel, ConfigDict

from sabermetricspy.telemetry import profiled

ELO_SCALE = 400.0


class EloGameRatings(BaseModel):
    """Ratings in force before each game (input order), the home team's expected score, and the final ratings."""

    model_config = ConfigDict(frozen=True, arbitrary_types_allowed=True)

    home_rating: np.ndarray
    away_rating: np.ndarray
    home_expected: np.ndarray
    final_ratings: dict[Any, float]


def _finite(*values: float) -> None:
    if not all(math.isfinite(v) for v in values):
        raise ValueError("All inputs must be finite numbers.")


def elo_expected_score(rating: float, opponent_rating: float, *, advantage: float = 0.0) -> float:
    """Expected score of a player; `advantage` rating points are added to the player's side."""
    _finite(rating, opponent_rating, advantage)
    return 1.0 / (1.0 + 10.0 ** ((opponent_rating - rating - advantage) / ELO_SCALE))


@profiled(category="models")
def elo_update(rating: float, games: Sequence[tuple[float, float]], *, k: float) -> float:
    """New rating after the games `(opponent_rating, score)`, all expected scores taken at the starting rating."""
    _finite(rating, k)
    if k <= 0.0:
        raise ValueError("k must be positive.")
    total = 0.0
    for opponent, score in games:
        if not 0.0 <= score <= 1.0:
            raise ValueError("Scores must lie between 0 and 1.")
        total += score - elo_expected_score(rating, opponent)
    return rating + k * total


@profiled(category="models")
def elo_game_ratings(
    home: Sequence[Any],
    away: Sequence[Any],
    home_score: Sequence[float],
    predict_order: Sequence[int],
    result_order: Sequence[int],
    *,
    k: float,
    home_advantage: float = 0.0,
    season: Sequence[int] | None = None,
    season_pull: float = 0.0,
    update_weight: Callable[[int, float], float] | None = None,
    initial: float = 1500.0,
) -> EloGameRatings:
    """Run Elo over games without using a result before it was known.

    Game i is predicted at `predict_order[i]` and its result applied at `result_order[i]` (any increasing integers
    such as a date; a result must not precede its own prediction, and at equal values predictions come first). A
    suspended game therefore updates only when it finished. `home_score` is 1, 0.5 or 0. When `season` is given, a
    team's first event in a later season first moves its rating `season_pull` of the way back to `initial`.
    `update_weight(i, advantage_of_winner)` may scale K for game i (for example a margin-of-victory multiplier), where
    the argument is the winner's pre-update rating lead including home advantage.
    """
    n = len(home)
    if not all(len(x) == n for x in (away, home_score, predict_order, result_order)):
        raise ValueError("All game columns must have the same length.")
    if season is not None and len(season) != n:
        raise ValueError("season must have the same length as home.")
    _finite(k, home_advantage, season_pull, initial)
    if k <= 0.0 or not 0.0 <= season_pull <= 1.0:
        raise ValueError("k must be positive and season_pull between 0 and 1.")
    if any(not 0.0 <= s <= 1.0 for s in home_score):
        raise ValueError("home_score must lie between 0 and 1.")
    if any(r < p for p, r in zip(predict_order, result_order, strict=True)):
        raise ValueError("A result cannot be known before its game is predicted.")
    if any(h == a for h, a in zip(home, away, strict=True)):
        raise ValueError("A team cannot play itself.")

    events = sorted(
        [(int(predict_order[i]), 0, i) for i in range(n)]
        + [(int(result_order[i]), 1, i) for i in range(n)]
    )
    ratings: dict[Any, float] = {}
    last_season: dict[Any, int] = {}
    pre_home = np.empty(n)
    pre_away = np.empty(n)
    expected = np.empty(n)

    def current(team: Any, i: int) -> float:
        r = ratings.get(team, initial)
        if season is not None:
            s = int(season[i])
            if team in last_season and s > last_season[team]:
                r = initial + (1.0 - season_pull) * (r - initial)
                ratings[team] = r
            last_season[team] = max(s, last_season.get(team, s))
        return r

    for _, kind, i in events:
        h, a = home[i], away[i]
        rh, ra = current(h, i), current(a, i)
        e = elo_expected_score(rh, ra, advantage=home_advantage)
        if kind == 0:
            pre_home[i], pre_away[i], expected[i] = rh, ra, e
            continue
        score = float(home_score[i])
        # The change uses the expectation held before the game, so a late-finishing game is not re-priced.
        e = float(expected[i])
        step = k
        if update_weight is not None:
            lead = pre_home[i] + home_advantage - pre_away[i]
            step = k * update_weight(i, float(lead if score >= 0.5 else -lead))
        ratings[h] = rh + step * (score - e)
        ratings[a] = ra - step * (score - e)

    return EloGameRatings(
        home_rating=pre_home, away_rating=pre_away, home_expected=expected, final_ratings=ratings
    )
