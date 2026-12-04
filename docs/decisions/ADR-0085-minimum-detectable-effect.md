# ADR-0085: Minimum detectable effect

Status: Accepted (owner asked for it, 2026-12-03)

## Context
A comparison whose interval covers zero can mean "no gain" or "too little data to tell". mlbpy reports the smallest detectable gain beside each interval and defines the multiple in two places.

## Decision
Add `PairedBootstrapResult.minimum_detectable_effect(alpha=0.05, power=0.8)`, returning `(z(1 - alpha/2) + z(power)) * std_err` (Bloom 1995). Both settings are inputs. A method, not a stored field, so the settings are chosen when it is read.

## Alternatives
- A stored field at fixed settings, not chosen now because studies may choose other settings; revisit if every caller uses the defaults.
- The rounded multiple 2.8, not chosen now because the quantiles give 2.8016 and follow the inputs; callers that recorded 2.8 differ by 0.06 percent.
- A one-sided version, not chosen now because the interval reported here is two-sided; revisit if a study tests one direction.
- A simulation-based power calculation, not chosen now because it needs an assumed effect model; revisit with few clusters.

## Consequences
One method. The value rests on a normal approximation and on the bootstrap standard error, so it is rough with few clusters.
