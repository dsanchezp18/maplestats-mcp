### Added

- Stata 0.6.8: `maplestats download <table>` gets a whole Statistics Canada table once, keeps it
  and loads only the members, periods and variables asked for, without holding the other rows in
  memory. A zip downloaded in a browser is read with `using`, for when StatCan answers with its
  captcha. `maplestats download <tool>` keeps every page of a tool's result.
- Stata 0.6.8: `maplestats series` for vectors and Bank of Canada series, and `latest()` as a
  synonym of `last()`.

### Changed

- Stata 0.6.8: the command's own messages are in French with `lang(fr)` or `MAPLESTATS_LANG fr`.
