## ADDED Requirements

### Requirement: Open data only
The builder SHALL read only Retrosheet event files and game logs (Chadwick Baseball Bureau mirror) and SHALL NOT read, fetch or ship any FanGraphs value. It SHALL NOT bundle Retrosheet, Lahman or any other third-party data in the package. Every file it writes SHALL carry the Retrosheet notice in its header, and the command SHALL print the notice.

#### Scenario: Wheel contents
- **WHEN** the package is built
- **THEN** it holds no table of seasonal constants and no Retrosheet file

#### Scenario: Output header
- **WHEN** `woba_constants.yaml` is written
- **THEN** its first lines name Retrosheet as the source and carry the notice that the data was obtained free of charge from, and is copyrighted by, Retrosheet

### Requirement: One command to working constants
`sabermetrics constants build` SHALL download the chosen seasons (default: the latest five published), compute them, and write `woba_constants.yaml`, `park_factors.yaml`, `park_fip.yaml` and `league_war.yaml` to the cache directory that `constants_dir()` reads, so that `calculate` for wOBA and wRC+ works with no other setup.

#### Scenario: Quickstart
- **WHEN** the command has built a season and `calculate` is called with `Metric.WOBA` and `Metric.WRC_PLUS` for that season
- **THEN** both metrics return values and no `ConstantsNotFoundError` is raised

#### Scenario: Rerun
- **WHEN** the command is run again for seasons it has built
- **THEN** it downloads nothing for them and says they were kept, unless `--rebuild` is given

#### Scenario: Season not published
- **WHEN** a requested season has no files on the mirror
- **THEN** it is reported as not published and the other seasons are still built

#### Scenario: Season before 1990
- **WHEN** a season before 1990 is requested
- **THEN** the command fails with a message that earlier seasons are not supported

### Requirement: wOBA weights from run expectancy
For each season the builder SHALL fit the 24-state run expectancy table (`RunExpectancyMatrix`) on that season's own events, compute each event's run value as runs on the event plus run expectancy after minus before, and fit the weights and scale with `LinearWeightsEstimator` on the plate appearances in wOBA's denominator (no intentional walks, catcher interference or sacrifice hits). League wOBA SHALL equal league on-base percentage computed with unintentional walks.

#### Scenario: Run values telescope
- **WHEN** run values are added to a season of events
- **THEN** within each half-inning they sum to the runs scored in it minus the run expectancy of its first state

#### Scenario: Hand-worked table
- **WHEN** the events are a small table whose run expectancy can be worked by hand
- **THEN** the weights and scale equal the hand values

### Requirement: League constants from counts
League runs per PA, OBP, SLG, strikeout and walk rates, ERA, the FIP constant, the kwERA constant, runs per win (9 x R/IP x 1.5 + 3), the caught-stealing run value (-(2 x runs per out + 0.075)), stolen-base runs per opportunity and non-pitcher wRC per PA SHALL be computed from summed counts, never by averaging ratios. Innings SHALL be counted as outs. League and per-league (AL, NL) values SHALL be built where the schema has a field for them.

#### Scenario: FIP constant
- **WHEN** a season's league ERA and FIP components are known
- **THEN** the constant equals league ERA minus (13 HR + 3 (BB + HBP) - 2 SO) / IP

### Requirement: Park factors from home and road games
Park factors SHALL be built from game logs: raw factor `H*T / ((T-1)*R + H)` from home and road rates (`park_split_factors`), the composite `(raw + 1) / 2`, a games-weighted average over up to five seasons centred on the season (the same team in the same park), and the regression of FanGraphs Library "5 Year Regressed Park Factors" (`regress_park_factor`). Runs, home-run and FIP factors SHALL be built; the one-season runs factor SHALL be the composite of the season alone.

#### Scenario: Neutral league
- **WHEN** every team's home and road rates are equal
- **THEN** every factor is 100

### Requirement: Checks that stop a bad build
The builder SHALL raise `BuildError` when a game in the game log has no events, when an event file names a team that is not in the game log, or when the runs in the event files differ from the runs in the game log by more than 0.1%. It SHALL NOT skip a malformed game-log row.

#### Scenario: Missing games
- **WHEN** the events lack a game that the game log lists
- **THEN** the build fails and names how many games and an example

### Requirement: Batted-ball constants only with coverage
HR per fly ball (and league xFIP) SHALL be written for a season only when at least 95% of balls in play carry a batted-ball type; otherwise the field is null and the build says so.

#### Scenario: Low coverage
- **WHEN** fewer than 95% of balls in play have a type
- **THEN** `lg_hr_per_fb` and `lg_xfip` are null for that season and the report carries a note

### Requirement: What stays unsupported is stated
The builder SHALL NOT write the SIERA constant (`siera_constant` stays null), `pitcher_war.yaml`, or any value for a season before 1990, and `docs/CONSTANTS.md` SHALL say so with the reason.

#### Scenario: SIERA
- **WHEN** SIERA is requested after a build
- **THEN** it returns null or raises the existing missing-constant error, never a borrowed value

### Requirement: Published values only in tests
Values published by others (FanGraphs and Lahman) SHALL appear only in tests and in `docs/VERIFICATION.md`, as outside numbers the build is compared with. The measured gap and the tolerance SHALL be stated next to each comparison.

#### Scenario: Comparison
- **WHEN** the opt-in test builds 2016 from the real data
- **THEN** each constant is within its stated tolerance of the published value
