# elo-rating Specification

## Purpose
TBD - created by archiving change add-elo-rating. Update Purpose after archive.

## Requirements

### Requirement: Elo expected score and update
The library SHALL provide the logistic Elo expected score (base 10, scale 400) and the linear update with a caller-supplied K.

#### Scenario: Worked example
- **WHEN** a player rated 1613 plays five opponents with K = 32 and scores 2.5
- **THEN** the expected total is 2.88 and the new rating 1601 within the printed rounding

### Requirement: No result is used before it is known
The chronological run SHALL predict each game from results applied before its prediction time only.

#### Scenario: Later results change
- **WHEN** results from one game onward are altered
- **THEN** predictions up to and including that game are unchanged
