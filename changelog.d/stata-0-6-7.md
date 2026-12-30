### Changed

- Stata client 0.6.7: the help files give the author's email address.

### Fixed

- Stata client: a search that matched nothing loaded its counts as one observation
  in place of the data in memory; it now stops with return code 2000.
- Stata client: after `get ..., all` loaded every row, the result could still say
  that it showed only the first ones ("showing 3 of 253 tables from offset 0").
- Stata client: `maplestats code` now says why the server returned no script.
- Stata client: a wrong `base()` of `maplestats deflate` was reported as an error in
  `from()`, and two quoted places in `geography()` as one unknown member.
- Stata client, security: text from the server or from a `cache()` file could run
  as a Stata command. A backtick or `$name` in it is now made inert, and names that
  go into commands and links are checked.
- Stata client: the message for a server that cannot be reached now suggests
  checking the connection and `help netio`.
