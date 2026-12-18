# ADR-0088: Open-Data Seasonal Constants Builder

Status: Proposed (owner review pending); implemented on branch `feat/constants-build`, OpenSpec change `add-open-constants-builder`

## Context
ADR-0066 decided that the package must not ship or redistribute FanGraphs values, and ADR-0069 made `sabermetrics constants update` fetch FanGraphs' tables to the user's machine. The owner wants the package to be useful to non-commercial users and to keep the option of a paid product, so the constants need to come from open data. MLB's data terms allow non-commercial use only. Retrosheet is free with an attribution notice. Lahman (SABR) is CC BY-SA 3.0, which the Apache-2.0 package must not bundle. ADR-0067 already computes league totals from Lahman files the caller supplies, and ADR-0066 measured that wOBA weights need play-by-play run expectancy, and that park factors need home and road splits.

## Decision
Add `sabermetricspy.constants_build` and the command `sabermetrics constants build`. It downloads one season's Retrosheet event files and game log from the Chadwick Baseball Bureau mirror on GitHub (`chadwickbureau/retrosheet`, branch `official`, or any commit the caller pins), computes the constants, and writes the cache files the library already reads. The loader gets one new file name, `woba_constants.yaml` (precedence: `woba_fangraphs.yaml`, then `woba_constants.yaml`, then `guts.csv`).

- **Data:** Retrosheet only. Event files give run expectancy, plate-appearance counts, outs, batted-ball types and the non-pitcher split; game logs give league membership, earned runs, stolen bases and the home and road games of each park. Lahman is not read: it is CC BY-SA, has no download the library uses, and the game logs give the same totals.
- **wOBA:** the existing `RunExpectancyMatrix` (fitted on the season's own events) and `LinearWeightsEstimator`; run value = runs + RE after - RE before; wOBA plate appearances exclude intentional walks, catcher interference and sacrifice hits; league wOBA is set equal to league OBP with unintentional walks.
- **League constants:** summed counts. cFIP, kwERA constant (through 2020), runs per win (9 x R/IP x 1.5 + 3), caught-stealing value, stolen-base runs per opportunity, non-pitcher wRC per PA (MLB, AL, NL), league and per-league ERA, FIP and rates.
- **Park factors:** the FanGraphs Library "5 Year Regressed Park Factors" method already in `value.park` (raw factor, composite, games-weighted five-season window in the same park, regression by seasons used), for runs (`basic_1yr`, `basic_5yr`), home runs and FIP (`park_fip.yaml`).
- **Stays unsupported, stated in the docs and the build output:** the SIERA constant (no published derivation; FanGraphs' own constant is not documented as a method); `pitcher_war.yaml`; HR per fly ball and league xFIP after 2019 (Retrosheet's batted-ball coding changed in 2020); the kwERA constant after 2020; seasons before 1990.
- **Parsing:** event files are read with `retrosheetpy` (GPL-3.0-or-later) through the existing optional `retrosheet` extra, imported only inside `parse_events`. Game logs are read by the package itself (a documented 161-field CSV). The download, parse and published-check steps are arguments of `build_constants`, so another parser that returns the columns in `EVENT_COLUMNS` can replace `retrosheetpy`.
- **Checks:** a game in the game log with no events, a team missing from the game log, or event runs that differ from game-log runs by more than 0.1% stop the build with `BuildError`.

### Measured against published values
Outside values (FanGraphs Guts! and leaderboards, recorded only in tests and here, ADR-0066) compared on 21 seasons: 1990, 1995, 2000, 2005, 2010 to 2026 (measured 2026-12-17; gaps are mine minus published).

| Constant | Gap over the seasons measured |
|---|---|
| League wOBA, OBP, SLG, K%, BB%, runs per PA, runs per win, cFIP, ERA (MLB, AL, NL), FIP (AL, NL), caught-stealing value, stolen-base runs per opportunity, non-pitcher wRC per PA (MLB, AL, NL), per-league K% and BB% | all within 0.002; most within the published value's rounding (largest: AL ERA +0.0018, ERA +0.0008, cFIP +0.0007, wRC/PA -0.0002) |
| kwERA constant, 1990 to 2020 (15 seasons measured) | -0.0002 to +0.0008 |
| HR per fly ball, 2005 and 2010 to 2019 (11 seasons measured) | -0.0047 to -0.0006; from 2020 +0.0143 to +0.0391 (not built) |
| wOBA scale | -0.023 to +0.039 (about 3% of 1.2) |
| wOBA weights: walk, hit by pitch | -0.013 to +0.034 |
| single, double | -0.011 to +0.005 and -0.030 to +0.022 |
| triple, home run | -0.055 to +0.092 and -0.044 to +0.031 |
| FIP park factor (whole numbers) | mean 0.4 to 1.2 points per season, largest single gap 4.0, over 21 seasons |
| 2024 `basic_5yr`, `basic_1yr`, `hr_factor` | mean 0.44, 0.40, 1.46 points; largest 2.5, 1.5, 4.0 |

The wOBA weights are the one place the build does not reproduce FanGraphs. It matches the method published for them (Tango's run values above the out), but FanGraphs does not publish its run-expectancy details, and the gap has no single sign (the scale is mostly high through 2019 and low from 2020). On four made-up 2024 batter lines the built weights change wOBA by at most 0.002 and wRC+ by 0.1 to 2.9 points (the largest for a batter with 150 walks). The result must not be described as FanGraphs' wOBA, only as wOBA weights computed from Retrosheet by the published method.

## Alternatives
- Read Lahman for the league totals, as ADR-0067 does, not chosen now because Lahman is CC BY-SA 3.0 (no bundling in an Apache-2.0 package), the user would have to download it by hand for a one-command build, and the game logs give the same totals; revisit if a Lahman cross-check inside the build is wanted (the `lahman` module stays for users who hold the files).
- Use MLB Stats API or Statcast play-by-play, not chosen now because MLB's terms allow non-commercial use only, which would block a paid product; revisit if MLB's terms change.
- Write our own Retrosheet event parser instead of `retrosheetpy`, not chosen now because the baserunning rules make it a large piece of code to keep correct; revisit if the GPL-3.0-or-later extra blocks a paid product (the `parse` argument and `EVENT_COLUMNS` are the seam, so a replacement does not touch the rest).
- Tune the weights until they match FanGraphs (for example by adding a constant to the out value), not chosen now because that would fit to FanGraphs' numbers instead of using a published method; revisit if FanGraphs documents its run expectancy.
- Publish the computed tables in a separate data repository so users need not parse, not chosen now because a build takes minutes and the numbers depend on the pinned mirror commit; revisit if build time is a barrier. Such a repository would carry the Retrosheet notice and would not contain Lahman or FanGraphs values (the build reads neither), so CC BY-SA would not apply to it.
- Derive park factors from Lahman's BPF and PPF, not chosen now because they are different numbers (ADR-0066).
- Build SIERA and HR per fly ball after 2019 from Retrosheet batted-ball types, not chosen now because no published derivation exists for the SIERA constant and the 2020 to 2026 types disagree with the published HR/FB by 0.014 or more; revisit if a documented source of batted-ball counts is found.
- Seasons before 1990, not chosen now because nothing earlier was compared with published values; revisit with a comparison.

## Consequences
- One new subpackage, one CLI subcommand, one new file name in the loader, one OpenSpec change. `sabermetrics constants update` is unchanged. Both commands write `park_fip.yaml`, `park_factors.yaml` and `league_war.yaml` to the same cache directory, so the one run last wins for those; docs/CONSTANTS.md says how to keep both with `--dir`.
- Retrosheet data is not in the wheel. The notice is in each written file and in the command output; NOTICE and docs/CONSTANTS.md carry it.
- Building the latest five seasons takes about 1 to 2 minutes a season with four processes (parsing is most of it), the work being done once per season; raw files are deleted.
- The latest built season's park factors use fewer seasons and change when a later season is built.
- The 2020 season is built like any other; its short length makes its weights noisier. Decide in each study whether to weight or flag it.
- Before a paid product ships or the tables are published, read Retrosheet's full terms at retrosheet.org (only the notice quoted by the Chadwick mirror was read for this change, because retrosheet.org did not answer from the build machine) and decide about the GPL extra.
