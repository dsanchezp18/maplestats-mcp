### Fixed

- Stata client 0.6.2: periods written "Q1 2024", "T1 2024" or "Jan 2024" load as quarterly and
  monthly dates. They stayed text.
- Stata client: after an `append` or a `merge()` that stops with an error, `maplestats code` writes
  the script of the data still in memory. It refused, as if the rows had been joined.
- Stata client: `maplestats deflate` works without `generate()` for a variable whose name has more
  than 27 characters.
- Stata client: `cache()` does not keep a result with a series missing, which every later run
  repeated.
- Stata client: the help lists the values of `transform()`, `frequency()` and `aggregation()`.
