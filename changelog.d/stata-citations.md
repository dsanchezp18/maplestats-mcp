### Changed

- Stata client 0.6.1: Bank of Canada data are cited by the names of their series, as in "Bank of
  Canada. USD/CAD (FXUSDCAD).", on the screen, in the notes and in BibTeX. The BibTeX title was
  "Data read with boc_get_observations"; its key is the same.
- Stata client: a busy server (HTTP 503) is asked again, up to three times over 17 seconds.
- Stata client: `maplestats find` lists one headline figure per table.

### Fixed

- `boc_get_observations` and `boc_get_group_observations`: a `recent` window too long for one answer
  keeps the latest dates. It kept the oldest: `recent=5000` of a bond yield gave 2007 to 2016.
- Stata client: a daily or weekly Bank of Canada series loads whole. It stopped at the 2,000 or so
  latest dates, with a note in red.
- `boc_search_series`, `boc_search_groups` and `statcan_indicators_get_indicators` match a word
  from its start. "rent" listed "currently operating beyond capacity" and "Current account balance".
  The scripts of `reproduce_code` for the indicators keep the same rows.
