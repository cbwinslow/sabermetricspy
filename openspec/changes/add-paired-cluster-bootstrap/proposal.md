# Proposal: Add a paired cluster bootstrap

## Why
mlbpy compares forecasts by resampling whole players or game dates (EXP-123, 140, 141, 201, 202, 209) and repeats that code in several places; its game and market specs need it too. `bootstrap_interval` resamples one array of independent values and cannot do this.

## What Changes
1. `sabermetricspy.evaluation.paired_cluster_bootstrap` and `PairedBootstrapResult` (losses: mse, rmse, mae, log_loss).
2. Tests against `scipy.stats.bootstrap`, property, backend and input tests; one benchmark; methodology entry; ADR-0081.

## Capabilities
### New Capabilities
- `paired-cluster-bootstrap`: loss difference between two forecasts with a clustered interval.

## Impact
Additive; no breaking change.
