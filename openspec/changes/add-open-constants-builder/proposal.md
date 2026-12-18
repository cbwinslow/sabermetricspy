# Proposal: Open-data seasonal constants builder

## Why
ADR-0066 (accepted) decided that sabermetricspy must not ship or redistribute FanGraphs numbers, and ADR-0069 added `sabermetrics constants update`, which downloads FanGraphs tables to the user's machine. That works for personal use, but it keeps the package tied to FanGraphs' terms. The owner wants the package to be useful to non-commercial users and to keep the option of a paid product. wOBA, wRC+ and FIP therefore need constants that the library computes itself from open data.

## What Changes
1. New package `sabermetricspy.constants_build`: `build_constants`, `BuildReport`, `BuildError`, `summarize_season`, `park_table`. It computes, per season from 1990, the wOBA weights and scale, league wOBA, league runs per PA, runs per win, the FIP, kwERA and stolen-base constants, league ERA and FIP, non-pitcher wRC per PA, league rates, HR per fly ball, and park factors (runs, home runs, FIP).
2. New command `sabermetrics constants build` that downloads Retrosheet data from the Chadwick Bureau mirror, builds the seasons, and writes the cache files the library already reads (`woba_constants.yaml`, `park_factors.yaml`, `park_fip.yaml`, `league_war.yaml`).
3. The constants loader reads `woba_constants.yaml` (precedence: `woba_fangraphs.yaml`, then `woba_constants.yaml`, then `guts.csv`).
4. Tests: offline tests with hand arithmetic and a fake download/parse; an opt-in test that builds 2016 from the real data and compares with published values (values live in the test only).
5. Docs: `docs/CONSTANTS.md`, README quickstart, `docs/VERIFICATION.md`, CHANGELOG, ADR-0088.

## Capabilities
### New Capabilities
- `open-constants-builder`: seasonal constants computed from Retrosheet, with no FanGraphs value shipped or fetched.

### Modified Capabilities
- `sabermetrics-engine`: the constants loader has one more file name in its precedence list.

## Impact
Additive. `sabermetrics constants update` is unchanged. The `retrosheet` extra (retrosheetpy, GPL-3.0-or-later) is needed to read event files; it is imported only inside `build.sources.parse_events`. Nothing from Retrosheet, Lahman or FanGraphs is bundled in the wheel.
