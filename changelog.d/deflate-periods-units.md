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
