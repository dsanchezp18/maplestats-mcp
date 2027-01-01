### Fixed

- `nrcan_fuel_prices_get_prices` no longer labels an earlier year's table with
  the year asked for when NRCan has none for it yet (monthly prices for 2027 in
  early January returned the 2026 table as 2027). `year` now matches the rows,
  and a note says so.
