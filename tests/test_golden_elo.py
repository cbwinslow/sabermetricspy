"""Elo reproduces a printed worked example (tests/golden/elo.yaml) and never uses a result before it is known."""

from __future__ import annotations

from typing import Any

import numpy as np
import pytest
from golden_loader import load_entries
from hypothesis import given
from hypothesis import strategies as st

import sabermetricspy as sp

ENTRIES = {e["id"]: e for e in load_entries("elo.yaml")}


def test_printed_five_game_example() -> None:
    e = ENTRIES["elo_five_game_example"]
    inp, pub, tol = e["inputs"], e["published"], e["tolerance"]
    games = [tuple(g) for g in inp["games"]]
    expected = [sp.elo_expected_score(inp["rating"], o) for o, _ in games]
    assert expected == pytest.approx(pub["expected"], abs=tol["expected"])
    # The source adds the five two-decimal values (2.88); at full precision the total is 2.867.
    assert sum(round(x, 2) for x in expected) == pytest.approx(
        pub["expected_total"], abs=tol["expected_total"]
    )
    new = sp.elo_update(inp["rating"], games, k=inp["k"])
    assert new == pytest.approx(pub["new_rating"], abs=tol["new_rating"])


def test_printed_rating_gaps() -> None:
    e = ENTRIES["elo_rating_gap"]
    got = [sp.elo_expected_score(1500 + d, 1500) for d in e["inputs"]["gaps"]]
    assert got == pytest.approx(e["published"]["expected"], abs=e["tolerance"]["expected"])


@given(st.floats(500, 2500), st.floats(500, 2500), st.floats(-100, 100))
def test_expected_scores_sum_to_one(a: float, b: float, adv: float) -> None:
    assert sp.elo_expected_score(a, b, advantage=adv) + sp.elo_expected_score(
        b, a, advantage=-adv
    ) == pytest.approx(1.0)


def _season(n: int = 200, seed: int = 1) -> dict[str, Any]:
    rng = np.random.default_rng(seed)
    home = rng.integers(0, 6, n)
    away = (home + rng.integers(1, 6, n)) % 6
    order = np.arange(n) * 2
    return {
        "home": home.tolist(),
        "away": away.tolist(),
        "home_score": rng.integers(0, 2, n).astype(float).tolist(),
        "predict_order": order.tolist(),
        "result_order": (order + 1).tolist(),
        "season": (2000 + np.arange(n) // 100).tolist(),
    }


def test_ratings_are_conserved_and_first_game_uses_only_home_advantage() -> None:
    g = _season()
    out = sp.elo_game_ratings(**g, k=4, home_advantage=24)
    assert sum(out.final_ratings.values()) == pytest.approx(1500 * 6)
    assert out.home_expected[0] == pytest.approx(sp.elo_expected_score(1500, 1500, advantage=24))


def test_changing_later_results_leaves_earlier_predictions_unchanged() -> None:
    g = _season()
    a = sp.elo_game_ratings(**g, k=6, home_advantage=20, season_pull=0.3)
    g2: dict[str, Any] = dict(
        g, home_score=g["home_score"][:120] + [1 - s for s in g["home_score"][120:]]
    )
    b = sp.elo_game_ratings(**g2, k=6, home_advantage=20, season_pull=0.3)
    np.testing.assert_array_equal(a.home_expected[:121], b.home_expected[:121])
    assert not np.allclose(a.home_expected[121:], b.home_expected[121:])


def test_suspended_game_counts_only_when_finished() -> None:
    base: dict[str, Any] = {
        "home": [1, 1, 1],
        "away": [2, 2, 2],
        "home_score": [1.0, 1.0, 0.0],
        "predict_order": [0, 10, 20],
    }
    late = sp.elo_game_ratings(**base, result_order=[15, 11, 21], k=10)
    assert late.home_rating[1] == 1500.0  # the first result was not known yet
    assert late.home_rating[2] != 1500.0


def test_season_pull_and_update_weight() -> None:
    base: dict[str, Any] = {
        "home": [1, 1],
        "away": [2, 2],
        "home_score": [1.0, 1.0],
        "predict_order": [0, 10],
        "result_order": [1, 11],
    }
    pulled = sp.elo_game_ratings(**base, k=20, season=[2000, 2001], season_pull=0.5)
    assert pulled.home_rating[1] == pytest.approx(1505.0)

    def twice(i: int, lead: float) -> float:
        return 2.0

    doubled = sp.elo_game_ratings(**base, k=20, update_weight=twice)
    assert doubled.home_rating[1] == pytest.approx(1520.0)


@pytest.mark.parametrize(
    "bad",
    [
        {"result_order": [-1]},
        {"away": [1]},
        {"home_score": [2.0]},
    ],
)
def test_invalid_input_raises(bad: dict[str, Any]) -> None:
    base: dict[str, Any] = {
        "home": [1],
        "away": [2],
        "home_score": [1.0],
        "predict_order": [0],
        "result_order": [1],
    }
    with pytest.raises(ValueError):
        sp.elo_game_ratings(**{**base, **bad}, k=4)
    with pytest.raises(ValueError):
        sp.elo_update(1500, [(1500, 1.0)], k=0)
