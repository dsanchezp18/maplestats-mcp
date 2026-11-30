### Fixed

- `phac_infobase_query`, `phac_infobase_describe_dataset`: a school or fiscal year written
  with a two-digit suffix was read as a month, so in `csads_trends` "2011-12" was dated
  December 2011 while "2012-13" was dated January 2012, and the order of the rows and the
  `start`/`end` filter disagreed from one year to the next. A date cell is now read as a
  period with a first and last day. "2012-13" and "2014-15" are the two calendar years they
  name, starting on 1 January of the first; "2011-12" is those two years in a date column
  named like a school or fiscal year (School Year, Fiscal Year, Année scolaire, Exercice)
  and stays December 2011 in any other column. "2017-2019", "2017 to 2019", "2017 à 2019",
  "2017–2019" (en or em dash) and "2023/24" are multi-year periods, starting on 1 January
  of the first year. `start` and `end` keep a row when its period starts inside the range
  (so `start="2018", end="2018"` does not return a "2017-2019" row), rows are ordered by the
  first day of their period (rows without a date first, ties in file order), and a bound
  typed `YYYY-MM` is still always a month. Digits are 0-9 only, so a cell written with
  full-width digits has no date, and a day-first date (30-08-2025) needs a year from 1800
  to 2100.
- `phac_infobase_query`, `phac_infobase_describe_dataset`: a dataset with two date columns
  (`health_of_people_in_canada`: `SingleYear_TimeFrame`, then `MultiYear_TimeFrame`) dated each
  row from the first column only, so a row holding just a multi-year value ("2017-2019") was
  dropped when `start` or `end` was given and sorted as the oldest otherwise. A row now takes
  the date of the first date column, in catalogue order, whose cell is not blank and reads as a
  date, so it is found when the first year of its period is in range. `date_start` and
  `date_end` follow the same row dates and are first days; their descriptions now say so.
- `reproduce_code`: the Python, R, Julia and Stata scripts for those two tools read dates by
  the same rules and keep the same rows as the tool, including school years, multi-year
  periods, the second date column and `start`/`end` bounds. The R and Julia scripts no longer
  read a day-first date with year 0000 as a date, and none of the four stops on a cell written
  with full-width digits.
