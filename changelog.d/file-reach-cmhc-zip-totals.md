### Added

- `cmhc_dt_read_table` reads the figures in a CMHC data table's Excel file, for
  any geography (city Rental Market Report files included) and past edition.
- `ckan_read_resource` and `ckan_describe_resource` open ZIP files of CSV and
  Excel tables (`member`), and `ckan_datastore_aggregate` now counts and totals
  the rows of a file that has no DataStore table (`member`, `sheet`).

### Fixed

- `cmhc_dt_get_download_url` gives a Rental Market Report's city or province file,
  which CMHC's resolver answers with no link.
- When statistique.quebec.ca does not answer, the Institut de la statistique du
  Québec tools name the Statistics Canada tables that cover its administrative
  regions.
