### Changed

- `wds_get_cube_metadata`: `dimension` also takes the dimension's name ("Geography"). In a brief
  result, a call that looks up members (`dimension`, `member_query` or `member_offset`) leaves out
  the table's footnotes, says so, and gives them with `footnote_limit=10`; they were half of it.
- `search_tools`: the line on `wds_query_table`, `wds_query_series`, `eurostat_query_dataset` and
  `oecd_query_dataset` now names the SQL table (`obs`) and its main columns. In saved benchmark
  runs, the first query of nearly every answer failed for want of them.

### Fixed

- `wds_query_table`, `eurostat_query_dataset`, `oecd_query_dataset`: the message on a failed query
  lists the dimension columns of the table asked for, not only the columns every table has.
