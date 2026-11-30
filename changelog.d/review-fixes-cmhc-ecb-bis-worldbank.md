### Added

- `ecb_get_series` and `ecb_get_indicator`: each row now carries `status`, the
  ECB's observation status code as it sends it (`A` is a normal value; other
  codes mark estimated, forecast or provisional values), so a provisional or
  estimated figure no longer looks final. The field is empty when the ECB sends
  none; no existing field changed.

### Fixed

- `cmhc_get_table_data`: a maintenance or expired-session page that HMIP
  answered with HTTP 200 was read as the table (columns such as `<body>`, the
  page's HTML as values) and kept for 6 hours, and a page with bytes the CSV's
  Windows-1252 encoding does not define raised an unexplained decoding error.
  Anything that is not the CSV export is now an upstream error and is not
  kept.
- `cmhc_get_table_options` and `cmhc_get_table_data`: one HTTP 200 page with no
  breakdown links made a category and geography fail for 24 hours ("No
  breakdown options found"), including every `cmhc_get_table_data` call that
  names its fields by label. It is now an upstream error and is not kept.
- `cmhc_dt_list_tables`: a maintenance or changed page for the rental-market or
  household-characteristics category was kept for 24 hours as "no tables" with
  no error. It is now an upstream error and is not kept (the survey landing
  category, which lists no tables of its own, still answers an empty list).
  `cmhc_dt_get_table` and `cmhc_dt_get_download_url`: a download-link answer
  that is not a link string was kept for 24 hours and reported as "no
  published file"; it is now an upstream error and is not kept.
- `bis_get_series` and `bis_compare_countries`: an HTML page or an empty body
  sent with HTTP 200 raised "unexpected SDMX-CSV columns" for 6 hours, or was
  reported as "no values" (an outage read as no data). Both are now upstream
  errors and are not kept; a well-formed answer with a header and no rows is
  still "no values".
- `ecb_search_series` and `ecb_get_series`: an HTML page sent with HTTP 200 was
  read as rows with an empty series key, so a search listed empty-key series
  for 24 hours and a data call said "no values" for 2 hours. It is now an
  upstream error and is not kept.
- `ecb_describe_dataset`: `code_query` only searched the first 300 codes of a
  dimension, so a valid code further down a longer list found nothing. It now
  searches the codes and lists at most 300 matches; `truncated` says whether a
  match may have been left out. A dimension of more than 20,000 codes is
  searched only in its first 20,000, and the result's limits say so.
- `bis_get_series`, `bis_compare_countries`, `ecb_get_series` and
  `ecb_search_series`: a valid answer that began with a blank line was reported
  as "no values" (BIS) or refused as not CSV data (ECB). Leading blank lines are
  now ignored.
- `worldbank_get_canada_series`: a value of "NaN" or "inf" (or a value that is
  not a number) became a real observation, could be Canada's latest value, and
  distorted the rank. These are now treated as no value.
