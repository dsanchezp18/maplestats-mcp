### Added

- `/stats` now says how results are read. `detail_mode` counts each call by the format it
  asked for (`brief` or `full`, call_tool's `detail` argument, or `direct`, a tool called by
  its own name, which answers in full), by tool and by kind of client. It also gives
  the size of results in five ranges of estimated tokens per mode (under 1k, 1k to 5k, 5k
  to 20k, 20k to 50k, 50k or more), the estimated tokens delivered per day, which tools had a
  result cut by the 200,000-byte response budget, and for each tool the share of its
  `call_tool` calls that asked for `full` (a tool whose callers mostly ask for full is a tool
  whose brief result falls short; reported from five calls up). Counts only: no arguments,
  text, result content, address or session identifier is kept, and nothing links one call to
  another. Added 2026-12-14, to see whether models choose the brief format sensibly.

### Changed

- `/stats` `result_size` (calls, mean and largest result per tool) is now saved with the call
  counts and survives a restart; before it covered only the calls since the last restart,
  which left a few hundred results after a deploy. The counts for this section start at the
  deploy that adds them, and a few minutes of them can be lost while an old and a new revision
  save into the same file during a rollout.
