### Fixed

- `reproduce_code`: scripts for `eurostat_get_data`, `eurostat_compare` and
  `eurostat_query_dataset` read JSON-stat metadata instead of the values; they
  now download the same query as SDMX-CSV.
- `reproduce_code`: `ons_get_series` and `ons_get_indicator` scripts read the
  monthly list for quarterly and annual series; `who_compare_countries` fetched
  Canada only; `gleif_get_entity` and `gleif_get_ownership` returned
  relationship links; `worldbank_get_canada_profile` returned one nested row.
  Where one script cannot return what the tool did (GLEIF parents, some WHO
  breakdowns), no script is written and the note says why. The World Bank
  profile has R and Python scripts only.
- `reproduce_code`: a tool refused as `upstream_paused` was reported as
  `invalid_input`.
- `ilo_*`: an HTTP 500 counts as an outage, so the second route is tried.
- `ecb_search_series`: a key with no code is refused with the reason, instead of
  being redirected to the ECB's block page.
- `abs_*`: data and structure calls still work while the ABS dataflow list is down.
- `plan_query`: comparisons with another country (and "UK", "British") reach the
  international tools, and WHO for life expectancy and health spending.
- Website and README: removed the MCPLookup badge, whose links answer 404.
