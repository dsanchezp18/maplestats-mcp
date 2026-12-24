### Added

- Stata client 0.6.0: `geography(AB)`, `geography(10 7)`, `from(.)`, `from(tm(2020m1))`, `freq(m)`,
  `names()` for vectors and Bank of Canada series, and `if`/`in` with `maplestats deflate`.
- Stata client: `maplestats code` without a tool writes a script for the data in memory, and
  `script(r)` chooses its language; `language(r)` still works.
- Stata client: `merge` stores `r(n_merged)` and `r(n_unmatched)`.

### Changed

- Stata client: `append` keeps the shape of the data in memory. It added long rows under data with
  one variable per series, in other variables.
- Stata client: `append` stops when a variable it would continue holds another series, unless you
  named it.
- Stata client: `vector`, `boc` and `table` load the whole series when no period is typed. They
  loaded 12 periods, or 30 dates for the Bank of Canada; `last(12)` still does.
- Stata client: `r(n_matched)` is now `r(n_available)`; the old name still works.
- Stata client: error messages say what to type, without the notes meant for AI agents.

### Fixed

- Stata client: a member's number loads that member. `age(9)` loaded "15 to 19 years", and
  `geography(AB)` loaded Newfoundland and Labrador, because part of a name came first.
- Stata client: a dimension called "Value" or "Unit" no longer overwrites the figures of a panel.
- Stata client: options typed before the comma of `maplestats table` stop the command. They were
  ignored, and Canada was loaded.
- Stata client: `cache()` finds its file on another day when the period runs to the latest.
