### Fixed

- `telecom_*`: an HTML maintenance page or an empty answer from the CRTC file host is no
  longer kept as the workbook. It was cached for 12 hours, so every `telecom_` tool
  failed for that long with "is not an Excel workbook"; now it reads as the source being
  unavailable, to retry shortly, and the next call fetches the file again. Any other web
  page at the file's address is an upstream error saying the file may have moved, not a
  prompt to retry, and a bad copy stored by another reader is replaced in the same call.
- `bc_transit_*`: an empty answer, or a feed with no header timestamp, now reads as the
  source being unavailable. It used to come back, and be cached, as "no vehicles", "no
  predictions" or "no alerts" with no feed time.
- `nl_opendata_get_dataset`: a maintenance or block page no longer makes an existing
  dataset "not found" for an hour. Only the portal's own page without a dataset block
  reads as not found; any other page reads as the source being unavailable and is not
  cached. `nl_opendata_search_datasets`: a listing page whose dataset cards the reader no
  longer recognises is an upstream error instead of an empty result cached for the
  listing's lifetime; a search that matches nothing still returns no rows.
- `opendatasoft_vancouver_query_records`: with both `query` and `where`, only `where`
  was applied while the result still echoed `query`, so rows that did not match the
  full-text query were returned as matching it. Both are now applied together
  (`where` and the full-text match).
- `arcgis_hub_query_feature_layer`: a page of exactly `limit` rows no longer says the
  layer's own transfer limit was reached. It now says more rows remain and gives the
  `offset` of the next page; the transfer-limit note appears only when the layer cut the
  page short, and gives the `offset` to continue from, in English and French.
- `nfd_query_table`: the description said the latest rows are dropped past `limit`; it
  keeps the most recent years and drops the oldest, as it always did.
- `borealis_*`: one HTML maintenance page, or one error answer without a `data` key,
  is no longer kept for 6 hours. The search, file-list and ODESI metadata calls now
  refuse it before caching, so the next call asks Borealis again.
- `bcgw_query_layer`: two queries whose `cql_filter`, `property_names` or `sort_by`
  differed only in where a colon fell (ECQL time literals contain colons) shared one
  cache entry, and the second got the first one's rows.
