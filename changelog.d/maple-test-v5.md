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
