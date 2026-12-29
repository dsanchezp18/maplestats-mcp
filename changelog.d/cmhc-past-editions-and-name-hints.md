### Added

- `cmhc_get_table_data` takes `year` (and `month`) for a past edition of a breakdown
  table. Before, only the latest edition could be read.

### Fixed

- CMHC tables of a single total row with no row-label column (British Columbia's starts
  by dwelling type) were refused as not being the CSV export.
- When CMHC's default combines row houses and apartments, the filter note now says so
  and names the apartments-only filter.
- An unknown tool name is now answered with tools of the same source.
