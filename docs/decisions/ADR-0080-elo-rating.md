# ADR-0080: Elo Rating

Status: Accepted (adopted while running mlbpy EXP-501; owner to confirm)

## Context
mlbpy needs a game-winner baseline. Elo is the standard rating and was not in the library.

## Decision
Add `sabermetricspy.models.elo`: the logistic expected score and update (Elo 1978/1986), and `elo_game_ratings`, which takes separate prediction and result times so a suspended game updates only when it finished. Home advantage and the between-season pull are optional extensions, off by default; `k` is required. The run is a plain loop over games because each rating depends on the previous one (the no-per-row-loop rule concerns metric expressions). Reproduces a printed five-game example (secondary source, `tests/golden/elo.yaml`).

## Alternatives
- A margin-of-victory multiplier in the library, not chosen now because no printed value was found to test it against; callers pass `update_weight`; revisit with a source that prints a worked value.
- A third-party Elo package, not chosen now because the needed leakage control and season pull are a few lines; revisit if we need many rating systems.
- A dataframe estimator, not chosen now because one caller exists; revisit with a second.

## Consequences
Five new public names, one methodology entry, one benchmark. The outside evidence is a worked example in chess; no outside baseball value was checked.
