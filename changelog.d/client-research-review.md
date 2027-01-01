### Fixed

- R, Python and Julia clients: `maple_worldbank` / `ms.worldbank` rows have an
  `indicator` column with the World Bank's series name, which states the unit.
- R and Python clients: asking `maple_trade` / `ms.trade` for dates with no
  published trade is an error naming the published range, as in Julia. R failed
  with "subscript out of bounds" and Python returned an empty frame.
- Python client: on a yearly trade or a yearly or quarterly IRCC query, an
  unknown name in a condition (such as `province="AB"`) is reported as such, not
  as keeping only part of a year.
- Julia client: `maple_census` takes `filter("characteristic_code" => 1)` with a
  number, as R and Python do.
