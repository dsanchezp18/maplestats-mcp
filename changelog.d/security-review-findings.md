### Fixed

- `ab_economic_get_data` runs at most two table scans at once, and calls that differ only in
  `limit` share one cached scan, so large tables can no longer add up past the server's memory.
- `reproduce_code`: an R script quotes a column name that holds a backtick or a backslash as
  `.data[["..."]]`, so the name cannot end its identifier.
- Stata 0.6.9: series names used as value labels have line breaks and double quotes replaced,
  because `append` writes the labels to a do-file and runs it.
