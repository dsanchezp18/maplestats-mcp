### Changed

- Stata client 0.6.13: Statistics Canada, Bank of Canada and CMHC housing portal data come
  straight from the publisher, so `table`, `download`, `vector`, `boc`, `series`, `merge`,
  `deflate` and the `cmhc_` tools work when the MapleStats server is down. Search, `plan`,
  `code`, CMHC's Excel files (`cmhc_dt_`) and every other source still use the server; the
  help files say which command needs it.
- Stata client: `deflate` leaves to the user what to deflate. It no longer refuses a variable
  for its unit, members or table title; it deflates it and warns, on screen and in the new
  variable's notes, when the series is already in constant dollars or a volume, is not an
  amount of money, or has no known unit. The warnings are not exhaustive, as the help says.

### Fixed

- Stata client: errors say what to type in Stata, an outage or a captcha of CMHC's portal is no
  longer reported as a missing table, and a vector left out of Statistics Canada's answer is
  listed as not returned.
- Stata client: `append` leaves out the periods that the same series already has in memory,
  and says so, instead of adding them twice. `r(limits)` is set only when a result was cut.
  `download` with a table number refuses `append` and `merge` at once.
