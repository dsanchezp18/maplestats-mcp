### Added

- Stata 0.6.19: `date()`, `year()`, `month()` and `qtr()` choose periods in `maplestats table`,
  `vector`, `boc`, `series` and `download`, beside `from()`, `to()` and `latest()`.
  `year(2020/2024) month(11)` keeps five Novembers.

### Fixed

- Stata: `append` to a dataset with one variable per series no longer prints "variable value not
  found".
