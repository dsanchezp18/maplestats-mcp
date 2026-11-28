### Fixed

- `ab_opendata_` budget sheets: a line item whose label starts with a header word ("Fiscal
  balance", "Civil service") and whose figures are whole numbers from 1900 to 2100 was read as
  a row of years and dropped from the table. A label with header wording now makes a row a
  header only when its years follow one another, as they do in a real year row.
- `cihi_get_indicator_data`: the time frame's month is read only beside a year ("March 2024",
  "Mar 31, 2024", "janv. 2024"). A word such as "may" or "mar" in a note no longer counts as a
  month when the newest rows are chosen.
- `wds_query_table`: when the table is read by WDS coordinate, the limits now say that a slice
  too large for the row cap is refused only after its rows are read or when the time budget
  runs out.
