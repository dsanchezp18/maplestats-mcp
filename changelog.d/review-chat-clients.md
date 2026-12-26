### Changed

- Python, R, Julia and Stata clients, and `reproduce_workbook`: a field of an inner list that
  has the same name as an outer field is prefixed with its list
  (`co_applicants_institution`). It used to replace the outer value: an award paid to one
  university was shown under another. The clients also warn when the outer figures repeat on
  several rows.

### Fixed

- The same clients and `reproduce_workbook` read a result's own `rows` first. The latest
  value of a series (`last_n=1`) came back as the list that describes the series, with no
  value and no warning.
- Stata client 0.6.3: a period with two ends keeps `ref_period_span`, and the server's notes
  on each series go to the dataset's notes, with the one on a July-to-June year in red.
- Stata client 0.6.3: `all` reads every name the tools use for the count of matches
  (`number_matched`, `total_candidates`...) and says so when a tool gives none.
- Chat: a suppressed or missing value is written with its status, not drawn as a bar of 0.
