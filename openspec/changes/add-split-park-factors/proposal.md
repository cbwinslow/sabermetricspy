# Proposal: Add split-season park factors

## Why
mlbpy EXP-111 needs park factors built from game rows that use only earlier seasons; `value.park` had only the formulas.

## What Changes
1. `park_split_factors`, `lagged_park_factors`, `shrink_to_neutral` in `sabermetricspy.value.park`.
2. Hand-arithmetic, no-leak, backend and input tests; one benchmark; methodology entry; ADR-0083.

## Capabilities
### New Capabilities
- `split-park-factors`: home and road splits, raw factors and an earlier-seasons average.

## Impact
Additive; no breaking change.
