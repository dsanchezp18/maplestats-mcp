### Added

- Provincial public-sector salary disclosures (`salary_*`, new module
  `salary_disclosure`), starting with British Columbia's "Other Employees"
  schedule of employees paid $75,000 or more, FYE2007 to FYE2026 (201,486 rows,
  BC Data Catalogue, Open Government Licence - British Columbia).
  `salary_list_disclosures` lists the fiscal-year files, `salary_search` finds
  rows by name, position title, inferred role category, fiscal year and pay
  range (`include_names=false` returns the rows without names, and refuses a
  name filter), and `salary_summarize` gives count, total, median, mean,
  minimum and maximum pay by fiscal year, role category or both, or the salary
  distribution in bands (`group_by="salary_band"` or
  `"fiscal_year_and_salary_band"`, `band_width` 1,000 to 100,000, default
  10,000; bands start at multiples of the width, so $75,000 is in
  $70,000-$80,000). The role category
  (`inferred_category`) is MapleStats' grouping of position titles by keyword
  rules, not a classification BC publishes. Results say that the $75,000
  threshold is nominal and never indexed, that the files have no ministry
  field and that FYE2007-2008 have no titles. Other provinces are added as
  entries of the `jurisdiction` argument.
