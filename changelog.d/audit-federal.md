### Fixed

- `pmra_*` tools say that pest-control.canada.ca is refusing connections, without advising a
  retry in a minute.
- `elections_results_get_historical_candidates` keeps the candidate file (CC0) on disk
  (`MAPLE_ELECTIONS_CACHE_DIR`) and says plainly when Harvard Dataverse is rate limiting.
- `eccc_search_collections` ignores punctuation and requires each word, so "climate daily"
  finds the daily climate collection.
- `hc_vigilance_search_reactions` describes a partial read as an incomplete subset of an
  unordered file, not as missing only newer reports.
- `tc_cadors_*` say recent months are essentially missing from the files;
  `ircc_backlog_get_backlog` leads with the age of its data; an empty `pmprb_` medicines search
  says the lists end with 2021.
- A truncated `telecom_get_*` result keeps the newest rows instead of the oldest.
- `draw_number`, `election_id` and `province_id` accept whole numbers.
