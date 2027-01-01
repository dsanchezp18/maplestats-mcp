### Fixed

- `calc_deflate`: a single value of a monthly Bank of Canada series without a stated unit, such as
  `M.BCPI`, was deflated by the index of its whole year. The Bank's own frequency is read now, and
  `boc_get_observations` gives it in `frequency` when the series' metadata has none. It also warns
  of chained Fisher volume and price indexes that have the unit "Dollars" (20-10-0005).
- Stata 0.6.14: `maplestats deflate` divides each value of a yearly or quarterly Bank of Canada
  series by the index of its whole period when a monthly series is loaded beside it, or when it
  has a single value. It used the index of the first month.
- Stata: `append` no longer leaves out new values when the variable in memory changed since
  `maplestats` loaded it, as after Stata's own `append`: it may hold another series. It adds
  them and says how many have a period already in memory.
- R client: `maple_deflate()` divides the values of an "occasional" table, such as quarterly
  population (17-10-0009), by the index of the whole period, not of one month, and warns of a
  Fisher chained price index in dollars.
- Constant dollars, in `calc_deflate`, Stata and R: the same series gets the same warning in all
  three. A volume index is real, the commodity price index (`M.BCPI`) is an index, "at 2017 prices"
  is real in any wording, a title with both current and constant dollars leaves the unit unknown,
  and "Poids de cent livres" is not money.
- Stata and R say when values for a province or city are deflated with Canada's CPI, and stop when
  the column has no values or the index covers none. Stata names the periods without an index and
  takes a half-year in `base()`. R warns when `index` does not look like a price index, and
  `maple_series("v1")` is a Statistics Canada vector.
- Stata: `append` fills a period that has no value of the series in memory, in place of adding a
  second row, and counts a revision of any size. Notes no longer name fields and options of the
  server, `r(limits)` separates its sentences, and a complete result is no longer said to be
  perhaps incomplete.
