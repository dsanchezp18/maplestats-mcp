### Changed

- `bc_env_get_snow_station_data`: names in `variables` that the station does not
  report are now an error listing what it does report (`SWE` answered 0 readings; the
  column is `SW`). When only some are unknown, a note names them, and
  `bc_env_get_air_station_data` does the same for `parameters`.

### Fixed

- `ilo_get_data` and `ilo_compare_countries`, when they read the ILO's second service:
  monthly and quarterly data kept nothing of the end year when `end_period` was a bare
  year, and a quarter given as a bound on monthly data was read as a month number (Q3 to
  Q4 returned March and April). Bounds now cover the months they name.
- `imf_search_series` compared the query with the first 200 series only, so Canada's
  balance of payments (735 series) had no "current account". It now searches them all.
- `ecb_get_indicator`: the deposit, refinancing and marginal lending rates have a row only
  on the days they change. A period with no change was reported as an outage of the ECB's
  portal; the answer now begins with the rate in force at the start of the period, and says
  so. `ecb_get_series` reports a period without values as such, not as an outage.
- `calgary_get_community_populations` stopped at 100 rows (in the letter H for 2019)
  without a word; the answer now gives the number of matching rows and says when more
  follow.
- `bcgw_get_active_wildfires`: `status` matches in any capitalisation ("out of control"
  matched no fire).
- `cihi_get_indicator_data`: `place` and `filters` match without accents ("Quebec" matched
  no row where the table writes "Québec").
- `dfo_landings_get_landings` with `region="Canada"` (or `"Atlantic"`) and `include_totals=False`
  returned nothing; it now leaves out only the species totals.
- `bis_compare_countries`: a note says what Canada's rank means for the three index
  indicators (change since the base period, not dearer homes or a stronger currency).
- `boc_get_group_observations` gives each series' status and last observation, as
  `boc_get_observations` does, so a survey question dropped in 2022 is marked discontinued.
- Large files of the BC Ministry of Environment, the ECB (a 23 MB structure), the IMF and
  Fisheries and Oceans Canada are parsed outside the event loop: one groundwater well's
  record held every other request on the server for over two seconds, on each call.
