# Tasks: Open-data seasonal constants builder

- [x] Spec, proposal and ADR-0088 <!-- id: 1 -->
- [x] `build.sources` (download from the mirror, game-log parser, event parser adapter) <!-- id: 2 -->
- [x] `build.season` (run values, weights, league constants) and `build.park` <!-- id: 3 -->
- [x] `build_constants` driver, cache files, CLI `constants build`, loader precedence <!-- id: 4 -->
- [x] Offline tests (hand arithmetic, fake download and parse, CLI, quickstart) <!-- id: 5 -->
- [x] Opt-in real-data test against published 2016 values; CI step <!-- id: 6 -->
- [x] Measure the gaps (2014-2018, 2022-2026) and record them in ADR-0088 and docs/VERIFICATION.md <!-- id: 7 -->
- [x] README quickstart, docs/CONSTANTS.md, CHANGELOG, NOTICE, DECISIONS.md <!-- id: 8 -->
- [ ] CI green on the pull request, owner review, merge, then tag and release (PyPI trusted publishing) <!-- id: 9 -->
