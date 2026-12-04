# ADR-0086: Integer Counts Are Widened Before Arithmetic

Status: Accepted (owner asked for the fix, 2026-12-04)

## Context
Narwhals expressions compute in the input type. Lahman stores counts as 16-bit, so products such as (H + BB) * TB overflowed, and unsigned differences such as runs scored minus allowed wrapped. Nothing raised. Of 141 metrics, 16 changed their answer for some integer type. Sums made by grouping or rolling windows were already safe.

## Decision
`normalize_columns` casts every integer column named in `schema.COUNT_COLUMNS` (the `Stat` names plus a few metric inputs outside it) to signed 64-bit, before it derives columns. A test requires every declared metric input to be in that set and compares every metric across integer types.

## Alternatives
- Casting inside each metric formula, not chosen because a new metric could forget it.
- Widening every integer column, not chosen because it would change the types of identifiers and seasons that callers join on.
- Restoring the caller's types on the result, not chosen as extra work for no safety.

## Consequences
Count columns in returned frames are 64-bit. A caller who uses a metric builder directly, without `calculate` or `normalize_columns`, is not covered. Source presets run before this step and only add counts at row level.
