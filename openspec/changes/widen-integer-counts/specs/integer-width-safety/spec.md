## ADDED Requirements

### Requirement: Results independent of integer width
The library SHALL give the same metric value for count columns of any signed or unsigned integer type.

#### Scenario: Narrow team totals
- **WHEN** season counts are stored as 16-bit integers
- **THEN** the metric equals the value computed from 64-bit counts

#### Scenario: Negative differences from unsigned counts
- **WHEN** a metric subtracts a larger unsigned count from a smaller one
- **THEN** the result is negative and does not wrap

#### Scenario: Columns that are not counts
- **WHEN** a frame holds narrow integer identifiers or seasons
- **THEN** their types are unchanged
