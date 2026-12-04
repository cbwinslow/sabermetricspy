## ADDED Requirements

### Requirement: Paired cluster resampling
The library SHALL report `loss(a) - loss(b)` for two forecasts of the same rows with a percentile interval from resampling whole clusters with replacement under a caller-supplied seed.

#### Scenario: Outside tool
- **WHEN** the same cluster indices are resampled by `scipy.stats.bootstrap` with the same seed
- **THEN** every resampled difference and the interval agree to 1e-12

#### Scenario: Same forecast
- **WHEN** both forecast columns are the same
- **THEN** every resampled difference is zero

### Requirement: Invalid input is rejected
The library SHALL raise `ValueError` for null values, fewer than two clusters or a cluster with no weight.

#### Scenario: One cluster
- **WHEN** every row has the same cluster id
- **THEN** a `ValueError` is raised
