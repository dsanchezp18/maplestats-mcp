### Added

- Stata client 0.3.0: `maplestats vector unrate=v2062815, from(2020m1)` and
  `maplestats boc usd=FXUSDCAD, last(24)` load Statistics Canada and Bank of Canada
  series as time series: one variable per series, a variable `date`, `tsset` done.
  `merge` adds series to the observations in memory by date, for a time series or a
  panel; `merge(type vars)`, `append` and `frame()` put rows elsewhere.
- Stata client: dates load as Stata dates, and StatCan series keep their main variables
  with titles and units as labels. `get` can reshape (`wide`), `tsset` and keep results in
  a `cache()` folder for runs without the server. New: `maplestats cite` (text or
  BibTeX), messages and help in French, and a dialog box (`db maplestats`).

### Fixed

- Stata client: `get` could load the wrong rows with no error: the published levels
  instead of the values computed for `transform` or `frequency`, the refused series or
  a table's dimensions instead of the data, the series' details instead of an SQL
  result, or JSON text when the first series had no observations. A query with no rows
  stops with "no observations" and keeps the data in memory.
