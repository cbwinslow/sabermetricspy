# Changelog

Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). Design reasons are in `docs/DECISIONS.md`.

## [Unreleased]

## [2.3.0] - 2026-12-18

### Added
- `sabermetrics constants build` and `sabermetricspy.constants_build.build_constants`: the seasonal constants (wOBA weights and scale, league wOBA, runs per PA, runs per win, cFIP, league ERA and FIP, non-pitcher wRC per PA, league rates, stolen-base runs, park factors for runs, home runs and FIP, league totals) computed from Retrosheet event files and game logs, with no FanGraphs value read or shipped. It writes the cache files the library already reads, so wOBA and wRC+ work after one command (ADR-0088, `docs/CONSTANTS.md`).
- The build stops, rather than publishing partial seasons, when the event files hold a game that is not in the game log or when a game-log record has the wrong field count; two builds into one folder serialize through a lock and keep each other's seasons; a rerun repairs missing or stale cache files from the saved season records; every saved file carries the Retrosheet notice.
- `woba_constants.yaml` is read by the constants loader: `woba_fangraphs.yaml` first, then `woba_constants.yaml`, then `guts.csv`.

### Not built (stated, not approximated)
- The SIERA constant, `pitcher_war.yaml`, HR per fly ball and league xFIP after 2019 (Retrosheet's batted-ball coding changed in 2020), the kwERA constant after 2020, and any season before 1990.

### Changed
- The `retrosheet` extra needs `retrosheetpy>=2.1.0`.

## [2.2.1] - 2026-12-18

### Fixed
- Metrics that need no seasonal constants (AVG, OBP, SLG, OPS, ISO, BABIP and others) failed on a fresh install with `ConstantsNotFoundError`. A missing constants table now fails only when a metric reads a constant.

### Added
- `examples/00_quickstart.py`, a first run that needs no download; `CONTRIBUTING.md`, `SECURITY.md` and issue templates.

## [2.2.0] - 2026-12-18

### Added
- `sabermetricspy.models.copula`: Gaussian and Clayton joint probability of two yes/no events and a fit of the dependence parameter (ADR-0087).
- `PairedBootstrapResult.minimum_detectable_effect`: the smallest loss difference the comparison would usually detect, with `alpha` and `power` as inputs (ADR-0085).

### Fixed
- Metrics no longer overflow or wrap on 8, 16, 32 or unsigned integer counts (basic Runs Created gave 4.1 instead of 826 on 16-bit counts, with no error). Integer count columns now come back as 64-bit (ADR-0086).
- Statcast preset VAA and HAA: the fifth-order series was applied to the raw ratio and failed at steep angles (-69 degrees came out as -1,240); the argument is now reduced first. Rows whose flight cannot be solved are no longer counted. The VAA formula string had the wrong sign (ADR-0082).

### Added
- `value.pythag.fit_pythag_exponent` and `PythagFit`: least-squares Pythagenpat power or fixed Pythagorean exponent from past team seasons, on a grid that widens until the best value is inside (ADR-0084).
- `value.park.park_split_factors`, `lagged_park_factors` and `shrink_to_neutral`: team-season home and road totals with raw factors from game rows, an earlier-seasons-only weighted average, and shrinkage toward neutral (ADR-0083).
- `elo_expected_score`, `elo_update`, `elo_game_ratings` and `EloGameRatings` (logistic Elo with optional home advantage, season pull and caller-supplied update weight) (ADR-0080).
- `evaluation.paired_cluster_bootstrap` and `PairedBootstrapResult`: loss difference between two forecasts with a percentile interval from resampling whole clusters (ADR-0081).
- `uncertainty.reliability`: `split_half_reliability`, `spearman_brown`, `stabilization_from_reliability`, `effective_sample_size` (harmonic mean, needed when sample sizes are skewed), `variance_components_n50` and `shrinkage_weight`, for stabilization points and regression to the mean (Carleton 2012 onward; Tango, Lichtman and Dolphin 2007). Tested by simulation with a known stabilization point. No OpenSpec change or ADR yet.
- `isod` (Isolated Discipline, Bill James / Tom Tango), measuring pure non-hit plate discipline (`OBP - AVG`) (ADR-0078).
- `bra` (Batter's Run Average, Cramer & Palmer 1974), the multiplicative run interaction `OBP * SLG` (ADR-0078).
- `erp` (Estimated Runs Produced, Paul Johnson 1985 / Jim Furtado 1999), linear weights run estimation from counting stats (ADR-0078).
- `erc` (Component ERA, Bill James), estimating earned run average from component events with a continuous piecewise spline at 2.24 (ADR-0079).
- `pythagenport_win_pct` (Pythagenport W%, Davenport & Woolner 1999), dynamic base-10 log exponent winning percentage estimator (ADR-0079).


## [2.1.0] - 2026-10-23

Eight published methods added from a documented research pass (ADR-0070 to ADR-0077), with review fixes (GitHub issue 13). Not breaking except the `calibration_table` default noted under Changed.

### Fixed
- Glicko-2: the volatility search is bounded and raises `ValueError` instead of hanging or dividing by zero; `games` may be a generator or an array. `ranked_probability_score` accepts forecasts rounded to a few decimals (row sums within 0.001). Review fixes from GitHub issue 13.

### Added
- `power_speed_number` (PSN, Bill James): harmonic mean of home runs and stolen bases, `2 HR SB / (HR + SB)`, null when HR + SB is 0. Reproduces Baseball-Reference's career values and SABR/Wikipedia season values (ADR-0070).
- `xr` and `xrr` (Furtado's Extrapolated Runs and Extrapolated Runs Reduced), weighted-offense run estimators with fixed published weights; the article's McGwire 1998 example reproduces (ADR-0071). XRB is not implemented (its printed example is inconsistent).
- `evaluation.expected_calibration_error` and `evaluation.maximum_calibration_error` (event form, equal-width right-closed bins, optional weights) (ADR-0073).
- `JamesSteinShrinker` (Efron and Morris 1975 arcsine James-Stein rule for equal-trial data); reproduces the paper's 18 printed estimates (ADR-0074). The `EmpiricalBayesShrinker` docstring no longer cites the 1975 paper for its Beta-binomial method.
- `evaluation.ranked_probability_score` for ordered-category forecasts (Epstein 1969; Murphy 1971), reproducing 60 of 62 printed table cells (ADR-0075).
- `evaluation.diebold_mariano_test` (Diebold-Mariano 1995, Bartlett long-run variance; HLN correction not applied) (ADR-0076).
- `glicko2_update`, `glicko2_expected_score` and `Glicko2Rating` (Glicko-2 rating update for one rating period); reproduces Glickman's worked example (ADR-0077).

### Changed
- `calibration_table` bins are now right-closed by default, `(k/n, (k+1)/n]`, as in scikit-learn and Guo et al.; a new `closed="left"` option keeps the previous `[k/n, (k+1)/n)` behaviour. Only a forecast exactly on an inner bin edge changes bin (rounded forecasts such as 0.1, 0.2 or 0.5 often do); pass `closed="left"` to keep the old results. `floor(p * n)` mis-binned some decimal edges for large n (ADR-0072).

## [2.0.2] - 2026-10-22

### Fixed
- League stolen-base runs per opportunity (`lg_wsb`) no longer defaults to 0: wSB, BsR and Off silently dropped the league term under a Guts!-only table. They now raise `ConstantsNotFoundError` naming `lg_wsb`; `docs/CONSTANTS.md` lists it.
- The source distribution no longer picks up README files below the project root; the examples test decodes subprocess output as UTF-8.

## [2.0.1] - 2026-10-22

Fixes from an independent review of 2.0.0.

### Fixed
- League OBP, SLG, K% and BB% no longer have hard-coded 2024-ish defaults: a Guts!-only table used to give wrong `OPS+`, `K%+` and `BB%+` for any season with no warning. They now raise `ConstantsNotFoundError` naming the missing field (`WOBAWeights.require`). `docs/CONSTANTS.md` lists exactly what a Guts!-only table supports.
- `use_constants` no longer discards a table set with `use_guts`; `use_guts(None)` clears it, and an empty table is rejected. A missing FIP park season raises `ConstantsNotFoundError` like the other tables.
- The source distribution no longer includes `tests/` or `openspec/` (no Savant or FanGraphs samples on PyPI); the 2024 park-factor table moved to local-only test data and the sample constants are cut to a few teams. `Development Status` is now Beta.
- Specs and docs that still described the nearest-season fallback, bundled tables or downloads were corrected; `docs/CONSTANTS.md` no longer scripts a download of FanGraphs' page.

## [2.0.0] - 2026-10-22

The library is computation-only again and ships no third-party constants (ADR-0068). Breaking changes.

### Migrating from 1.x
| 1.x | 2.0.0 |
|---|---|
| bundled constants, no setup | call `sp.use_guts("guts.csv")` (a FanGraphs Guts! table you downloaded) or `sp.use_constants(dir)`; see `docs/CONSTANTS.md` |
| `bundled_constants()` | `constants_table()` |
| a season missing from the table warned and used the nearest one | raises `ConstantsNotFoundError` |
| `download_register()`, `update_register()`, automatic register refresh, `$SABERMETRICSPY_AUTO_UPDATE` | download the Chadwick Register yourself (`tools/fetch_register.py` is the old code), then `load_register(path)` or `$SABERMETRICSPY_REGISTER` |
| `lahman.download_lahman()` | download the official database from sabr.org/lahman-database, then `league_constants(season, lahman_dir=...)` or `$SABERMETRICSPY_LAHMAN` |

### Removed
- All network access from the package, and the five bundled constants tables (`woba_fangraphs`, `park_factors`, `park_fip`, `pitcher_war`, `league_war`). The large league-wide FanGraphs test compilations are no longer tracked in git (history is not rewritten).

### Added
- `use_guts`, `load_guts` (a Guts! table as a CSV or frame, web or baseballr column names), `use_constants`, `$SABERMETRICSPY_CONSTANTS`, `constants_table`, `ConstantsNotFoundError`, `docs/CONSTANTS.md`, `tools/fetch_register.py`.

### Changed
- Tests use a one-season sample (`tests/constants_sample`) when the maintainer's local table is absent; a season outside the sample is reported as skipped, and uncollected modules are listed with a count in the run summary.

## [1.5.0] - 2026-10-22

### Added
- `sabermetricspy.lahman` (`download_lahman`, `league_constants`, `LeagueConstants`): league runs per PA, OBP, SLG, ERA, cFIP, kwERA constant and the caught-stealing run value computed from the Lahman database, with no third-party table shipped (ADR-0067). Matches the bundled FanGraphs values within their rounding for 1990-2025; tests use a small CC BY-SA Lahman sample.
- `examples/07_from_savant_csv_to_metrics.py`: a short worked example from a Savant CSV and season totals to metrics with provenance; `docs/RELEASING.md`: the release and PyPI checklist.
- `.github/workflows/publish.yml`: PyPI trusted-publishing workflow that runs when a GitHub release is published (needs a one-time pending-publisher setup on pypi.org).

### Documented
- FanGraphs Terms of Service findings for the bundled constants and test fixtures (`docs/CREDITS.md`). ADR-0066: the owner chose not to redistribute FanGraphs values, so the bundled table is to be replaced by values built from open data; wOBA weights, park factors and batted-ball constants still need a play-by-play source. Until then the package is not published to PyPI.

## [1.4.2] - 2026-10-21

Release-readiness cleanup after an independent review.

### Fixed
- Examples 01 and 05 crashed (SIERA now needs `start_ip`; `total_break` was removed in 1.0.1). `tests/test_examples.py` now runs every example so they cannot drift again.
- Specs, docstrings, README and docs no longer describe removed items (head-to-head Pythagorean spec deleted; `TOTAL_BREAK`, `WHIFF_PER_100`, `TWO_STRIKE_CHASE_PCT`, `WGDP` removed from the registry specs).
- The unused `bayesian` and `adapters` extras are dropped and `all` now covers pandas, pyarrow, duckdb and the Retrosheet tools.
- CI also runs the opt-in Markov win-expectancy check against Retrosheet 2016.

## [1.4.1] - 2026-10-21

### Documented
- BsR gap narrowed: FanGraphs' Offense equals Batting plus BaseRunning exactly (146, 135 and 111 players in 2016, 2019, 2024), so BaseRunning is the total in use; its listed parts differ from it by a standard deviation of 1.9 runs. `bsr` stays experimental.

## [1.4.0] - 2026-10-21

Review-driven cleanup (ADR-0065).

### Removed
- Metrics `rc27`, `qera` and `speed_score`; `MarkovChainModel.fit` (event-probability chain; `fit_transitions` stays), `MonteCarloSimulator` and `Log5Model.extended_pythagorean_home_win_prob`: no published value or documented method.

### Changed
- `off` and `sweet_spot_pct` are `approximate` (not compared with the FanGraphs Off column and built on experimental `bsr`; sweet spot measured 0.5 to 2.1 points high). Notes for `ip`, `ra9`, `k_minus_bb_pct` and `der` state exactly what their tests show; the DER mean gap is 0.0025 and its cause is unconfirmed.

## [1.3.0] - 2026-10-21

### Added
- Golden tests against FanGraphs leaderboards (833 batter-seasons, 2,005 pitcher-seasons; `tools/fg_leaderboards.R`): OBP, SLG, ISO, BB%, K%, BB/K, K-BB%, K/BB match to the fourth decimal; IP matches exactly; RA9 equals ERA when every run is earned.
- Golden test of `der` against Baseball-Reference's team DefEff, all 30 teams of 2016.

### Changed
- `der` is `approximate` rather than `experimental`: 0.0026 above Baseball-Reference on average (0.0047 at most), since Baseball-Reference estimates reached-on-error rather than counting it.

## [1.2.0] - 2026-10-21

### Added
- Golden tests: xFIP (138 FanGraphs pitcher-seasons), Game Score 2.0, Shutdown and Meltdown (FanGraphs game logs), pitcher WAR (1,477 leaderboard pitcher-seasons). `game_score_v2` is now `approximate` (one point off FanGraphs on 34 of 55 starts); `xfip`, `shutdown` and `meltdown` are tied to FanGraphs values.
- `get_fip_park_factor(team, season)` and `data/constants/park_fip.yaml`: FanGraphs' FIP park factor for 1990-2026, the park input of FIP-. With it the older FIP- fixtures (Johnson, Schilling, Mussina, Maddux, Morris, Martinez, Skubal) are within 0.25 points.

### Explained
- Three gaps recorded in 1.1.0 now have causes: FanGraphs computes the 2020 league adjustment from MLB-wide components, divides 2000 WAR by 10.689 while its replacement term uses 10.795, and its own 1998 totals give the bundled runs per win (the published Guts figure is the outlier). BsR's leaderboard total still does not equal its listed parts (standard deviation 1.7 runs in 2016 and 2024).

## [1.1.0] - 2026-10-21

Outside tie-out audit (ADR-0064).

### Removed
- `WinProbabilityModel` (and its leverage index) and `xbh_pct`: no published method or value.

### Changed
- Position-player WAR uses the FanGraphs replacement formula with bundled per-season MLB games and plate appearances (`data/constants/league_war.yaml`); the flat 20 runs per 600 PA default is gone (`replacement_runs_per_600_pa` is still available).
- `siera` is FanGraphs' 2011 version (netGB = GB - FB, starter-innings term, measured per-season constants; needs `start_outs` or `start_ip`). `fip_minus` and `xfip_minus` use the pitcher's own league constant; `xfip_minus` has no park term.
- `der` is the MLB glossary formula and needs `roe`. `Log5Model.team_matchup_prob` takes `home_advantage` (Tango's multiplicative form) instead of `home_edge`.
- `MarcelProjector` adds `proj_reliability` and `MarcelProjector.for_pitchers`; `EmpiricalBayesShrinker` accepts an explicit `prior`.
- `bsr`, `speed_score`, `qera`, `der`, the rule-based `MarkovChainModel.fit`, `MonteCarloSimulator` and `extended_pythagorean_home_win_prob` are `experimental` (warn on use) until a published value is reproduced. `pu_pct` and `xbt_pct` are `matches`.

### Added
- `MarkovWinExpectancy`: Tango's recursive win expectancy from observed transitions.
- Golden tests against Savant (popups, barrels), Baseball-Reference (XBT%, Runs Created), FanGraphs (SIERA, FIP-, xFIP-, position-player WAR), Tango's published 2004 Marcel files and Robinson's empirical Bayes estimates.

## [1.0.3] - 2026-10-21

### Added
- 2026 seasonal constants (wOBA weights, cFIP, league run environment, AL/NL splits, wSB, kwERA constant, pitcher-WAR totals). The Guts! weights equal baseballr 2.0.0 `fg_guts()` and a second scraped copy of Guts!; the golden snapshots now cover 1990-2026.
- `docs/VERIFICATION.md` lists the outside data sources surveyed (baseballr, SportsDataverse, sportsdataverse-py) and what each can and cannot confirm; a Retrosheet 2016 RE24 matrix agrees with SportsDataverse's within 0.043 runs.

## [1.0.2] - 2026-10-21

### Changed
- `era_plus` uses the pitcher's own league ERA (`SeasonContext.league`) and now reproduces Baseball-Reference's 291 / 188 / 174 with its pitching park factors; status `matches` (ADR-0063).

### Added
- Second strike-zone sample (Gerrit Cole 2023) confirms the geometric zone: every rate within 0.08 percentage points of FanGraphs (`tests/test_golden_strike_zone_second_sample.py`).
- Opt-in `tests/test_retrosheet_2016_linear_weights.py`: `LinearWeightsEstimator` is within 0.001 to 0.031 of the Guts! 2016 weights.

## [1.0.1] - 2026-10-21

### Added
- `ReferenceStatus.EXPERIMENTAL`: `siera`, `rc27`, `xfip_minus` and `WinProbabilityModel` warn every time they are used (ADR-0061).
- `docs/VERIFICATION.md`: what is confirmed, the measured gap of every approximate item, and the research still to do.
- Baseball-Reference OPS+ check for four seasons (`tests/golden/ops_plus.yaml`); a bound test so documented divergences cannot grow.

### Changed
- Z-Swing%, Z-Contact%, Zone% and the other Statcast zone rates use the geometric strike zone when pitch geometry is present; Z-Swing% and Z-Contact% now equal FanGraphs exactly (ADR-0062).
- Whiff% counts foul tips as whiffs and bunt attempts as swings, as Savant does; it now equals Savant's published values (ADR-0062).
- `bsr` takes `ubr` and `wgdp` as input columns (FanGraphs: BsR = wSB + UBR + wGDP).
- `MarkovChainModel.fit_transitions` is `matches` after its Retrosheet 2016 check was run and passed.

### Removed
- `total_break`, `whiff_per_100`, `two_strike_chase_pct` and `wgdp` (no published method or constants), and the `lg_gidp_rate` / `r_gidp` context fields.

## [1.0.0] - 2026-10-21

### Changed
- Polars evaluation builds one lazy plan: 30 metrics on a 120,000-row, 98-column frame take 0.44 s instead of 8.7 s (ADR-0057).
- Backend matrix test: every registered metric, the expectancy models, shrinkage, projection and rolling agree across Polars, LazyFrame, pandas, PyArrow and DuckDB; DuckDB input is now evaluated on Polars, so 141 metrics take 0.5 s instead of minutes (ADR-0056).
- Season detection runs on every backend (DuckDB crashed), `translate_ids` preserves the caller's frame and matches ids exactly, the register records its commit and fetch date (`release` is replaced by `fetched_on` and `commit`), fits validate input (ADR-0055).
- Season constants follow the data: `season` defaults to `None`, a single-season frame uses its own season, a frame
  that contradicts the context raises, and the 2024 fallback warns (ADR-0051).
- Plate-discipline rates follow their published definitions (ADR-0050).
- Count run values follow Walsh; RE288 is fitted, not defaulted (ADR-0049).
- The Empirical Bayes prior is fitted by maximum likelihood (ADR-0048).

### Removed
- Multi-source name register (ADR-0058, withdrawn).
- Models and metrics with no public method: Stuff+, expected outcomes, catcher framing, OAA, xERA (ADR-0047).

### Added
- Outside tie-outs against baseballr 2.0.0: constants, wOBA and FIP (ADR-0059).
- The default Chadwick Register updates itself: `load_register()` downloads it when missing and re-downloads it when upstream has a newer commit (checked at most once a day, offline-safe, switch off with `SABERMETRICSPY_AUTO_UPDATE=0`); `update_register()` does the same on request; downloads are atomic.
- `sabermetricspy.ids`: Chadwick Register player-id crosswalk (`translate_ids`, `find_players`, `player_id`, `load_register`, `download_register`, `update_register`), validated against Savant, Baseball-Reference and FanGraphs pages and the Retrosheet 2016 file (ADR-0054).
- `MarkovChainModel.fit_transitions` and `state_distribution`: the chain fitted from play-by-play, matching the printed values in Analyzing Baseball Data with R (ADR-0053).
- `WinExpectancyMatrix`: win expectancy fitted from play-by-play, checked against Tango's table (ADR-0052).
- LICENSE (Apache-2.0), NOTICE, CITATION.cff, `docs/CREDITS.md`, and a CI workflow.
