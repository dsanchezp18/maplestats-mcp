### Added

- Stata client 0.5.0: `maplestats deflate wage, base(2020)` puts variables in constant dollars
  with the Consumer Price Index, for Canada, one place, or each row's own province.
- Stata client: `maplestats table ..., long merge` adds a panel to a panel by date and
  geography, and `names()` names the values of a panel. One province's values go to its own
  rows only, and the command says so when they go to every row.
- Stata client: `maplestats get tool, all` loads every row that matches, page by page.

### Changed

- Stata client: a result with only some of the matching rows says so in red, for example 50 of
  2,383, and stores the total in `r(n_matched)`.
- Stata client: panels show the members' names instead of vector numbers, the main variables have
  readable labels, and many vectors of one table are cited as one source.

### Fixed

- Stata client: one series too long for an answer, such as the monthly Consumer Price Index since
  1914, comes whole. Its oldest periods were left out, with a warning.
- Stata client: `geography(Alberta "Ontario")`, with quotes around only some names, is read as two
  members.
- Stata client: `merge` keeps the order of the data in memory, and appended panels keep the names
  of their vectors.
