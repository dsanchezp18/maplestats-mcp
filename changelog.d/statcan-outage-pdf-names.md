### Added

- While StatCan's Web Data Service is down or paused, the `wds_` data tools answer from StatCan's full-table file where they can, and say so in the provenance. Where they cannot, the error names the file to download.
- `ckan_search_pdf` also reads a PDF linked from a dataset, when the file is on the portal's own government host and that host's robots.txt allows it.
- `statcan_census_profile_get_data` accepts place names (`Toronto`, `Kingston, ON`) as well as DGUIDs. An ambiguous name is refused with the candidates.

### Fixed

- A misspelled tool name called directly is answered with the closest tool name.
