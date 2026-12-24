### Added

- Stata client 0.4.0: data can be found and loaded without codes. `maplestats find
  unemployment rate` lists the Statistics Canada tables and Bank of Canada series with
  those words, `maplestats table 14-10-0287` shows a table's dimensions and members, and
  `maplestats table 14-10-0287, geography(Alberta) labour(Unemployment rate) data(1)
  from(2020m1) clear` loads the series.
- Website: a page for the Stata command, in English and French, linked from Connect.

### Fixed

- Stata client: a result too long for one answer is asked for in parts instead of losing
  its oldest periods, for `vector`, `table` and the StatCan vector tools of `get`.
