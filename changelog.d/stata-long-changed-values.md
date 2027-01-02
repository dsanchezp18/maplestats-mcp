### Fixed

- Stata 0.6.17: `append` says when the values of `long` data changed in memory since they were
  loaded, as it does for one variable per series. `maplestats table, merge` without `long` warns
  that every row gets one place's values when a variable with another name holds the place.
