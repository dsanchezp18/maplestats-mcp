### Fixed

- `cgc_weekly_describe`, `cgc_weekly_query`, `cgc_exports_describe` and `cgc_exports_query`: current
  data again. The Canadian Grain Commission moved to canada.ca in October 2026 and left old copies
  on its former site, so the weekly figures stopped at the week ending October 4 and the exports at
  the file of September 29. Weekly files before crop year 2018-19 are still read from the
  former site.
