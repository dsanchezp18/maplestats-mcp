### Fixed

- Results over the response budget: a table whose rows are lists (a SQL result, a file
  preview) loses whole rows at the end, where every row used to lose its last columns and
  no longer matched `columns`.
- Brief results: columns `x_en` and `x_fr` that hold figures (English and French pupils)
  are both kept; one was dropped as a translation of the other. A SQL result keeps every
  column the `SELECT` named that has a value, where codes and default flags such as
  `decimals` or `status` were removed or blanked.
- A result built from a last good copy, served while a source answers with a bot check, is
  no longer stored as fresh, so every call that gets it carries the caveat. A page found
  to be bad (a maintenance notice) is no longer kept as the last good copy.
- Two simultaneous calls for the same data in English and French each get an error in
  their own language.
- File downloads wait as long as a `Retry-After` header asks (up to 30 seconds), and a
  download still refused with HTTP 429 is coded `[upstream_unavailable]` and says to try
  again later. An accented response header no longer hides a 404 or 503.

### Security

- CSV files: the caller's list of allowed hosts is checked before the cache, not only on a
  download. The CSV and ArcGIS readers refuse numeric spellings of a private address
  (`127.1`, `0x7f000001`, `2130706433`), and the CSV reader `localhost.`.
