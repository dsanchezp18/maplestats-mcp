### Fixed

- R client: `filter()` on a collected tibble reads a column before a variable with the
  same name; a misspelled `aggregation` or `frequency` is an error instead of an average;
  dates written as text work on collected and downloaded data; `maple_citation()` works
  on a filtered download; and a query that failed once no longer repeats its old error.
