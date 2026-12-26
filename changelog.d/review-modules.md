### Fixed

- `transit_*`: for up to three hours after an agency replaced its feed, an answer could join new
  trips to old tables and fail or show no trips; its tables now come from one version of the feed.
- `transit_get_feed_info` and the transit timetables: a feed without the two dates of
  `feed_info.txt` is dated from its calendar files, and a date outside them is refused, where it
  returned an empty timetable. A route number shared by two routes says which one runs that day.
- `finance_frt_get_table`: a Fiscal Reference Tables page in two units gives the unit of each
  column in `info.column_units`, and repeated headings are named by their unit ("Actual (per
  cent of potential GDP)") instead of "Actual (2)".
- `minimum_wage_*`: a rate set for one group (women, men, a zone) no longer ends the rates of the
  others, so Ontario in 1967 and Prince Edward Island in 1970 return every rate in force. A day for
  which the file has only one group's rate says so.
- `isq_get_table`: headings that span several columns or rows sit over their own figures.
- `mb_stats_*`: a year-to-date tile says that its value covers January to the end of the quarter,
  in `value_covers`.
- `oeb_query_dataset`: `where` compares numbers as numbers: 1.5 no longer matches 15, nor 5 match -5.
- `ckan_read_resource`, `arcgis_hub_query_file`, `ab_opendata_read_resource` and the ECCC, NWT and
  Saskatchewan file readers: `limits` names the columns with cells cut at 500 characters, and counts
  the rows with cells past the last column of the table found.
- `eps_summarize_occurrences`: by month, a `top` smaller than the number of months returns the
  latest months, where it returned the oldest, and says what is left out.
- `gazette_list_issues` and `gazette_get_issue`: extra editions of the Canada Gazette are listed
  with their number and can be opened by date, or by date and number (`2026-12-21-x10`).
- `elections_provincial_get_results` and `elections_provincial_get_seats`: Champlain in 2003 and
  Saint-Jean in 1994 say that their figures are those of the new election held after a tie.
- `nrcan_minerals_get_series`: a total that crosses 2001 and 2002 says that oil and gas leave it.
- `cgc_query_exports`: a destination the file spells several ways (South Korea and Republic of
  Korea, Russia and Russian Federation, Saint Lucia and St. Lucia) is read whole from any of its
  names, and `limits` names the labels.
- `nrcan_fuel_prices_get_prices`: the current month carries the note that it is not over, as the
  current week did.
