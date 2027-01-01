### Changed

- Stata client 0.6.13: Statistics Canada, Bank of Canada and CMHC housing portal data come
  straight from the publisher, so `table`, `download`, `vector`, `boc`, `series`, `merge`,
  `deflate` and the `cmhc_` tools work when the MapleStats server is down. Search, `plan`,
  `code`, CMHC's Excel files (`cmhc_dt_`) and every other source still use the server; the
  help files say which command needs it.

### Fixed

- Stata client: `deflate` refuses chained volume series named only in a member, such as
  retail sales volumes in table 20-10-0067, which it used to divide by prices again.
