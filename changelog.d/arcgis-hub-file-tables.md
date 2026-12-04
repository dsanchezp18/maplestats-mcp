### Added

- `arcgis_hub_query_file` reads stored CSV and Excel tables, including tables in ZIP
  bundles. It lists file paths and worksheet names and returns structured rows with
  column selection, filters, and pagination.

### Changed

- Open Ottawa search defaults to datasets. Pass `include_all=true` to search
  the full catalogue, including Excel workbooks, maps, apps and pages.
