### Added

- Maple Test v5 (`maple_test_v5.json`, `build_key_v5.py`): the owner's review of v4's dev
  questions on 2026-12-05. 92 questions are kept, 3 have their grading fixed, 20 are
  rewritten to be harder (V-01 to V-20) and 47 are dropped, for 115 questions. The 25 hard
  questions stay the test set. `build_key_v5_rewrites.py` fetches the rewrites' answers live
  from the publishers, in an open part and a StatCan part, each with `--check`.

### Fixed

- Maple Test grader: a key's own `decline_pattern` now counts as no answer even when a
  neighbouring figure matches (C-14, X-15). An alternative answer can set its own
  `tolerances` and `exact` flag, so a rounded figure that also rounds another series no
  longer earns credit. M-15 recognizes more ways of flagging a mixed census and survey
  calculation.
- Maple Test grader: a figure question answered with at least half its figures in the JSON
  block and the rest declined there (`abstain: true`) is partial, not hallucinated (V-08,
  V-18). A declined comparison stays as it was. The v5 report's heading now names v5.
- Maple Test grader: an answer with no recorded duration (a browser-timed chat app) is left
  out of the seconds-per-answer mean instead of stopping the grading.
- Maple Test grader: a French decimal comma ("6,2 %", "1 234,5") is read as one number, not
  two. No saved answer of any version reads differently.
