### Fixed

- `arcgis_hub_query_file` accepts stored downloads and uncompressed ZIP members
  up to 64 MiB, covering Ottawa's 2022 service request archive.
  CSV parsing keeps pipes in bilingual column names and reads the decoded table
  incrementally.
