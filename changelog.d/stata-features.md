### Added

- Stata client 0.2.0: dates load as Stata dates, StatCan series keep their main
  variables with titles and units as labels, and `get` can reshape (`wide`), `tsset`,
  `append`, `merge()`, fill another `frame()` and keep results in a `cache()` folder
  for runs without the server. New: `maplestats vector`, `maplestats boc`,
  `maplestats cite` (text or BibTeX), messages and help in French, and a dialog box
  (`db maplestats`).

### Fixed

- Stata client: `get` could load the wrong rows with no error: the published levels
  instead of the values computed for `transform` or `frequency`, the refused series or
  a table's dimensions instead of the data, the series' details instead of an SQL
  result, or JSON text when the first series had no observations.
