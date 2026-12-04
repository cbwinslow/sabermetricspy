# Proposal: Fit the Pythagorean exponent

## Why
mlbpy EXP-304 compares a fitted exponent with the fixed 1.83; the library could apply an exponent but not fit one.

## What Changes
1. `fit_pythag_exponent` and `PythagFit` in `sabermetricspy.value.pythag`.
2. Recovery, hand-value, backend and input tests; one benchmark; methodology entry; ADR-0084.

## Capabilities
### New Capabilities
- `pythag-exponent-fit`: least-squares exponent from past team seasons.

## Impact
Additive; no breaking change.
