### Changed

- `reproduce_code`: a SAS program for a CSV or zipped CSV download has an
  `opensas` switch, so it also runs on OpenSAS (free, without PROC HTTP or ZIP
  support) once the file is saved by hand. Stata do-files fall back to
  `import delimited` without `maxquotedrows()` and no longer stop when a log is
  already open, so a plain CSV do-file runs on OpenDTA.

### Fixed

- `reproduce_code`: the SAS program joins a quoted cell that holds a line break,
  which it used to split into extra rows.
