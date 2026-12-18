# Contributing to sabermetricspy

Thank you for helping. Small, clear changes are the easiest to review.

## Set up

```text
git clone https://github.com/cbwinslow/sabermetricspy
cd sabermetricspy
uv sync --all-extras
uv run pytest
```

Before you open a pull request, run the same checks as CI:

```text
uv run ruff check .
uv run ruff format --check .
uv run pyright
uv run pytest
```

## Rules for a new metric

1. Cite the published source. Add it to `docs/METHODOLOGY.md` and `docs/CREDITS.md`.
2. Write the formula once as a vectorized column expression. Do not use per-row Python loops.
3. Compute ratios from summed counts. Never average ratios.
4. Add a test against a published value (see `tests/golden/`), or mark the metric `experimental`.
5. Note the change in `CHANGELOG.md`. Record a design decision as an ADR in `docs/decisions/`.

## Data and licences

Do not add third-party data (FanGraphs, MLB, Baseball-Reference tables) to this repository. Tests must use
made-up numbers, or data you made yourself. This keeps the Apache-2.0 licence clean. See `docs/CONSTANTS.md`.

## Conduct

Be kind and be specific. Disagree about code, not about people.
