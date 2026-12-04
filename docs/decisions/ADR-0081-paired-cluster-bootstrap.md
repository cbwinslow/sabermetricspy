# ADR-0081: Paired Cluster Bootstrap

Status: Accepted (owner asked for it from mlbpy, 2026-12-03)

## Context
mlbpy judges a model by its loss minus a baseline's loss, with rows of one player or one game date resampled together. The library had no such tool.

## Decision
Add `evaluation.paired_cluster_bootstrap`: sum loss and weight within each cluster once, then resample cluster counts. The difference is `loss(a) - loss(b)`, as in `diebold_mariano_test`. The interval is the percentile interval, and the resampled differences are returned so a caller can pool them or derive a standard error multiple. The resampling loop is over resamples, not rows.

## Alternatives
- `scipy.stats.bootstrap` over cluster indices, not chosen now because it re-collects rows on every resample; it is the outside check in the tests; revisit if it can take pre-summed clusters for rmse with the same speed.
- BCa or wild cluster intervals, not chosen now because no caller needs them; revisit when a comparison has few clusters.
- A caller-supplied loss function, not chosen now because four losses cover the callers and a function cannot be pre-summed in general; revisit with a loss that is not a weighted mean.
- A minimum detectable effect field, not chosen now because the multiple depends on the study's test size and power; revisit if several studies repeat it.

## Consequences
Two new names in `evaluation`, one methodology entry, one benchmark. With few clusters the percentile interval is too narrow.
