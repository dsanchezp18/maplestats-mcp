### Changed

- Stata client 0.6.5: `append` with nothing in memory is a first load, with the variable `date`
  and one variable per series, so a loop can start with it. `merge` stops when the data already
  have a variable of the new one's name; it used to keep the old values and give them the new
  series' title and flags. The label of a computed variable names its transform.

### Fixed

- Stata client 0.6.5, the last findings of its review. `merge()` returns `r(n_merged)` and
  `r(n_unmatched)` with `nogenerate` and `generate()` too, and keeps both sources when
  `assert()` fails.
- Stata client 0.6.5: quality flags that ask for care are listed before the good ratings; a unit
  no longer names its scale twice; a dimension called "Level of ..." no longer replaces the
  level that `transform()` returns; and `all` drops "showing rows 1 to 200 of 2120" once every
  row is loaded.
- Stata client 0.6.5, dates and French: `cite` gives the day of the computer, not that of the
  UTC clock; the note of `deflate` has the day the index was read; and `lang(fr)` reaches the
  text of `deflate` and the commands that a result suggests.
- Stata client 0.6.5: quarterly population (table 17-10-0009) loads by quarter, not by day;
  `transform()` keeps the quality flags of the published values in the notes; and `merge` without
  dates asks for the span of every date variable, so none is left without values.
- Stata client 0.6.5: a result cut by the source, such as a map layer's, says that there are more
  rows, and the option `all` loads them. It loaded the first ones without a word.
- README and skill: Claude Desktop takes the hosted address in its Connectors settings, not in
  `claude_desktop_config.json`.
- Stata client 0.6.5, networks: a proxy password typed after a first failure is used; a token is
  sent through a proxy without a password; and a redirect, a sign-in page or a proxy that asks
  for a password is named in the error.
