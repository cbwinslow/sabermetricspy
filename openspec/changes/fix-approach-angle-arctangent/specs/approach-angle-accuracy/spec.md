## ADDED Requirements

### Requirement: Approach angles are accurate at any angle
The Statcast preset SHALL give VAA and HAA within 0.0001 degrees of the exact arctangent for any solvable trajectory.

#### Scenario: Steep pitch
- **WHEN** a trajectory arrives far outside the ordinary range
- **THEN** the angle equals the exact value and its size is below 90 degrees

### Requirement: Unsolvable trajectories are not counted
The preset SHALL give a zero sum and zero count for a row whose flight to the plate cannot be solved.

#### Scenario: Zero acceleration toward the plate
- **WHEN** `ay` is zero
- **THEN** the row adds nothing to the sum or the count
