### Changed

- `arcgis_hub_query_file` parses a CSV table of 8 MiB or more once, in a low-priority child process, and keeps it as Parquet (`MAPLE_ARCGIS_FILE_CACHE_DIR`, capped by `MAPLE_ARCGIS_FILE_CACHE_MAX_MB`, default 500). Later pages, filters and counts are DuckDB queries on that copy and need no new download while the download is fresh. A page of Ottawa's 311 files now takes about half a second instead of 6 to 14 seconds. Results are unchanged.
