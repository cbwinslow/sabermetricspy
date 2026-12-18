"""The open-data constants builder (ADR-0088): hand arithmetic on a two-game season, checks that stop a bad build,
park-factor arithmetic, the cache files and the command line. Nothing here touches the network."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import _build_fixture as fx
import polars as pl
import pytest

import sabermetricspy as sp
import sabermetricspy.constants as consts
from sabermetricspy import Metric, SeasonContext
from sabermetricspy.cli import main as cli_main
from sabermetricspy.constants import get_league_war_constants, use_constants, use_guts
from sabermetricspy.constants_build import BuildError, _publish_lock, build_constants  # pyright: ignore[reportPrivateUsage]
from sabermetricspy.constants_build.park import park_table, season_park_table
from sabermetricspy.constants_build.season import add_run_values, summarize_season
from sabermetricspy.constants_build.sources import RawSeason, parse_game_logs


@pytest.fixture(autouse=True)
def _restore_constants() -> Any:
    """Put back the constants directory the test session started with (tests/conftest.py sets it)."""
    before = consts._constants_override  # pyright: ignore[reportPrivateUsage]
    yield
    use_constants(before)
    use_guts(None)


@pytest.fixture
def games(tmp_path: Path) -> pl.DataFrame:
    path = tmp_path / "GL2016.TXT"
    path.write_text(fx.game_log_text(), encoding="utf-8")
    return parse_game_logs(path)


# --- game logs ---------------------------------------------------------------------------------------------------


def test_game_log_fields_land_in_the_right_columns(games: pl.DataFrame) -> None:
    first = games.row(0, named=True)
    assert first["game_id"] == "HOM201604010"
    assert (first["visiting_team"], first["visiting_league"]) == ("VIS", "AL")
    assert (first["home_team"], first["home_league"]) == ("HOM", "NL")
    assert (first["visiting_score"], first["home_score"], first["vis_hr"], first["vis_bb"]) == (
        2,
        0,
        1,
        1,
    )
    assert (first["home_ind_er"], first["park_id"], first["season"]) == (2, "PARK1", 2016)


def test_a_game_log_row_with_the_wrong_field_count_raises(tmp_path: Path) -> None:
    path = tmp_path / "GL2016.TXT"
    path.write_text(",".join(["0"] * 160) + "\n", encoding="utf-8")
    with pytest.raises(BuildError, match="161"):
        parse_game_logs(path)


def test_a_short_record_in_the_middle_of_a_game_log_raises_with_its_line_number(
    tmp_path: Path,
) -> None:
    good = fx.game_log_text().splitlines()[0]
    path = tmp_path / "GL2016.TXT"
    path.write_text("\n".join([good, ",".join(["0"] * 160), good]) + "\n", encoding="utf-8")
    with pytest.raises(BuildError, match="line 2 has 160 fields"):
        parse_game_logs(path)


# --- run values and weights --------------------------------------------------------------------------------------


def test_run_values_follow_the_hand_worked_expectancy() -> None:
    ev = add_run_values(fx.events())
    states = ev.group_by("outs_before", "base_state_before").agg(pl.col("re_before").first())
    re = {
        (r["outs_before"], r["base_state_before"]): r["re_before"]
        for r in states.iter_rows(named=True)
    }
    assert re[(0, "---")] == pytest.approx(2 / 5)
    assert re[(0, "1--")] == pytest.approx(2 / 3)
    assert re[(1, "---")] == pytest.approx(0.0)
    first = ev.filter((pl.col("GAME_ID") == "HOM201604010") & (pl.col("EVENT_ID") <= 2)).sort(
        "EVENT_ID"
    )
    assert first["run_value"].to_list() == pytest.approx([4 / 15, 26 / 15])


def test_run_values_telescope_within_each_half_inning() -> None:
    ev = add_run_values(fx.events())
    half = ["GAME_ID", "INN_CT", "BAT_HOME_ID"]
    per_half = ev.group_by(half, maintain_order=True).agg(
        pl.col("run_value").sum().alias("rv"),
        pl.col("runs_on_play").sum().alias("runs"),
        pl.col("re_before").first().alias("first_re"),
    )
    assert per_half["rv"].to_list() == pytest.approx(
        (per_half["runs"] - per_half["first_re"]).to_list()
    )


def test_a_season_gives_the_hand_worked_constants(games: pl.DataFrame) -> None:
    row = summarize_season(fx.events(), games, fx.SEASON).weights
    assert row["w_1b"] == pytest.approx(80 / 146, abs=1e-6)
    assert row["w_bb"] == pytest.approx(80 / 146, abs=1e-6)
    assert row["w_hr"] == pytest.approx(344 / 146, abs=1e-6)
    assert row["w_2b"] == 0.0
    assert row["woba_scale"] == pytest.approx(180 / 146, abs=1e-6)
    assert row["lg_woba"] == pytest.approx(0.25, abs=1e-6)  # league wOBA = league OBP
    assert row["lg_obp"] == pytest.approx(0.25)
    assert row["lg_slg"] == pytest.approx(12 / 30)
    assert row["lg_r_per_pa"] == pytest.approx(4 / 32)
    assert row["lg_r_per_w"] == pytest.approx(9.75)
    assert row["lg_era"] == pytest.approx(4.5)
    assert row["c_fip"] == pytest.approx(0.5)  # 4.5 - (13*2 + 3*2) / 8 innings
    assert row["r_cs"] == pytest.approx(-(2 * 4 / 24 + 0.075), abs=1e-6)
    assert (row["lg_era_al"], row["lg_era_nl"]) == (pytest.approx(4.5), pytest.approx(4.5))
    assert row["lg_hr_per_fb"] == pytest.approx(1.0)
    assert row["siera_constant"] is None


def test_league_war_totals_are_counts(games: pl.DataFrame) -> None:
    assert summarize_season(fx.events(), games, fx.SEASON).league_war == {
        "games": 2,
        "pa": 32,
        "runs": 4,
        "outs": 24,
    }


def test_a_game_without_events_stops_the_build(games: pl.DataFrame) -> None:
    with pytest.raises(BuildError, match="1 of 2 game-log games have no events"):
        summarize_season(fx.events(drop_game="VIS201604020"), games, fx.SEASON)


def test_a_game_in_the_events_but_not_in_the_game_log_stops_the_build(games: pl.DataFrame) -> None:
    stray = (
        fx.events()
        .filter(pl.col("GAME_ID") == "VIS201604020")
        .with_columns(pl.lit("ZZZ201604030").alias("GAME_ID"))
    )
    with pytest.raises(BuildError, match="not in the game log"):
        summarize_season(pl.concat([fx.events(), stray]), games, fx.SEASON)


def test_runs_that_disagree_with_the_game_log_stop_the_build(games: pl.DataFrame) -> None:
    with pytest.raises(BuildError, match="runs"):
        summarize_season(fx.events(extra_runs=1), games, fx.SEASON)


def test_hr_per_fly_ball_needs_batted_ball_types(games: pl.DataFrame) -> None:
    untyped = fx.events().with_columns(pl.lit("").alias("BATTEDBALL_CD"))
    built = summarize_season(untyped, games, fx.SEASON)
    assert built.weights["lg_hr_per_fb"] is None
    assert built.weights["lg_xfip"] is None
    assert any("HR per fly ball" in n for n in built.notes)


def test_batted_ball_and_kwera_constants_stop_where_they_stopped_matching(
    games: pl.DataFrame,
) -> None:
    through = summarize_season(fx.events(), games, 2019).weights
    after = summarize_season(fx.events(), games, 2021)
    assert through["lg_hr_per_fb"] is not None
    assert (
        through["kwera_constant"] is not None
    )  # 4.5 + 12 * (0 - 2) / 32 with the fixture's counts
    assert after.weights["lg_hr_per_fb"] is None
    assert after.weights["lg_xfip"] is None
    assert after.weights["kwera_constant"] is None
    assert any("not built after 2019" in n for n in after.notes)
    assert any("not built after 2020" in n for n in after.notes)


# --- park factors ------------------------------------------------------------------------------------------------


def _park_rows(home_runs: float, road_runs: float) -> pl.DataFrame:
    """Two teams, one park each, 4 home games each; ATL's park holds `home_runs` runs a game, BOS's `road_runs`."""
    rows = []
    for home, visitor, runs in (("ATL", "BOS", home_runs), ("BOS", "ATL", road_runs)):
        rows += [
            {
                "season": 2016,
                "home_team": home,
                "visiting_team": visitor,
                "park_id": f"P{home}",
                "runs": runs,
                "hr": 1,
                "fip_numerator": 8,
                "outs": 54,
            }
        ] * 4
    return pl.DataFrame(rows)


def test_a_neutral_league_has_every_factor_at_100() -> None:
    tables = {2016: season_park_table(_park_rows(9, 9), 3.0)}
    for row in park_table(tables, 2016).iter_rows(named=True):
        assert (row["basic_1yr"], row["basic_5yr"], row["hr_factor"], row["fip_factor"]) == (
            100.0,
        ) * 4


def test_raw_factor_and_composite_follow_the_fangraphs_formula() -> None:
    table = season_park_table(_park_rows(12, 6), 3.0)
    a = table.filter(pl.col("team") == "ATL").row(0, named=True)
    # ATL: home 12 runs a game, road 6 a game, T = 2 -> 12 * 2 / (1 * 6 + 12) = 4/3.
    assert a["runs"] == pytest.approx(4 / 3)
    out = park_table({2016: table}, 2016).filter(pl.col("team") == "ATL").row(0, named=True)
    assert out["basic_1yr"] == pytest.approx(100 * (4 / 3 + 1) / 2)
    # One season of data: regressed with X = 0.6.
    assert out["basic_5yr"] == pytest.approx(100 * (1 - (1 - (4 / 3 + 1) / 2) * 0.6))


def test_the_window_averages_seasons_in_the_same_park_and_regresses_by_their_number() -> None:
    def season(raw: float, park: str = "PA", games: int = 81) -> pl.DataFrame:
        return pl.DataFrame(
            {
                "team": ["ATL"],
                "park_id": [park],
                "teams": [2],
                "g_home": [games],
                "runs": [raw],
                "hr": [1.0],
                "fip": [1.0],
            }
        )

    tables = {2015: season(1.2), 2016: season(1.3), 2017: season(1.2, park="PB"), 2018: season(1.0)}
    row = park_table(tables, 2016).row(0, named=True)
    # 2017 was another park and 2018 is outside the window (2014-2018 includes it): 2015, 2016 and 2018 count.
    average = (1.2 + 1.3 + 1.0) / 3
    assert row["seasons"] == 3
    assert row["basic_5yr"] == pytest.approx(100 * (1 - (1 - (average + 1) / 2) * 0.8))
    assert row["basic_1yr"] == pytest.approx(100 * (1.3 + 1) / 2)


def test_a_factor_that_cannot_be_computed_is_an_error_not_a_crash() -> None:
    rows = _park_rows(5.0, 5.0).with_columns(pl.lit(0).alias("hr"))
    with pytest.raises(BuildError, match="cannot be computed"):
        season_park_table(rows, 3.1)


def test_an_unknown_team_id_is_an_error() -> None:
    rows = _park_rows(9, 9).with_columns(
        pl.col("home_team").replace({"ATL": "ZZZ"}), pl.col("visiting_team").replace({"ATL": "ZZZ"})
    )
    table = season_park_table(rows, 3.0)
    with pytest.raises(BuildError, match="abbreviation"):
        park_table({2016: table}, 2016)


# --- the build, its files and the command ------------------------------------------------------------------------


def _fakes(tmp_path: Path, calls: list[int]) -> dict[str, Any]:
    def download(season: int, dest: Path, *, ref: str = "official") -> RawSeason | None:
        calls.append(season)
        if season != fx.SEASON:
            return None
        log = Path(dest) / "GL2016.TXT"
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text(fx.game_log_text(), encoding="utf-8")
        return RawSeason(
            season=season, event_files=(), game_log=log, ref=ref, release="Test release"
        )

    def parse(files: Any, season: int, *, jobs: int | None = None) -> pl.DataFrame:
        return fx.events()

    def published(season: int, ref: str) -> bool:
        return True

    return {"download": download, "parse": parse, "published": published}


def _team_names(monkeypatch: pytest.MonkeyPatch) -> None:
    from sabermetricspy.constants_build import park

    monkeypatch.setitem(park.TEAM_ABBR, "HOM", "HOM")
    monkeypatch.setitem(park.TEAM_ABBR, "VIS", "VIS")


def test_the_build_writes_the_files_the_library_reads(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _team_names(monkeypatch)
    calls: list[int] = []
    report = build_constants(tmp_path / "c", seasons=[fx.SEASON, 2017], **_fakes(tmp_path, calls))
    assert report.built == [2016]
    assert report.unavailable == [2017]
    assert sorted(report.files) == [
        "league_war.yaml",
        "park_factors.yaml",
        "park_fip.yaml",
        "woba_constants.yaml",
    ]
    header = (tmp_path / "c" / "woba_constants.yaml").read_text(encoding="utf-8").splitlines()[1]
    assert "obtained free of charge from and is copyrighted by Retrosheet" in header

    weights = sp.get_woba_weights(2016)
    assert weights.w_1b == pytest.approx(80 / 146, abs=1e-5)
    assert "Retrosheet" in weights.source
    assert sp.get_park_factor("HOM").basic_5yr == pytest.approx(100.0)
    assert sp.get_fip_park_factor("VIS", 2016) == 100.0
    assert get_league_war_constants(2016).runs == 4


def test_a_rerun_keeps_built_seasons_and_downloads_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _team_names(monkeypatch)
    calls: list[int] = []
    fakes = _fakes(tmp_path, calls)
    build_constants(tmp_path / "c", seasons=[fx.SEASON], **fakes)
    calls.clear()
    again = build_constants(tmp_path / "c", seasons=[fx.SEASON], **fakes)
    assert again.already_built == [2016]
    assert again.built == []
    assert calls == []
    build_constants(tmp_path / "c", seasons=[fx.SEASON], rebuild=True, **fakes)
    assert calls == [2016]


def test_a_rerun_repairs_files_a_failed_write_left_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _team_names(monkeypatch)
    fakes = _fakes(tmp_path, [])
    first = build_constants(tmp_path / "c", seasons=[fx.SEASON], **fakes)
    (tmp_path / "c" / "woba_constants.yaml").unlink()
    again = build_constants(tmp_path / "c", seasons=[fx.SEASON], **fakes)
    assert again.built == []
    assert (tmp_path / "c" / "woba_constants.yaml").exists()
    assert sorted(again.files) == sorted(first.files)


def test_the_saved_season_record_carries_the_retrosheet_notice(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _team_names(monkeypatch)
    build_constants(tmp_path / "c", seasons=[fx.SEASON], **_fakes(tmp_path, []))
    record = json.loads(
        next((tmp_path / "c").rglob("season-2016.json")).read_text(encoding="utf-8")
    )
    assert "Retrosheet" in record["notice"]


def test_the_build_lock_excludes_a_second_holder_and_clears_a_stale_lock(tmp_path: Path) -> None:
    with (
        _publish_lock(tmp_path),
        pytest.raises(BuildError, match="Another build"),
        _publish_lock(tmp_path, wait_s=0.3),
    ):
        pass
    assert not (tmp_path / ".lock").exists()  # released
    (tmp_path / ".lock").write_text("123", encoding="ascii")
    os.utime(tmp_path / ".lock", (0, 0))  # left by a crashed build long ago
    with _publish_lock(tmp_path):
        pass
    assert not (tmp_path / ".lock").exists()


def test_seasons_before_1990_are_refused(tmp_path: Path) -> None:
    with pytest.raises(BuildError, match="1990"):
        build_constants(tmp_path / "c", seasons=[1985], download=lambda *a, **k: None)


def test_default_seasons_are_the_latest_five_published(tmp_path: Path) -> None:
    asked: list[int] = []

    def download(season: int, dest: Path, *, ref: str = "official") -> None:
        asked.append(season)

    report = build_constants(tmp_path / "c", through=2024, download=download)
    assert asked == [2020, 2021, 2022, 2023, 2024]
    assert report.unavailable == asked
    assert report.files == []


def test_the_latest_season_is_found_however_far_back_it_is(tmp_path: Path) -> None:
    asked: list[int] = []

    def download(season: int, dest: Path, *, ref: str = "official") -> None:
        asked.append(season)

    build_constants(tmp_path / "c", download=download, published=lambda season, ref: season <= 2024)
    assert asked == [2020, 2021, 2022, 2023, 2024]


def test_wOBA_and_wRC_plus_work_after_one_build(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _team_names(monkeypatch)
    build_constants(tmp_path / "c", seasons=[fx.SEASON], **_fakes(tmp_path, []))
    batting = pl.DataFrame(
        {
            "player_id": ["ann", "bob"],
            "season": [2016, 2016],
            "pa": [600, 500],
            "ab": [520, 440],
            "h": [150, 120],
            "b2": [30, 22],
            "b3": [2, 1],
            "hr": [25, 12],
            "bb": [60, 45],
            "ibb": [4, 2],
            "hbp": [5, 8],
            "sf": [5, 7],
            "so": [110, 90],
        }
    )
    result = sp.calculate(
        batting,
        metrics=[Metric.WOBA, Metric.WRC_PLUS],
        by=["player_id", "season"],
        context=SeasonContext(season=2016),
    )
    w = sp.get_woba_weights(2016)
    ann = (
        w.w_bb * (60 - 4)
        + w.w_hbp * 5
        + w.w_1b * (150 - 30 - 2 - 25)
        + w.w_2b * 30
        + w.w_3b * 2
        + w.w_hr * 25
    ) / (520 + 60 - 4 + 5 + 5)
    got = result.df.sort("player_id")
    assert got["woba"][0] == pytest.approx(ann)
    # wRC+ is 100 when wOBA equals league wOBA, and rises with wOBA.
    assert got["wrc_plus"][0] is not None and got["wrc_plus"][1] is not None
    assert (got["wrc_plus"][0] > got["wrc_plus"][1]) == (got["woba"][0] > got["woba"][1])


def test_the_command_prints_the_notice_and_the_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _team_names(monkeypatch)
    import sabermetricspy.constants_build as build

    fakes = _fakes(tmp_path, [])
    monkeypatch.setattr(build, "download_season", fakes["download"])
    monkeypatch.setattr(build, "parse_events", fakes["parse"])
    code = cli_main(["constants", "build", "--dir", str(tmp_path / "c"), "--seasons", "2016"])
    out = capsys.readouterr().out
    assert code == 0
    assert "built: 1 seasons (2016-2016)" in out
    assert "woba_constants.yaml" in out
    assert "copyrighted by Retrosheet" in out
    saved = json.loads((tmp_path / "c" / "build" / "season-2016.json").read_text(encoding="utf-8"))
    assert saved["provenance"]["release"] == "Test release"


def test_the_command_reports_an_early_season_as_an_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = cli_main(["constants", "build", "--dir", str(tmp_path / "c"), "--seasons", "1985"])
    assert code == 1
    assert "not supported" in capsys.readouterr().err
