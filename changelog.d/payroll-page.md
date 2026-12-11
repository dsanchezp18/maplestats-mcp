### Added

- Website: a Payroll page (`payroll.html`, English and French), a dashboard of
  British Columbia public service pay from FYE2007 on, drawn from recorded
  `salary_summarize`, `salary_search` and `wds_get_data_from_vectors` calls
  (`scripts/capture_cases.py payroll`). Pick a fiscal year and dollars as paid
  or in latest-year dollars; it shows headcount, pay, salary bands, role
  categories, the role mix over time and the count above the $75,000 bar raised
  with British Columbia's CPI. Its employee search asks the server live with
  `include_names=false`, so names never reach the page.
