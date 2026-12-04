# ADR-0084: Fitting the Pythagorean Exponent

Status: Accepted (owner approved the mlbpy spec EXP-304, 2026-12-03)

## Context
The library had the 1.83 Pythagorean and Pythagenpat with a caller-supplied exponent, but no way to fit either from past seasons. mlbpy EXP-304 needs a fit on earlier seasons only.

## Decision
Add `value.pythag.fit_pythag_exponent`: least squares on winning percentage over a grid, for the Pythagenpat power or a single fixed exponent. The caller chooses the seasons.

## Alternatives
- A continuous optimiser, not chosen now because a grid to 0.001 is deterministic and well inside the sampling error.
- Weighting seasons by games, not chosen now because the published fits treat a team season as one observation.
- A built-in refitted constant, not chosen now because the library ships no fitted constants.

## Consequences
One function, one result type, one methodology entry and one benchmark.
