# ADR-0087: Copula dependence between two yes/no events

Status: Accepted (mlbpy EXP-407 needs it, 2026-12-17)

## Context
Lines in one game are not independent (a high-scoring game lifts home run and total lines together). A joint probability needs the two chances plus one dependence number. No copula code existed here (searched 2026-12-17).

## Decision
Add `sabermetricspy.models.copula`: `bivariate_normal_cdf` (Gauss-Legendre integral over the correlation, 48 nodes), `joint_probability` and `cell_probabilities` for a Gaussian or Clayton copula, and `fit_dependence`, which sets the parameter so the expected number of "both" equals the observed number (the tetrachoric correlation for the Gaussian family; Pearson 1900, Nelsen 2006). Joint values are kept inside the Frechet bounds. Fits at the bound return the parameter edge rather than failing.

## Alternatives
- `scipy.stats.multivariate_normal.cdf`, not chosen now because it is called one point at a time and is far too slow for hundreds of thousands of pairs; kept as the test reference.
- Maximum likelihood on the four-cell outcome, not chosen now because moment matching on "both" is the tetrachoric definition and needs no optimizer on the cells; revisit if marginals are poor.
- Other families (Frank, Gumbel), not chosen now because the first study needs one symmetric and one lower-tail family; revisit if Clayton and Gaussian disagree.

## Consequences
Two functions' accuracy rests on the quadrature (checked against scipy to 1e-6 for |rho| up to 0.95; above that, error grows). A single parameter per pair type cannot express changes with the line or the inning.
