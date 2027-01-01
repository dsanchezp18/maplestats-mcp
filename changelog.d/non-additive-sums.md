### Fixed

- `check_answer` no longer accepts the sum of a year's values of a Bank of Canada index (total
  CPI, the commodity price index) or exchange rate as the year's figure, and `calc_` refuses
  `aggregation='sum'` for the commodity price index and exchange rates.
- `wds_` transforms, `calc_` tools and `check_answer`: rates whose unit names what they are
  per ("Rates per 1,000 population") are no longer summed.
- Fertility rates (13-10-0418), which StatCan gives the bare unit "Rate", have a percent change,
  not a change in "percentage points". Other per-head rates are recognised only when the unit or
  series title says "per 1,000" or similar, or names a birth, death or mortality rate.
- `ckan_datastore_aggregate` accepts a metric written over several lines, such as `SUM(` with the
  column on the next line.
