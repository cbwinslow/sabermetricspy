"""Where the open-data builder reads Retrosheet from, and how it turns the files into tables (ADR-0088).

Retrosheet's event files and game logs come from the Chadwick Baseball Bureau's GitHub mirror
(`chadwickbureau/retrosheet`, branch `official` by default, the unchanged Retrosheet release). Nothing here runs on
import. `download_season` is the only network call. `parse_game_logs` reads the documented fixed 161-field game
log layout itself; `parse_events` hands the event files to `retrosheetpy` (GPL-3.0-or-later, the optional
`retrosheet` extra), imported only when it is called.

The information used here was obtained free of charge from and is copyrighted by Retrosheet. Interested parties may
contact Retrosheet at "www.retrosheet.org".
"""

from __future__ import annotations

import csv
import json
import multiprocessing
import os
import re
import time
import urllib.error
import urllib.request
from collections.abc import Sequence
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from pathlib import Path

import polars as pl
from pydantic import BaseModel, ConfigDict

MIRROR_URL = "https://raw.githubusercontent.com/chadwickbureau/retrosheet/{ref}/"
DEFAULT_REF = "official"
USER_AGENT = "sabermetricspy (https://github.com/cbwinslow/sabermetricspy)"
RETROSHEET_NOTICE = (
    "The information used here was obtained free of charge from and is copyrighted by Retrosheet. "
    'Interested parties may contact Retrosheet at "www.retrosheet.org".'
)
_TEAM_ID = re.compile(r"[A-Z0-9]{3}")
ALL_STAR_TEAMS = frozenset({"ALS", "NLS"})
"""Pseudo-teams in the team list that hold All-Star Game files, not regular-season games."""

# The event-file columns the builder reads (Chadwick `cwevent` names, as written by retrosheetpy).
EVENT_COLUMNS: tuple[str, ...] = (
    "GAME_ID",
    "EVENT_ID",
    "INN_CT",
    "BAT_HOME_ID",
    "OUTS_CT",
    "START_BASES_CD",
    "EVENT_CD",
    "EVENT_OUTS_CT",
    "EVENT_RUNS_CT",
    "BAT_EVENT_FL",
    "AB_FL",
    "SH_FL",
    "SF_FL",
    "BAT_FLD_CD",
    "BATTEDBALL_CD",
    "BAT_TEAM_ID",
    "FLD_TEAM_ID",
    "RUN1_SB_FL",
    "RUN2_SB_FL",
    "RUN3_SB_FL",
)

# Game log fields by position (Retrosheet's glfields.txt): the visitor's block starts at 21, the home block 28 later.
_GAME_LOG_HEAD: dict[int, str] = {
    0: "date",
    1: "game_number",
    3: "visiting_team",
    4: "visiting_league",
    6: "home_team",
    7: "home_league",
    9: "visiting_score",
    10: "home_score",
    16: "park_id",
}
_GAME_LOG_TEAM_BLOCK: dict[int, str] = {
    0: "ab",
    1: "hits",
    2: "2b",
    3: "3b",
    4: "hr",
    7: "sf",
    8: "hbp",
    9: "bb",
    10: "ibb",
    11: "so",
    12: "sb",
    13: "cs",
    18: "ind_er",
}
_GAME_LOG_FIELDS = 161
_VISITOR_BLOCK = 21
_HOME_BLOCK = 49


class BuildError(RuntimeError):
    """A season could not be downloaded, parsed or checked."""


class RawSeason(BaseModel):
    """The files of one downloaded season and where they came from."""

    model_config = ConfigDict(frozen=True)

    season: int
    event_files: tuple[Path, ...]
    game_log: Path
    ref: str
    release: str | None


def fetch_optional(url: str, *, retries: int = 3) -> bytes | None:
    """The bytes at `url`, or None when the server says 404 (not published)."""
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    last: Exception | None = None
    for attempt in range(retries):
        try:
            with urllib.request.urlopen(request, timeout=60) as resp:
                return resp.read()
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                return None
            last = exc
        except (urllib.error.URLError, TimeoutError) as exc:
            last = exc
        time.sleep(2.0 * (attempt + 1))
    raise BuildError(f"Could not fetch {url}: {last}")


@lru_cache(maxsize=8)
def release_name(ref: str = DEFAULT_REF) -> str | None:
    """The mirror's release label (for example "December 2026"), or None when it cannot be read."""
    body = fetch_optional(MIRROR_URL.format(ref=ref) + "RELEASE.json")
    if body is None:
        return None
    try:
        return str(json.loads(body).get("name") or "") or None
    except (ValueError, AttributeError):
        return None


def download_season(
    season: int, dest: str | Path, *, ref: str = DEFAULT_REF, pause: float = 0.1
) -> RawSeason | None:
    """Download one regular season's event files and game log into `dest`; None when the season is not published.

    `ref` is a branch, tag or commit of the mirror; pin a commit to rebuild the same numbers later.
    """
    root = Path(dest)
    root.mkdir(parents=True, exist_ok=True)
    base = MIRROR_URL.format(ref=ref) + f"seasons/{season}/"
    manifest = fetch_optional(base + f"TEAM{season}")
    if manifest is None:
        return None
    paths: list[Path] = []
    for line in manifest.decode("utf-8", errors="replace").splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < 2 or not parts[0] or parts[0] in ALL_STAR_TEAMS:
            continue
        if not _TEAM_ID.fullmatch(parts[0]):
            raise BuildError(f"TEAM{season} lists an odd team id {parts[0]!r}; not downloading.")
        ext = "EVA" if parts[1].upper() == "A" else "EVN"
        name = f"{season}{parts[0]}.{ext}"
        body = fetch_optional(base + name)
        if body is None:
            raise BuildError(f"{name} is listed in TEAM{season} but is not in the mirror ({ref}).")
        path = root / name
        path.write_bytes(body)
        paths.append(path)
        time.sleep(pause)
    log = None
    for name in (f"GL{season}.TXT", f"gl{season}.txt", f"GL{season}.txt", f"gl{season}.TXT"):
        log = fetch_optional(base + name)
        if log is not None:
            break
    if not paths or log is None:
        raise BuildError(f"Season {season}: the mirror ({ref}) has no event files or no game log.")
    log_path = root / f"GL{season}.TXT"
    log_path.write_bytes(log)
    return RawSeason(
        season=season,
        event_files=tuple(sorted(paths)),
        game_log=log_path,
        ref=ref,
        release=release_name(ref),
    )


def parse_game_logs(path: str | Path) -> pl.DataFrame:
    """Read one Retrosheet game log (`GLyyyy.TXT`, 161 comma-separated fields, no header).

    Returns one row per game with `game_id` (home team + date + game number, the event files' key), `season`,
    teams, leagues, scores, park id, and each side's batting counts (`vis_ab`, `home_hr`, ...) and individual
    earned runs (`vis_ind_er`). A row with the wrong field count raises `BuildError` rather than being skipped.
    """
    with Path(path).open(encoding="utf-8", errors="replace", newline="") as handle:
        for number, record in enumerate(csv.reader(handle), start=1):
            if len(record) != _GAME_LOG_FIELDS:
                raise BuildError(
                    f"{path}: line {number} has {len(record)} fields, expected {_GAME_LOG_FIELDS}."
                )
    try:
        frame = pl.read_csv(
            path,
            has_header=False,
            infer_schema=False,
            quote_char='"',
            truncate_ragged_lines=False,
            encoding="utf8-lossy",
        )
    except pl.exceptions.PolarsError as exc:
        raise BuildError(
            f"{path}: not a game log of {_GAME_LOG_FIELDS} fields per game ({exc})."
        ) from exc
    if frame.width != _GAME_LOG_FIELDS:
        raise BuildError(
            f"{path}: expected {_GAME_LOG_FIELDS} fields per game, found {frame.width}."
        )
    frame = frame.rename({old: f"c{i}" for i, old in enumerate(frame.columns)})
    columns: list[pl.Expr] = [pl.col(f"c{i}").alias(name) for i, name in _GAME_LOG_HEAD.items()]
    for prefix, start in (("vis", _VISITOR_BLOCK), ("home", _HOME_BLOCK)):
        columns += [
            pl.col(f"c{start + i}").alias(f"{prefix}_{n}") for i, n in _GAME_LOG_TEAM_BLOCK.items()
        ]
    out = frame.select(columns)
    numeric = [
        c
        for c in out.columns
        if c
        not in {"date", "visiting_team", "visiting_league", "home_team", "home_league", "park_id"}
    ]
    out = out.with_columns(pl.col(c).cast(pl.Int64, strict=True) for c in numeric)
    return out.with_columns(
        pl.col("date").str.slice(0, 4).cast(pl.Int64).alias("season"),
        (pl.col("home_team") + pl.col("date") + pl.col("game_number").cast(pl.Utf8)).alias(
            "game_id"
        ),
    )


def _parse_one(path: str, season: int) -> pl.DataFrame:
    try:
        from retrosheetpy.parse.events import EventParser
    except ImportError as exc:  # pragma: no cover - exercised only without the extra
        raise BuildError(
            "Reading Retrosheet event files needs retrosheetpy: pip install 'sabermetricspy[retrosheet]'."
        ) from exc
    table = EventParser().parse_files([Path(path)], year=season)
    return pl.from_arrow(table).select(list(EVENT_COLUMNS))  # type: ignore[union-attr]


def parse_events(
    files: Sequence[str | Path], season: int, *, jobs: int | None = None
) -> pl.DataFrame:
    """Parse event files into one table of the columns in `EVENT_COLUMNS`, one process per file when `jobs` > 1.

    Uses `retrosheetpy` (GPL-3.0-or-later; optional extra `retrosheet`), which is imported here and nowhere else.
    Workers are started with "spawn" on every system, so a script that calls this with `jobs` above 1 must do so under
    `if __name__ == "__main__":`; pass `jobs=1` to parse in this process.
    """
    paths = [str(f) for f in files]
    if not paths:
        raise BuildError(f"Season {season}: no event files.")
    workers = jobs if jobs is not None else min(4, os.cpu_count() or 1)
    if workers <= 1 or len(paths) == 1:
        frames = [_parse_one(p, season) for p in paths]
    else:
        # "spawn", not the Linux default "fork": Polars has already started threads in this process, and a forked
        # child that inherits their locks can hang.
        context = multiprocessing.get_context("spawn")
        with ProcessPoolExecutor(max_workers=min(workers, len(paths)), mp_context=context) as pool:
            frames = list(pool.map(_parse_one, paths, [season] * len(paths)))
    return pl.concat(frames)


__all__ = [
    "ALL_STAR_TEAMS",
    "DEFAULT_REF",
    "EVENT_COLUMNS",
    "RETROSHEET_NOTICE",
    "BuildError",
    "RawSeason",
    "download_season",
    "fetch_optional",
    "parse_events",
    "parse_game_logs",
    "release_name",
]
