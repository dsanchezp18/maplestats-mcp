### Fixed

- `oeb_describe_dataset`, `oeb_query_dataset`, `oeb_rates`: a workbook whose sheet declares
  its size as just A1 (a writer bug seen on other agencies' files) was read as empty, so
  `record_count` was 0 and a query returned nothing or said the file had no company column.
  The sheet is now read whole, as the other Excel readers do.
- `oeb_query_dataset`, `oeb_describe_dataset`: in an XML report with nested groups, a record
  inside a group came back without that group's own fields (a licence's number and name were
  dropped from each of its sites), so it could not be matched to a distributor or a year.
  Each record now carries the fields its enclosing groups wrote before it (not the document
  root's own report parameters); a field with the same name as one of the record's own takes
  the group's name as a prefix, and does so on every row of that kind of record. Flat files
  are unchanged.
- `oeb_query_dataset`: a distributor that matched no row, together with `year`, was refused
  with "This file has no year column", which was false. It now returns no rows.
- `oeb_list_datasets`, `oeb_describe_dataset`, `oeb_query_dataset`: a dataset page that
  answered with HTTP 200 and no files (a maintenance page) was kept for six hours and read
  as "links no XML or Excel file". It is now an upstream error, read again on the next call;
  the catalogue still lists the dataset, as unreadable, instead of failing whole.
- `cgc_weekly_describe`, `cgc_weekly_query`: in August the previous crop year's file was kept
  for seven days, so its last grain week, posted the Thursday after the year ended, was missed
  for a week. The previous year now keeps the short lifetime through August.
- `cgc_weekly_describe`, `cgc_weekly_query`, `cgc_exports_describe`, `cgc_exports_query`: a
  maintenance or error page answered with HTTP 200 was read as a missing file, so a query with
  no crop year silently fell back to the previous year and returned its data as the latest.
  Only the site's own "Error 404" page now means a missing file; any other web page is an
  "unavailable" error and does not trigger the fallback. A 429 or 5xx left after the retries is
  also an "unavailable" error, not a plain upstream error.
- `ab_economic_list_tables`, `ab_economic_get_table_fields`, `ab_economic_list_indicators`,
  `ab_economic_get_data`: a 200 answer that was not the expected JSON (an error object, an
  empty list) was kept for up to 24 hours and then failed with an untyped error. It is now an
  upstream error and nothing is kept.
- `ab_economic_get_indicator_series`: an indicator page that answered with HTTP 200 and no API
  links (an interim page) was kept for 24 hours and answered "not found". It is now an
  upstream error and is read again on the next call; a name that is not on the dashboard's
  indicator list still answers "not found". A 429 or 5xx left after the retries is an
  "unavailable" error for this tool and the other Alberta Economic Dashboard tools.
- `aer_st3_get_monthly_statistics`: over the observation cap, the cut ran through the middle of
  the oldest year, leaving some lines complete and others missing, while the note said
  "latest" and `years` and `lines` still listed what was dropped. The result now keeps whole
  months, newest first, so every line is there for each month returned; the note names the
  months, and `years` and `lines` list only what the returned observations come from. The cap
  is unchanged.
- `aer_get_well_licence_archive_link`: in January, asking for last December's monthly ZIP said
  "AER has no file at this address" instead of "Not published yet". A missing ZIP for the month
  just ended or in progress, or for last year's full-year file asked for in January, is now
  kept for one hour, not a day, so a file posted that morning is found.
- `aer_get_well_licences_daily`: a web page answered with HTTP 200 in place of the daily report
  (an error or maintenance page) was kept for six hours and returned as the report, with no
  date. It is now an "unavailable" error and is read again on the next call.
