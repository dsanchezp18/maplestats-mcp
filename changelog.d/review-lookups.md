### Added

- `sdmx_get_data` and `sdmx_get_vector_data`: observations of a table whose years run July to
  June carry `ref_period_span`, and a note says what the latest one covers. Births "2025" are
  those of July 2025 to June 2026.

### Changed

- A response over the size limit that lists several series one after the other keeps the
  latest rows of every series, and says how many of each. It used to drop the first series
  whole and call the rest "the most recent".

### Fixed

- `ircc_processing_get_time`: "UK" is the United Kingdom, not Ukraine. A country is matched
  by its code, a usual short name or whole words, and one without a time gets its own message.
- `elections_results_` and `ourcommons_`: a riding is found however its hyphen or dash is
  written ("Toronto-Danforth"), and one that matches nothing gets the closest names.
- `statcan_daily_`: today's release is no longer marked as scheduled once its article is out,
  and `get_article` by title says so when a newer release is due out that day.
- `wds_query_table`: members with a classification code are found, with it ("Manufacturing
  [31-33]") or without it.
- `check_answer`: a figure labelled in French or with a province's short name
  ("Colombie-Britannique", "B.C.") is no longer reported as the wrong place.
- `plan_query`: questions about immigration, refugee claims, sanctions or foreign aid are not
  refused for naming another country.
