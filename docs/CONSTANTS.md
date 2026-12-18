# Seasonal constants: what you supply and where it comes from

sabermetricspy ships **no** third-party constants (ADR-0068). Metrics that need a season's constants (wOBA, wRC+, FIP and
the rest) read them at run time from tables on your machine; nothing is baked into the formulas. There are two ways to
put the tables there, and one command each. This page says what the library needs, what each command writes, and what
it can and cannot compute.

## The quickest start: build them from open data

```text
pip install "sabermetricspy[retrosheet]"
sabermetrics constants build
```

or `sabermetricspy.constants_build.build_constants()` from Python. This downloads Retrosheet event files and game logs for the
latest five seasons from the Chadwick Bureau's mirror, computes the constants itself (ADR-0088), and writes the cache
files below to your cache directory (`sabermetrics constants path` prints it). Nothing from FanGraphs is read. It takes a
few minutes per season (most of it is parsing the event files; `--jobs` sets how many processes do it). Raw downloads are
deleted after use, each season is built once, and a rerun builds only new seasons. Useful options:

| Option | Meaning |
|---|---|
| `--seasons 2023 2024` | build only these seasons |
| `--first-season 1990 --through 2025` | build a range (1990 is the earliest supported season) |
| `--rebuild` | build seasons again, for example after a new Retrosheet release |
| `--ref <commit>` | read a pinned commit of the mirror, so the same numbers come out again |
| `--keep-raw DIR` | keep the downloaded Retrosheet files |
| `--jobs N` | processes that parse event files (default: up to 4); from Python on any system (workers are started with "spawn"), call `build_constants` with `jobs` above 1 under `if __name__ == "__main__":` or pass `jobs=1` |

Use the data under Retrosheet's notice: *The information used here was obtained free of charge from and is copyrighted by
Retrosheet. Interested parties may contact Retrosheet at "www.retrosheet.org".* The notice is in the header of every file
the command writes and is printed when it finishes. The event parser is `retrosheetpy` (GPL-3.0-or-later), which is the
optional `retrosheet` extra; sabermetricspy imports it only inside `sabermetricspy.constants_build.sources.parse_events`.

| File written | Holds | Built from |
|---|---|---|
| `woba_constants.yaml` | wOBA weights, scale and league wOBA; league runs per PA, runs per win, cFIP, league ERA and FIP (MLB, AL, NL), OBP, SLG, K% and BB%, non-pitcher wRC per PA (MLB, AL, NL), stolen-base runs, kwERA constant (through 2020), HR per fly ball (through 2019) | play-by-play run expectancy and summed counts |
| `park_factors.yaml` | `basic_5yr`, `basic_1yr`, `hr_factor` for the latest built season | game logs, home and road |
| `park_fip.yaml` | FIP park factor, every built season | game logs, home and road |
| `league_war.yaml` | games, plate appearances, runs, outs | event files |

**How they are computed** (the same definitions in every season, no fitted constants):

- *Run expectancy:* mean runs to the end of the half-inning by outs and bases, from every event of the season
  (`RunExpectancyMatrix`). An event's run value is runs on the event + RE after - RE before.
- *wOBA weights:* each wOBA plate appearance (no intentional walks, catcher interference or sacrifice hits) is a walk,
  hit by pitch, single, double, triple, home run or out; the weight is the event's mean run value minus the out's, times a
  scale chosen so league wOBA equals league on-base percentage with unintentional walks (`LinearWeightsEstimator`).
- *League constants:* sums of counts, divided at the end. cFIP is league ERA minus the league FIP numerator over
  innings. Runs per win is 9 x R/IP x 1.5 + 3. The caught-stealing value is -(2 x runs per out + 0.075); a steal is
  worth 0.20. Non-pitcher wRC per PA uses the batter's position at the plate.
- *Park factors:* the FanGraphs Library "5 Year Regressed Park Factors" method (`sabermetricspy.value.park`): the raw
  home/road factor `H*T / ((T-1)*R + H)`, the composite `(raw + 1) / 2`, a games-weighted average over up to five
  seasons centred on the season (same team, same park), then the regression `1 - (1 - factor) * X`. The factor for the
  latest season uses fewer seasons, as the method says, so it changes when a later season is built.

**How close they are to published values** is in [VERIFICATION.md](VERIFICATION.md#open-data-constants-adr-0088). In
short: league totals and rates match FanGraphs within its rounding; park factors differ by about 1 point on average
(4 at most); wOBA weights differ by up to 0.09 on the triple weight and up to 0.04 on the others (the scale by up to 0.04), which moved wRC+ by 0.1 to 2.9 points on four
made-up 2024 batter lines. These are
not FanGraphs' numbers: FanGraphs does not publish enough of its method to reproduce them exactly.

**What it does not build**, and why:

- **SIERA constant:** left null. FanGraphs' constant is not published as a method, and Retrosheet's batted-ball
  types are not the data FanGraphs uses. SIERA needs a table you supply (below).
- **HR per fly ball, league xFIP, after 2019:** Retrosheet's batted-ball coding changed in 2020 (pop-ups are
  about five times as common in 2024 as in 2016), and its HR/FB runs 0.014 to 0.039 above FanGraphs' from 2020 to 2026, so
  those seasons are left null (a build also leaves a season null when under 95% of balls in play carry a type).
- **kwERA constant after 2020:** left null; kwERA then uses Tango's 5.40 (ADR-0067).
- **`pitcher_war.yaml`:** needs league pitching totals by individual pitcher; supply it yourself.
- **Seasons before 1990:** refused. The outside values the build is compared with start in 1990, so nothing earlier is claimed.
- **2020** is built like any other season. It was 60 games long, so its counts are small and its weights are noisier;
  decide for your own study whether to weight or flag it.

## The other way: fetch FanGraphs' tables

```text
sabermetrics constants update
```

or `sabermetricspy.fetch.update_constants()` from Python. This mirrors R's `baseballr` (`fg_guts`, `fg_park`) and
writes to the same cache directory:

| File | From | Fetched |
|---|---|---|
| `guts.csv` | FanGraphs Guts! constants, 1871 on | whole, every run |
| `park_fip.yaml`, `park_factors.yaml` | FanGraphs park factors, 1990 on | missing seasons plus the latest two |
| `league_war.yaml` | MLB Stats API team totals, 1990 on | missing seasons plus the latest two |

**Refresh once a season** (and after the season ends, since the latest two seasons are refetched while their totals
move): rerun the same command. It is safe to repeat. Use the data under FanGraphs'
[terms of service](https://www.fangraphs.com/about/terms-of-service); the library fetches for your own use and never
redistributes the tables. Nothing is fetched on import or by a calculation: a missing table raises
`ConstantsNotFoundError` pointing at these commands.

Both commands write `park_fip.yaml`, `park_factors.yaml` and `league_war.yaml` to the same directory, so the one run
last wins for those files. For the wOBA table the order is fixed: `woba_fangraphs.yaml` (written by hand), then
`woba_constants.yaml` (from `build`), then `guts.csv` (from `update`). To keep both sets, give each command its own
`--dir` and point `use_constants` at the one you want.

## Supplying a Guts! table yourself

If you cannot fetch (offline, or you want to pin a copy), save the table as `guts.csv` by hand (copy it from the
[Guts! page](https://www.fangraphs.com/guts.aspx?type=cn), or in R `write.csv(baseballr::fg_guts(), "guts.csv",
row.names = FALSE)`) and point at it:

```python
import sabermetricspy as sp

sp.use_guts(
    "guts.csv"
)  # Season, wOBA, wOBAScale, wBB ... R/PA, R/W, cFIP (web or baseballr column names)
```

A season missing from your table raises `ConstantsNotFoundError`; the library never borrows another season's values.

### What a Guts!-only table supports

| Works | Needs more than Guts! (add the field to `woba_fangraphs.yaml`, or the call raises or returns null) |
|---|---|
| wOBA, wRAA, FIP, the batting rate metrics | `OPS+` (`lg_obp`, `lg_slg`), `K%+` and `BB%+` (`lg_k_pct`, `lg_bb_pct`, and the league versions): raise `ConstantsNotFoundError` naming the field |
| wRC+ is computed, but with league runs per PA (which includes pitchers) | exact wRC+ needs `lg_wrc_per_pa` (non-pitcher wRC/PA) |
| kwERA, using Tango's 5.40 when no seasonal constant is given | the seasonal kwERA constant (`kwera_constant`; Lahman computes it through 2020) |
| | wSB, BsR and Off (`lg_wsb`, league stolen-base runs per opportunity; raise `ConstantsNotFoundError`) |
| | xFIP (`lg_hr_per_fb`), SIERA (`siera_constant`), FIP- / ERA- / ERA+ (league ERA and FIP): null |

## Constants directory (park factors, WAR inputs)

Park-adjusted FIP, pitcher WAR and position-player WAR need more than Guts!. Put these YAML files in a directory and
call `sp.use_constants(path)` (or set `SABERMETRICSPY_CONSTANTS`). Every file is optional; a calculation raises
`ConstantsNotFoundError` naming the one it lacks.

| File | Holds | Where the values come from |
|---|---|---|
| `woba_fangraphs.yaml` | the same fields as Guts!, plus league ERA/FIP/xFIP, HR/FB, wRC/PA, SIERA and kwERA constants (`seasons: {2024: {...}}`; fields in `sabermetricspy.types.context.WOBAWeights`); `woba_constants.yaml` (from `build`) has the same layout | Guts! for the weights; the league fields can be computed (below) |
| `park_factors.yaml` | `parks: {COL: {park_id, team_id, season, basic_5yr, basic_1yr, hr_factor}}` | FanGraphs park factors page (`guts.aspx?type=pf`) |
| `park_fip.yaml` | `seasons: {2024: {NYY: 102, ...}}`, the park input of FIP- and pitcher WAR | FanGraphs park factors page, FIP column |
| `pitcher_war.yaml` | `seasons: {2024: {al: {...}, nl: {...}}}` league pitching totals | FanGraphs leaderboard league totals; **not fetched yet**, supply it yourself |
| `league_war.yaml` | `seasons: {2024: {games, pa, runs, outs}}` | fetched by `update_constants` (MLB Stats API) |

Files `update_constants` writes (`guts.csv`, `park_fip.yaml`, `park_factors.yaml`, `league_war.yaml`) sit in the same
directory; `woba_fangraphs.yaml`, when you add it, takes precedence over `guts.csv` for the wOBA table.

## What the library computes from data you hold

- **League constants from Lahman:** `sabermetricspy.lahman.league_constants(season, lahman_dir=...)` gives runs per PA,
  OBP, SLG, ERA, cFIP, the kwERA constant and the caught-stealing run value from the batting and pitching CSVs of the
  official [SABR Lahman database](https://sabr.org/lahman-database/) (download it from that page; CC BY-SA 3.0, credit
  SABR and Sean Lahman). These matched the FanGraphs values within their rounding for 1990 to 2025 (ADR-0067).
  Do not use unofficial mirrors.
- **Linear weights from play-by-play:** `LinearWeightsEstimator` fits wOBA weights from your own event data; on
  Retrosheet 2016 they land within 0.001 to 0.03 of Guts!.
- **Run expectancy:** `RunExpectancyMatrix.fit` builds RE24 from your events.

## Not covered by Lahman

Park factors, SIERA constants and batted-ball league rates cannot be derived from Lahman. Park factors and HR per fly
ball (through 2019) come from `sabermetrics constants build` (above) or from FanGraphs; SIERA constants come from
FanGraphs or your own data. The build does not read Lahman (CC BY-SA 3.0, which the Apache-2.0 package must not
bundle): it computes the same league totals from Retrosheet (batting counts, runs and outs from the event files; earned runs from the game logs), and they agree with the published values
Lahman was checked against in ADR-0067 (VERIFICATION.md).

## Maintainers

`tools/` holds scripts that query FanGraphs, MLB and the Chadwick Bureau to rebuild reference data and test fixtures.
They are maintainer tooling, are not part of the installed package, and their outputs are kept out of the repository
(see `.gitignore`).
