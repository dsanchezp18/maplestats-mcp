### Changed

- R client 0.1.2: `maple_table()`, `maple_members()`, `maple_series()`,
  `maple_download()` and `maple_cmhc()` read Statistics Canada, the Bank of Canada
  and CMHC directly, so they work when the MapleStats server is down. Arguments,
  columns, values and citations are the same. Search, `maple_code()` and the other
  sources still use the server.
