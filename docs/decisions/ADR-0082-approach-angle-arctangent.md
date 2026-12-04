# ADR-0082: Approach-angle arctangent

Status: Accepted (owner asked for the fix, 2026-12-03)

## Context
The Statcast preset computed VAA and HAA with a fifth-order Taylor series of the arctangent applied to the raw ratio. The series is only good near zero: a -69 degree row came out as -1,240 degrees, which corrupts any sum or mean that includes it. A row whose flight could not be solved was still counted.

## Decision
Apply `arctan(u) = 2 arctan(u / (1 + sqrt(1 + u^2)))` four times, then the same series, and multiply by 16. This uses only narwhals arithmetic, so it runs on every backend, and the error is below 0.00002 degrees for any `u`. Each halving is a separate column. Count a row only when all vectors are present, `ay` is not zero and the radicand is positive.

## Alternatives
- A native arctangent, not chosen now because narwhals exposes none and a per-backend branch would break the single-expression rule; revisit when narwhals adds one.
- Filtering to VAA between -15 and 0, not chosen now because the library should not drop measurements the caller did not ask it to; revisit if a data-quality flag is added.
- One nested expression, not chosen now because it repeats the input 81 times; revisit if a backend cannot add temporary columns.

## Consequences
Angles on ordinary pitches change by less than the old stated tolerance (0.001 degrees). Steep rows and unsolvable rows change.
