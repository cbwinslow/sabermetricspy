## ADDED Requirements

### Requirement: Home and road splits
The library SHALL build, per team-season, home totals at the team's primary park and road totals at opponents' primary parks, and the raw factor from the two rates.

#### Scenario: Game at another site
- **WHEN** a game is played outside the home team's primary park
- **THEN** it enters neither the home nor the road totals

#### Scenario: Zero denominator
- **WHEN** a denominator is zero
- **THEN** the factor is null

### Requirement: Earlier seasons only
The library SHALL average a park's factors using only seasons before the one the average is for.

#### Scenario: Changed season
- **WHEN** a season's data change
- **THEN** the average for that season does not
