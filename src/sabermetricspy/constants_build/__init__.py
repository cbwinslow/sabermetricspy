"""Build the seasonal constants from open data, with no FanGraphs numbers (ADR-0088).

`build_constants` (or `sabermetrics constants build`) downloads a season's Retrosheet event files and game log from the
Chadwick Bureau mirror, computes the constants the metrics read, and writes the same cache files the library already
reads: `woba_constants.yaml` (wOBA weights and scale, league rates, FIP, kwERA, runs per win, non-pitcher wRC per PA,
HR per fly ball), `park_factors.yaml` and `park_fip.yaml` (park factors from home and road splits) and
`league_war.yaml` (games, plate appearances, runs and outs). Each season is built once and kept in a small file
under `<directory>/build/`, so a rerun only builds new seasons; raw files are deleted after use.

What it does not build: the SIERA constant (no published way to derive it), `pitcher_war.yaml` (needs individual
pitchers' league totals) and anything that needs pitch-level data. docs/CONSTANTS.md lists them.

The information used here was obtained free of charge from and is copyrighted by Retrosheet. Interested parties may
contact Retrosheet at "www.retrosheet.org". Retrosheet data is not bundled with this package and the files written
here are derived from it: keep that notice with them (it is in each file's header).
"""

from __future__ import annotations

import contextlib
import datetime
import json
import os
import tempfile
import time
from collections.abc import Callable, Generator, Sequence
from importlib import metadata
from pathlib import Path
from typing import Any

import polars as pl
import yaml
from pydantic import BaseModel, ConfigDict

from sabermetricspy.constants import default_cache_dir, use_constants
from sabermetricspy.constants_build.park import park_table
from sabermetricspy.constants_build.season import SeasonBuild, summarize_season
from sabermetricspy.constants_build.sources import (
    DEFAULT_REF,
    MIRROR_URL,
    RETROSHEET_NOTICE,
    BuildError,
    RawSeason,
    download_season,
    fetch_optional,
    parse_events,
    parse_game_logs,
)
from sabermetricspy.fetch import _write_atomic  # pyright: ignore[reportPrivateUsage]
from sabermetricspy.telemetry import profiled

WOBA_FILE = "woba_constants.yaml"
DEFAULT_SPAN = 5
"""Seasons built when no first season is given: the latest five that are published."""
EARLIEST_SEASON = 1990
"""Earlier seasons are refused: the published values the build is compared with start in 1990."""
_WORK = "build"


class BuildReport(BaseModel):
    """What `build_constants` did."""

    model_config = ConfigDict(frozen=True)

    directory: Path
    built: list[int]
    already_built: list[int]
    unavailable: list[int]
    files: list[str]
    notes: dict[int, list[str]]


def _version() -> str:
    try:
        return metadata.version("sabermetricspy")
    except metadata.PackageNotFoundError:  # pragma: no cover - source checkout without install
        return "unknown"


def _load_built(work: Path) -> dict[int, dict[str, Any]]:
    out: dict[int, dict[str, Any]] = {}
    for path in sorted(work.glob("season-*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        out[int(data["season"])] = data
    return out


def _provenance(raw: RawSeason, ref: str) -> dict[str, Any]:
    return {
        "ref": ref,
        "release": raw.release,
        "built": datetime.date.today().isoformat(),
        "sabermetricspy": _version(),
    }


def _source_text(prov: dict[str, Any]) -> str:
    release = f", release {prov['release']}" if prov.get("release") else ""
    return (
        f"Computed by sabermetricspy {prov['sabermetricspy']} from Retrosheet event files and game logs "
        f"(Chadwick Baseball Bureau mirror, ref {prov['ref']}{release}); see docs/CONSTANTS.md."
    )


def _header(title: str, prov: dict[str, Any]) -> list[str]:
    return [
        f"# {title}",
        f"# Built by sabermetricspy {prov['sabermetricspy']} on {prov['built']}. {RETROSHEET_NOTICE}",
    ]


def _write_yaml(path: Path, header: list[str], body: dict[str, Any]) -> None:
    _write_atomic(path, "\n".join(header) + "\n" + yaml.safe_dump(body, sort_keys=False))


def _assemble(directory: Path, built: dict[int, dict[str, Any]]) -> list[str]:
    """Write the cache files from every season held under `build/`."""
    seasons = sorted(built)
    latest = built[seasons[-1]]["provenance"]
    written: list[str] = []

    woba: dict[int, Any] = {}
    for s in seasons:
        prov = built[s]["provenance"]
        woba[s] = {**built[s]["weights"], "source": _source_text(prov), "retrieved": prov["built"]}
    _write_yaml(
        directory / WOBA_FILE,
        _header("Seasonal wOBA weights and league constants computed from Retrosheet.", latest),
        {"seasons": woba},
    )
    written.append(WOBA_FILE)

    _write_yaml(
        directory / "league_war.yaml",
        _header("MLB games, plate appearances, runs and outs per season, from Retrosheet.", latest),
        {"seasons": {s: built[s]["league_war"] for s in seasons}},
    )
    written.append("league_war.yaml")

    tables = {s: pl.DataFrame(built[s]["park"]) for s in seasons}
    fip: dict[int, dict[str, int]] = {}
    newest: pl.DataFrame | None = None
    for s in seasons:
        newest = park_table(tables, s)
        fip[s] = {
            str(r["abbr"]): round(float(r["fip_factor"])) for r in newest.iter_rows(named=True)
        }
    _write_yaml(
        directory / "park_fip.yaml",
        _header(
            "FIP park factor by season and team (100 = neutral): home and road FIP, regressed over up to five seasons.",
            latest,
        ),
        {"seasons": fip},
    )
    written.append("park_fip.yaml")
    if newest is not None:
        season = seasons[-1]
        parks = {
            str(r["abbr"]): {
                "park_id": str(r["abbr"]),
                "team_id": str(r["abbr"]),
                "season": season,
                "basic_5yr": round(float(r["basic_5yr"]), 1),
                "basic_1yr": round(float(r["basic_1yr"]), 1),
                "hr_factor": round(float(r["hr_factor"]), 1),
                "source": "sabermetricspy (Retrosheet)",
            }
            for r in newest.iter_rows(named=True)
        }
        _write_yaml(
            directory / "park_factors.yaml",
            _header(
                f"Park factors for {season} (100 = neutral), from Retrosheet home and road games.",
                latest,
            ),
            {"parks": parks},
        )
        written.append("park_factors.yaml")
    return written


@contextlib.contextmanager
def _publish_lock(work: Path, *, wait_s: float = 600.0, stale_s: float = 3600.0) -> Generator[None]:
    """Hold an exclusive lock on `work` while season records are saved and the cache files are written.

    The lock is a file created with `O_EXCL` (atomic on every system). A lock older than `stale_s` seconds is taken
    to be left by a crashed build and is removed; waiting longer than `wait_s` raises `BuildError`.
    """
    lock = work / ".lock"
    deadline = time.monotonic() + wait_s
    while True:
        try:
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, str(os.getpid()).encode("ascii"))
            os.close(fd)
            break
        except FileExistsError:
            try:
                if time.time() - lock.stat().st_mtime > stale_s:
                    lock.unlink(missing_ok=True)
                    continue
            except FileNotFoundError:
                continue
            if time.monotonic() > deadline:
                raise BuildError(
                    f"Another build is using {work}. If none is running, delete {lock} and try again."
                ) from None
            time.sleep(0.2)
    try:
        yield
    finally:
        lock.unlink(missing_ok=True)


def _published(season: int, ref: str) -> bool:
    return fetch_optional(MIRROR_URL.format(ref=ref) + f"seasons/{season}/TEAM{season}") is not None


@profiled(category="constants")
def build_constants(
    directory: str | Path | None = None,
    *,
    seasons: Sequence[int] | None = None,
    first_season: int | None = None,
    through: int | None = None,
    ref: str = DEFAULT_REF,
    jobs: int | None = None,
    rebuild: bool = False,
    keep_raw: str | Path | None = None,
    use: bool = True,
    download: Callable[..., RawSeason | None] | None = None,
    parse: Callable[..., pl.DataFrame] | None = None,
    published: Callable[[int, str], bool] | None = None,
) -> BuildReport:
    """Build the seasonal constants from Retrosheet into `directory` (default: the cache directory).

    `seasons` names the seasons to build; otherwise `first_season` to `through`, which default to the latest five
    published seasons. A season already built is kept unless `rebuild` is true. `ref` is the mirror branch, tag or
    commit (pin a commit to repeat a build exactly). `jobs` is the number of processes that parse event files.
    Raw downloads are deleted after use unless `keep_raw` names a directory. With `use=True` the directory becomes the
    active constants directory for this session. Reading event files needs the `retrosheet` extra. `download`,
    `parse` and `published` are the network and parser steps, replaceable for offline use and tests.
    """
    fetch_season = download or download_season
    read_events = parse or parse_events
    is_published = published or _published
    dest = Path(directory) if directory is not None else default_cache_dir()
    work = dest / _WORK
    work.mkdir(parents=True, exist_ok=True)
    held = _load_built(work)

    if seasons is not None:
        wanted = sorted(set(seasons))
    else:
        last = through
        if last is None:
            today = datetime.date.today().year
            last = next(
                (y for y in range(today, EARLIEST_SEASON - 1, -1) if is_published(y, ref)), None
            )
        if last is None:
            raise BuildError("Could not find a published season on the Retrosheet mirror.")
        first = first_season if first_season is not None else last - DEFAULT_SPAN + 1
        wanted = list(range(first, last + 1))
    early = [s for s in wanted if s < EARLIEST_SEASON]
    if early:
        raise BuildError(
            f"Seasons before {EARLIEST_SEASON} are not supported (asked for {early[:3]}): nothing earlier "
            "has been checked against published values."
        )

    built: list[int] = []
    already: list[int] = []
    unavailable: list[int] = []
    notes: dict[int, list[str]] = {}
    for season in wanted:
        if season in held and not rebuild:
            already.append(season)
            continue
        with tempfile.TemporaryDirectory(prefix="sabermetricspy-raw-") as scratch:
            raw_dir = Path(keep_raw) / str(season) if keep_raw is not None else Path(scratch)
            raw = fetch_season(season, raw_dir, ref=ref)
            if raw is None:
                unavailable.append(season)
                continue
            result: SeasonBuild = summarize_season(
                read_events(raw.event_files, season, jobs=jobs),
                parse_game_logs(raw.game_log),
                season,
            )
        record = {
            "season": season,
            "weights": result.weights,
            "league_war": result.league_war,
            "park": result.park,
            "provenance": _provenance(raw, ref),
            "notice": RETROSHEET_NOTICE,
        }
        with _publish_lock(work):
            _write_atomic(work / f"season-{season}.json", json.dumps(record, indent=1))
        built.append(season)
        if result.notes:
            notes[season] = list(result.notes)

    # Publish from what is on disk, under the lock, so two builds into one folder keep each other's seasons and a
    # retry repairs files a failed write left missing or stale.
    with _publish_lock(work):
        held = _load_built(work)
        files = _assemble(dest, held) if held else []
    if use:
        use_constants(dest)
    return BuildReport(
        directory=dest,
        built=built,
        already_built=already,
        unavailable=unavailable,
        files=files,
        notes=notes,
    )


__all__ = [
    "WOBA_FILE",
    "BuildError",
    "BuildReport",
    "build_constants",
    "download_season",
    "parse_events",
    "parse_game_logs",
    "summarize_season",
]
