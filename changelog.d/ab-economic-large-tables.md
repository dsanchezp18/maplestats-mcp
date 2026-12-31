### Fixed

- `ab_economic_get_data`: an unfiltered large table (`Unemployment_14100022`,
  1.65 million rows, 367 MB) no longer exhausts the server's memory. Rows are now
  read one at a time and only those returned are kept, with the same row limits.
