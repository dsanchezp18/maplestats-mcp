### Changed

- Python, R, Julia and Stata clients, and `reproduce_workbook`: a field of an inner list that
  has the same name as an outer field is prefixed with its list
  (`co_applicants_institution`). It used to replace the outer value: an award paid to one
  university was shown under another. The clients also warn when the outer figures repeat on
  several rows.

### Fixed

- The same clients and `reproduce_workbook` read the list a result names as its data (`rows`,
  `records`...) before a longer one. The latest value of a series, or a short result, came back
  as the list that describes it, with no warning. A sheet read by `bc_stats_read_file` and its
  like gives its rows, not the list of sheets.
- Stata client 0.6.3: a period with two ends keeps `ref_period_span`, and the server's notes
  on each series go to the dataset's notes, with the one on a July-to-June year in red.
- Stata client 0.6.3: `all` reads every name the tools use for the count of matches
  (`number_matched`, `total_candidates`...) and says so when a tool gives none.
- Chat: a suppressed or missing value is written with its status, not drawn as a bar of 0.
- Stata client 0.6.3, from its own review: without `to()`, periods after today load (projection
  tables gave 2 years of 51); `merge` asks for every period in memory; a suppressed value says so;
  a period without data is error 2000 and keeps the data in memory; and long `merge` stops when
  the geography in memory is a number with labels, instead of giving every place one place's values.
