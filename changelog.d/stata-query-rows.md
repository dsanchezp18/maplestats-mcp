### Fixed

- Stata client 0.2.1: a query (`wds_query_series`) that returns fewer rows than the
  series it read loads its rows; it loaded the list of series. A query with no rows stops
  with "no observations" and keeps the data in memory.
