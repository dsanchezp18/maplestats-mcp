### Fixed

- Stata client 0.6.4, the other findings of its review. Loading: a series without values in the
  period is named, with the periods it has, instead of vanishing (`r(n_empty)`); Bank of Canada
  series that do not state a frequency, such as V122531, are monthly when their dates are.
- Stata client 0.6.4, `append` and `merge`: long `merge` says which of the values it brings have
  a quality flag, and no longer stops when a place has no values; `append` stops when the new
  rows count other periods than the data in memory, drops a label's unit when the units differ,
  and says when computed values go under published ones.
- Stata client 0.6.4, `all`: a first page cut to the size budget is asked for again (rows were
  repeated and others missing); a source that fails midway is an error, not a short result that
  `cache()` keeps; and tools that count rows with `max_rows` or `rows` are read whole.
- Stata client 0.6.4: `transform()` no longer reports as cut a series that came whole; a series
  that Statistics Canada's outage left out is not called missing from the table, and that answer
  is not cached; `deflate` replaces the unit in the label; and `code` says that its script does
  not make the deflated variables.
