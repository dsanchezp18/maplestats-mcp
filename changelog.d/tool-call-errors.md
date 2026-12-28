### Fixed

- Calls that were refused for a near miss now run: `wds_query_table` takes `latest_n`,
  periods written `2026-1` or `2026-Q1`, the columns `ref_date`, `geo` and a quoted
  dimension name, and near spellings of dimension and member names (also in the full-table
  download script); cube coordinates may use commas, and a list may go in `coordinate`;
  other spellings of the latest-periods argument (`recent`, `last_n`, `periods`) are read;
  CMHC categories, fields and filters are matched when only case, a unit in parentheses or
  a plural differs; `ckan_datastore_aggregate` takes `sum(column)`, `count(*)` and column
  names in another case; the census profile takes province names; `calc_` series may be a
  bare vector id or Bank of Canada name.
- A condition of `ckan_datastore_aggregate` written with `operator` was read as `=`, giving
  a wrong total. It is now read as `op`, and unknown keys are refused.
- Refusals name the closest members or categories, the missing coordinate dimensions, or
  the tool that finds the identifier.
