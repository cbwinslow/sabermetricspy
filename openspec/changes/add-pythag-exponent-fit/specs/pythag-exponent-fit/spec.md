## ADDED Requirements

### Requirement: Least-squares exponent
The library SHALL return the grid value that minimises the squared error of winning percentage, for the Pythagenpat power or a fixed exponent.

#### Scenario: Data made from an exponent
- **WHEN** winning percentages are computed exactly from an exponent on the grid
- **THEN** that exponent is returned with zero error

#### Scenario: Best value on an edge
- **WHEN** the best value is at an end of the grid
- **THEN** the grid is widened before an answer is returned

#### Scenario: Invalid rows
- **WHEN** runs or games are not positive, or a value is missing
- **THEN** a ValueError is raised
