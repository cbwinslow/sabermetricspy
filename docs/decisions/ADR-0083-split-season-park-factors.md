# ADR-0083: Split-Season Park Factors

Status: Accepted (owner approved the mlbpy spec EXP-111, 2026-12-03)

## Context
The library had the raw, composite and regressed factor formulas but left building home and road splits to the caller. mlbpy needs factors from game rows, for any statistic, that never use the season they are applied to.

## Decision
Add `park_split_factors` (one row per team-season; the park is where the team played most home games; road games are visits to the opponent's own park; counts summed before dividing; the article's raw factor), `lagged_park_factors` (weighted average of earlier seasons only, weights times home games) and `shrink_to_neutral` (n / (n + M), M supplied by the caller).

## Alternatives
- A five-season centred window as in the article, not chosen now because a centred window uses later seasons and cannot serve a forecast; revisit for a descriptive park table.
- A built-in shrinkage constant, not chosen now because no published value exists for n / (n + M); the caller chooses it from earlier data.
- A schedule-adjusted or regression park model, not chosen now because the home and road ratio is the published baseline to beat first.

## Consequences
Three new functions in `value.park`, one methodology entry, one benchmark. The primary-park rule is wrong for a team that splits a season about evenly between two parks.
