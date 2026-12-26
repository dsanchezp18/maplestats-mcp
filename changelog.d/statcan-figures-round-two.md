### Fixed

- `reproduce_code`: R scripts for `transform="index"` gave the first period's index to every
  row (or a missing value to every row, when that period had none). They now give one index per
  period, as the tool and the Python and Julia scripts do.
- `reproduce_code` for a full Statistics Canada table and the script of
  `wds_get_full_table_download` keep the periods `wds_query_table` keeps: `end_period="2019"`
  left out 2019/2020 in a table of school or fiscal years, and `start_period="2018-01"` left out
  2018 in an annual table.
