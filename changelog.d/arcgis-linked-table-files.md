### Added

- `arcgis_hub_query_file` reads public ArcGIS Hub Document Links on approved data hosts. Use `limit=0` to inspect columns and count matching rows. File provenance includes the catalogue page, final download URL and retrieval time.

### Fixed

- Linked table reads reject incomplete downloads, invalid files and scans that cannot finish within the row cap, so a partial file cannot produce a full-file count.
- Two ArcGIS Hub file reads can run per server process at once. Linked downloads and ZIP members default to a 32 MiB cap. For a staging run of Ottawa's two larger 311 files, set `MAPLE_ARCGIS_LINKED_FILE_MAX_MIB=64` and run `scripts/smoke_test_arcgis_hub.py --ottawa-311`.
