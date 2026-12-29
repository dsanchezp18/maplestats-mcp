### Added

- `opendatasoft_vancouver_query_records` takes `group_by`; a grouped query, or a `select` of
  aggregate functions only, returns one row per group (it repeated the same total once per record).

### Fixed

- `reproduce_code`: the R script for StatCan vectors no longer keeps cansim's `val_norm`, which
  divides percentages by 100; it writes `value_normalized` as the other languages do.
- `reproduce_code`: Python, Stata and Julia scripts read numbers with thousands separators
  ("1,006", CMHC) as numbers, as R already did.
- `reproduce_code`: Opendatasoft scripts return the fields, not the record wrapper.
- `reproduce_code`: totals a tool asks for beside its rows are no longer described as pages, and a
  grouping word or an inclusive end date is no longer reported as unfiltered.
- `reproduce_code`: date-range StatCan vector scripts have the derived columns of latest-N ones.
- `reproduce_code`: the Stata Bank of Canada script is long, one row per date and series.
