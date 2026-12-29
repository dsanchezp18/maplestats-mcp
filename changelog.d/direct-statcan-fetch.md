### Added

- `wds_get_data_from_cube_coord` takes `members` (dimension and member names, in
  English or French) and `start_period` / `end_period`, so a known table is read
  in one call. A dimension left out is filled only when its total is unambiguous;
  otherwise the call is refused with every missing dimension and its choices.
- `wds_get_cube_metadata` gives each dimension's `sql_column` in `wds_query_table`.
- `cmhc_get_table_data` gives `dwelling_type`, and the citation names it, so rows
  with apartments are not read as apartments only.

### Changed

- Shorter server instructions (essentials in the first 2,000 characters),
  `search_tools`, `call_tool` and `plan_query` descriptions and plan guidance;
  `plan_query` uses the short form of the fitness notes.

### Fixed

- `wds_query_table`: SQL that names a missing column is refused before the table
  is read, with the table's columns and a working query; `sex`, `industry` and
  other unambiguous words name their dimension; the row-limit error names what to
  narrow; a small slice of a large table is read by coordinate instead of
  downloading the whole file.
