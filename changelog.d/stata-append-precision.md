### Fixed

- Stata 0.6.16: `append` keeps every digit when it fills an empty period of an integer variable,
  and a filled row takes the status and symbol of its new value. It says when new periods go under
  a variable that changed in memory since it was loaded.
- Stata: `maplestats table, long merge` stops when the variable with the place has another name
  than the table's dimension, such as `province`: it gave one place's values to every row.
- Stata help: what it was tested on, `r(place)`, `r(n_matched)`, and, in French, that `search`
  describes the tools in English.
