### Fixed

- `reproduce_code`: R scripts for `transform="index"` gave the first period's index to every
  row (or a missing value to every row, when that period had none). They now give one index per
  period, as the tool and the Python and Julia scripts do.
- `reproduce_code` for a full Statistics Canada table and the script of
  `wds_get_full_table_download` keep the periods `wds_query_table` keeps: `end_period="2019"`
  left out 2019/2020 in a table of school or fiscal years, and `start_period="2018-01"` left out
  2018 in an annual table.
- `wds_query_table`: when Statistics Canada's file is behind its captcha and the slice is read
  through WDS, `status` and `symbol` hold the file's codes (A to F, `..`, `0s`, `x`, `p`, `r`),
  not only E, F and x; `coordinate` has the file's form (2.1.1); and the empty points WDS adds
  after a series' last release are left out, as in the file.
- Statistics Canada series of a table whose first dimension is a geography under another name
  (37-10-0030's "Province of study") have their place in `context.geography` and in the
  `geography` column of `wds_query_series`; `check_answer` checks it, and `calc_rank` keeps
  Canada out of the ranking.
- `wds_get_data_from_vectors` and the vector range tools return the series in the order asked:
  a call soon after another one for the same vectors had that call's order. A repeated vector id
  gives one series.
- `arcgis_hub_query_file`: a large CSV that could not be read no longer stays in the
  server's memory, and when the server stops while it prepares one, most likely for lack of
  memory, the error says so and what to do next, and no partial file is left on disk.

### Changed

- `wds_query_series`, `wds_query_table`, `eurostat_query_dataset` and `oecd_query_dataset` prepare
  their rows without holding up other callers, and once instead of twice when the SQL has an
  aggregate.
- `statcan_surveys_search_surveys`, `statcan_surveys_search_rdc_holdings` and
  `statcan_surveys_search_rtra_datasets` answer a repeated search faster: the page is parsed once
  a day, not on each search.
