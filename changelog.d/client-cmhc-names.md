### Added

- Julia client: `maple_cmhc`, `maple_alberta` and `maple_quebec`.
- Python client: `ms.quebec` (`ms.isq` stays as an alias), `py.typed`.
- R client: `maple_cache_list()` and `maple_cache_clear()`; `maple_download()`
  uses `MAPLESTATS_CACHE` when set.

### Changed

- R, Python and Julia clients: the CMHC functions take the same arguments, and a
  `maple_search` row's `id` (`"survey/series"`) feeds them directly. Python's
  `ms.cmhc(category, table)` is now `ms.cmhc(series, survey)`, and its `flag`
  column is `quality`.
- Julia client: Bank of Canada series are one row per series and date, `ref_date`
  is a `Date`, and `maple_download` uses the column names of `maple_table`.
- Python client requires polars 1.28 or later.

### Fixed

- Clients: `tail`, `slice_tail` and `last` after `frequency=` on a Bank of Canada
  series no longer count daily observations.
- R and Julia clients: a CMHC table the server trimmed is an error, and rows
  carry `geography` and `dwelling_type`.
- Julia client: `last` on several series counts within each series, and the
  tighter of two upper bounds on `ref_date` is kept.
- R client: a malformed server reply is a `maplestats_error`, and row verbs on a
  query say to `collect()` first.
