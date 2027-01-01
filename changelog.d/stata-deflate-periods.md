### Fixed

- Stata 0.6.11: `maplestats deflate` uses the average CPI of the whole period each value
  covers (half-years are now `%th`; series published every few years are yearly), including
  series of different frequencies loaded together, instead of one month's index.
- Stata: `maplestats deflate` refuses values in constant or chained dollars, percentages,
  indexes and counts, keeps "millions" in labels, and repeats the warning for fiscal and
  academic years.
- Stata: `maplestats get` keeps a result's unit, year, frequency and notes, as dataset notes.
