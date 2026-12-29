### Fixed

- The 200,000-byte response budget is now measured on what a `brief` or `table`
  result actually sends (long row lists as CSV), so series are no longer cut
  when the sent form would fit. `detail='full'` and direct calls are cut as before.
- `transit_get_route_summary` and `transit_get_stop_departures`: a route number
  shared by several route ids now reads the one with trips on the date, and says
  so in `provenance.limits`; a route given by name or as "route 10" gets the
  close route ids in the error.
- `calc_*`: the "each series needs exactly one of" error says what the refused
  series held.
