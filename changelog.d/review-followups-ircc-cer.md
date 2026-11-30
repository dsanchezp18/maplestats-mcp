### Fixed

- `cer_query_file`: a file with a Year column and a Month (or Mois) column and no Date column
  now filters and orders on year and month together. `start="2024-06"`, `end="2024-08"`
  returns June to August; it returned all twelve months of 2024 because each row was a
  whole-year span, and "the most recent rows" were the last lines of the file. The month can
  be a number or an English or French name. When rows have only a year and `start` or `end`
  is finer than a year, `provenance.limits` now says how many whole-year rows are returned.
- `ircc_monthly_query`: the note on partial periods now says "has rows for 7 of 12 months"
  instead of asserting that the other months are missing (IRCC may omit a month with no
  counts), and lists the newest partial periods first, so the latest period is always named
  when more than five are partial. Rows with a month or quarter cell that cannot be read
  ("Total") are counted in the note when they are summed into a year or quarter. A
  cell such as "Q1 Total" is no longer read as the first quarter: a quarter cell must be a
  quarter, with a year before or after it at most. The note on rows with no readable period
  says they are summed into rows whose period is null (one per dimension combination), not
  one row.
- `ircc_processing_get_time`: "Between 1 year and 6 months" and "Entre 1 an et 6 mois" are
  ranges (6 months, the upper bound), not 18 months. A step or phase number before a figure
  with a space in it ("Step 2 100 days", "Étape 2 100 jours") is no longer joined to it: the
  time is 100 days, not 2,100. `amount` and `unit` are now described in the response
  schema: a range gives its upper bound and a compound time ("1 year 6 months", "1 month and
  15 days") the sum in the finest unit written.
- `ircc_list_express_entry_rounds`, `ircc_get_express_entry_round` and
  `ircc_get_latest_express_entry_round`: a feed of the wrong shape (`{"rounds": null}`, or a
  round that is not an object) is now the typed upstream error, not an internal error.
