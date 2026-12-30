### Fixed

- `statcan_lode_list_databases` returns the database list with a note when StatCan's
  bot check blocks a product page, and `statcan_lode_list_files`, `_describe` and
  `_query` read ODHF, ODEF and the National Address Register from ZIP addresses verified
  on 2026-12-30 when it does. The other databases' files stay blocked.
- `cimt_` tools name commodities from CBSA's Customs Tariff when StatCan's code lists are
  blocked (headings, HS6, 10-digit import codes and their units), and say so.
- `wds_get_changed_cube_list` with no date gives the last release day when today has none
  and reports it in the new `release_date` field; `wds_get_changed_series_list` says there
  is no release today.
- `rdaas_get_classification_exclusions` takes `query`, `limit` (default 100) and `offset`
  and reports `total_count`, instead of returning every entry at once.
- `statcan_concepts_search` retries on word stems when a query matches nothing
  ("employment" finds "Employed").
- `check_answer` no longer counts figures it could not re-read in `checked`.
- `statcan_delta_read_table` says how many more calls a deep table may need.

### Removed

- `statcan_reference_search_documents`, `statcan_reference_search_analysis`,
  `statcan_reference_search_data`, `statcan_reference_get_publication` and
  `statcan_reference_get_section_text` are retired (2026-12-30): StatCan's Cloudflare
  check blocks the pages and PDFs they read for every automated client. Use
  `statcan_concepts_search` for definitions, `statcan_surveys_get_survey_metadata` for
  survey methods and `wds_search_cubes` for tables. `MAPLE_STATCAN_REFERENCE=1` brings
  them back once the pages answer again.
