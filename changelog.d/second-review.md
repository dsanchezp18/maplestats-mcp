### Fixed

- A whole number is read as text only for table numbers, census and CMHC codes. A tariff
  item or an occupation code sent as a number is refused: 0401 (dairy) arrived as 401 and
  returned rubber belts. A list sent as text is read; a microdata filter of "24,35" is not
  taken for one code.
- `transform='index'` accepts weekly and quarterly base periods again, and quarterly
  population (17-10-0009) aggregates and compares by year.
- `calc_ratio` says when one series is at annual rates and the other is not: retail sales
  over GDP came out twelve times too small with no word about it.
- `wds_get_data_from_cube_coord`: a coordinate with one position too many is reported as such,
  not as a series Statistics Canada does not publish.
- Toronto: the City retired its councillor dataset, so `toronto_get_ward_profile` no longer
  returns `councillor` (it links the City's members page) and `toronto_get_councillors` says it holds the 2022-2026 council.
- `nrcan_fuel_prices_get_prices` marks a week or month that is not over.
- ECCC greenhouse gas facilities: the thresholds before 2009, and no 0, 0 coordinates.
- Pulse: a release out this morning is no longer "next"; a province's month is compared with
  its own year-ago month; Canada is shown for the territories' period.
- Payroll: chart notes match the measure drawn, Next stops at the last page, and a CSV title
  starting with "=" stays text.

### Changed

- `salary_search` leaves names out unless `include_names=true`, and the Payroll page opens on
  totals: its list of posts loads when the reader opens it.
- Live-check alerts come only from main and include scripts cut by the time limit; the Render
  backup deploys only after CI passes.
