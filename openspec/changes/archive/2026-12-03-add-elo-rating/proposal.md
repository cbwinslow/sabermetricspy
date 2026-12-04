# Proposal: Add the Elo rating

## Why
mlbpy experiment EXP-501 needs a leak-free game-winner baseline. The library has Glicko-2 but not Elo, the standard reference point.

## What Changes
1. `sabermetricspy.models.elo`: `elo_expected_score`, `elo_update`, `elo_game_ratings`, `EloGameRatings`, `ELO_SCALE`.
2. Golden test from a printed worked example, property and leakage tests, one benchmark, methodology entry, ADR-0080.
3. No margin-of-victory formula: no outside value was found to test one, so the caller may pass its own weight.

## Capabilities
### New Capabilities
- `elo-rating`: logistic Elo update and a chronological run over games.

## Impact
Additive; no breaking change.
