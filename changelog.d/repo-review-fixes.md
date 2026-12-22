### Fixed

- `reproduce_code` and `wds_get_full_table_download`: the script that rebuilds a table
  through WDS keeps the whole of its last period. With `end_period="2025"` it dropped
  2025's months (and with `"2025-03"` that month's days) that the file route kept; both
  routes now apply the same bounds, in R, Python and Stata.
- `reproduce_code`: `wds_get_full_table_download` with `format="sdmx"` is refused with a
  next step, where it returned scripts that download the CSV, a different file.
- `ckan_datastore_aggregate`: on portals without SQL, a condition on a timestamp column
  compares dates, so `=` a bare date no longer counts zero rows, and `!=` and `not_in`
  leave out empty (null) cells as the SQL portals do. A date with no time zone is read as
  UTC when the column has one.
- `wds_get_data_by_reference_period_range` and `wds_query_series`: a start after the
  end is refused; WDS answers it with no observations and no error.
  `wds_get_changed_series_data` checks the vector id before calling WDS.
- Errors: a timeout, a refused connection or an HTTP 5xx or 429 that a module let through
  is coded `[upstream_unavailable]`, and other HTTP errors `[upstream_error]`, where both
  were `[error]`.
- `search_tools`: the Canadian Dairy Commission's `cdc_` tools are no longer ranked down
  as a foreign publisher's.
- Website: the home page's federal budget example quotes the Parliamentary Budget
  Officer's October 2026 outlook, no longer June's, and the build finds the outlook's
  fiscal table by its columns, so a new capture no longer breaks it.
