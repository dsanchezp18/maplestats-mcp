### Added

- Maple Test v4 has a hard held-out test set: 25 questions (H-01 to H-25) written and keyed
  on 2026-12-01 from the publishers' own APIs (`build_key_v4_hard.py`, with `--check`),
  before any server or chat app answered them. They ask for what the publishers hold but no
  release prints (regional and city cells, data vintages, quality flags, metadata, nearby
  refusals), so a web-search agent can no longer match an agent with data access. The fresh
  set (N-01 to N-25) moved to dev, and the five replacements it owed are in the new set.

### Fixed

- Maple Test grader: a comparison's call is checked on the JSON path too (it read only
  `answer_pattern`, not `answer_regex`); a refusal key can require its own reason
  (`absent_only`) and name the nearby figure given as the answer (`wrong`); a flag key can
  make the figure without its flag partial (`figure_alone`).
