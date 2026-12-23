### Added

- Stata client 0.3.0: `maplestats vector unrate=v2062815, from(2020m1)` names a series'
  variable and chooses its periods; `last()`, `from()` and `to()` work the same way for
  `vector` and `boc`. `merge` without a varlist adds the new series to the observations in
  memory by date, for a time series or a panel.

### Changed

- Stata client: `maplestats vector` and `maplestats boc` load one variable per series, call
  the time variable `date` and declare it with `tsset`. `long` gives one row per series and
  period.
- Stata client: a result the server cut is announced in red.

### Fixed

- Stata client: a query (`wds_query_series`) that returns fewer rows than the series it
  read loads its rows; it loaded the list of series. A query with no rows stops with "no
  observations" and keeps the data in memory.
