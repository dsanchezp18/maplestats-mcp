### Fixed

- `wds_` transforms, `calc_` tools and `check_answer`: a rate per 1,000 or 100,000 people whose
  unit StatCan gives as "Rate" (crime rates, 35-10-0177) has a percent change, not a change in
  "percentage points", and a correct percent change of it is no longer reported as wrong.
- `calc_rank`, `calc_ratio` and the other `calc_` tools read a single quarter of quarterly
  population (17-10-0009); they returned it as null, "not published".
- `check_answer` no longer accepts the sum of a year's rates, index values or values at annual
  rates as the year's figure.
