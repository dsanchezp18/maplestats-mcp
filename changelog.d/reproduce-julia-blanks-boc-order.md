### Fixed

- `reproduce_code`: the Julia script for a whole StatCan table no longer stops with
  `cannot parse "" as Float64` on a table with suppressed or blank values (36-10-0104,
  35-10-0154); `VALUE_NORMALIZED` is missing there.
- `reproduce_code`: Bank of Canada scripts sort their rows by series and date, so the last
  row is the latest. Valet answers a `recent` request newest first and the scripts kept that
  order.
