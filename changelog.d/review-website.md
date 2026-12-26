### Changed

- Payroll page: the Alberta figures say how many people listed have a base salary under
  $100,000. Alberta also lists people who signed a severance, who pull the mean and median down.
- `docker-compose.yml` reads an optional `.env` file, so every setting in the documented table
  works in Docker. Most were ignored without a word.

### Fixed

- `salary_summarize`: `threshold` is null for a year Alberta states none for. A 2020 summary
  gave the 2025 threshold.
- Payroll page: the Ontario and Alberta figures cite their price index, and British Columbia's
  rows no longer show under another province while a search runs.
- Pulse page: the day of the last policy rate change is labelled as the day it took effect.
- Website, README and skill: the exceptions to "an error, not a substitute value", the token of
  the HTTP server command, the four tools `MAPLE_QUERY_SERIES` hides, and the option names on
  the Stata page (`frequency`, not `freq:uency`).
