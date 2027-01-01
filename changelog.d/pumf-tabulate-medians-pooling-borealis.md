### Added

- `statcan_pumf_tabulate`: `statistic="median"` and `"quantile"` (with `quantile`),
  weighted by the survey weight. The LFS employee medians match tables 14-10-0063
  (March 2017) and 14-10-0064 (2015 and 2025).
- `statcan_pumf_tabulate`: `data_file` takes a list or `"all"` and pools CSV files of
  one ZIP, with each weight divided by the number of files (a year of LFS months gives
  annual averages). No standard errors for pooled files.
- `statcan_pumf_tabulate`: each cell has `weighted_count`, and `row_offset` pages past
  500 rows.
- `statcan_pumf_tabulate`, `statcan_pumf_get_codebook` and `statcan_pumf_list_zip`
  read public ZIPs on Borealis (`borealisdata.ca/api/access/datafile/<id>`) under an
  open licence, such as the Canadian Income Survey before 2018. Restricted files and
  datasets limited to subscribing institutions are refused with the reason.

### Fixed

- `statcan_pumf_tabulate`: a call that finds three downloads running now waits for a
  slot and, if none frees up, says the server is busy; it used to fail at once.
- `statcan_pumf_tabulate`: numeric codes sort as numbers, so a cut at 500 rows no
  longer keeps an arbitrary set of values, and a note says how many rows are not shown
  and what share of the weighted count they hold.
