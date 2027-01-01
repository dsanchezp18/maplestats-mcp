### Fixed

- Stata 0.6.12: after `merge`, `maplestats deflate` judges each variable by its own unit. Since
  0.6.11 it read the first table's, so it refused earnings merged into unemployment rates and
  deflated a rate merged into earnings.
- Stata: `maplestats deflate` refuses constant dollars that only the table's title says (such as
  16-10-0013, 36-10-0123 and 12-10-0166) or a member such as "Unadjusted - constant", and takes
  the current prices of a table that has both, with `allvars` too.
- Stata: `maplestats get` keeps the text of a result's notes, not `[list]`. Places without a price
  index are named whole, and French messages no longer say "and".
