### Fixed

- Python, R, Julia and Stata clients and `reproduce_workbook`: a result whose figures are in
  `averages` (`telecom_get_city_plan_prices`) or in `cells` (the static tables of
  `isq_get_table`) came back empty, with no warning. Its figures are now the rows; those of a
  static table are in `column_1`, `column_2` and so on.
- Python, R, Julia and Stata clients: a result with no rows quotes the server's limits, which can
  name the argument to add. A workbook with several sheets used to look empty instead of asking
  for `sheet`.
- Python, R, Julia and Stata clients: they say so when `hc_vigilance_search_reactions` returns
  only some of the reports that match, and when any tool says that its result is not complete.
- R and Julia clients: a server address that redirects with HTTP 301 or 302 works, as in Python.
- Python, R and Julia clients: the version is now 0.1.1. It had stayed at 0.1.0, so `pip install`
  kept the old code; the Python README gives the command that updates it. Stata is 0.6.6.
- Chat: **Figure check** marks a correct change in a count published in thousands ("rose by
  33,800", "33.8 thousand") as computed. The days of dates, the table numbers inside links and
  index bases (2002=100) are no longer checked as figures, nor take the place of real ones.
- Website: when the data of the Pulse page cannot be refreshed, the
  household inflation page keeps the index refreshed in the same build.
- Privacy page: it now says that some public source files are kept across restarts of the server.
