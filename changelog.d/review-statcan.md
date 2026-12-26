### Fixed

- StatCan's quarterly population (17-10-0009) and non-permanent residents (17-10-0121) had
  null year-over-year and annual changes: StatCan files both as "Occasional Daily". Transforms
  now compare each quarter with the one a year before, and `context.frequency` says "Quarterly",
  with StatCan's own label in a note.
- `reproduce_code` for a whole StatCan table with `members` kept no row when the file writes a
  code after the name ("Colon and rectum [C18.0-C18.9, C19.9, C20.9, C26.0]"), and stopped on a
  column whose name ends with a space. Names now match with or without the code, in English or
  French, and an unknown dimension or member is refused.
- The scripts that rebuild a StatCan table through WDS write the same columns as StatCan's file
  when the first dimension is not called "Geography" (17-10-0022) and when members have a code
  (36-10-0434).
- `wds_query_table` said that a 2021 Census table (98-10) did not match its own dimensions. It now
  says that census files have another layout, and which tools read them.
- `statcan_pumf_tabulate`: Labour Force Survey files that call the variable SEX (2006 and 2010, for
  example) get standard errors and quality bands; when a survey's method cannot run, the note names
  what is missing.
- `statcan_pumf_tabulate`: a mean or total of the Census file's dwelling value or shelter cost says
  that it counts each household once per member, and which filter gives one record per household.
- `statcan_census_profile_get_data` gave every value the release date of the first. Each value has
  its own `release_date`.
- `cimt_get_trade` with `annualize` says when the latest year is not complete, and how many months
  each row sums (`months_covered`). It also says that StatCan's service sums whole calendar years
  whatever months are asked for.
- `cimt_get_province_breakdown` described imports as exports. Its note now says that imports are by
  province of clearance.
- `statcan_sdg_get_indicator_data` returns the indicator's name and unit (`indicator_name`,
  `units`).
- `statcan_indicators_get_indicators` no longer returns HTML tags inside three values (terms of
  trade and the two capital stocks).
- The Python, R, Julia and Stata scripts of `reproduce_code` with `frequency` treat the ends and the
  gaps of weekly and daily series as the tool does. The last year of a weekly Bank of Canada series
  was missing in the script, and a period with a long gap had a figure.

### Changed

- `statcan_pumf_tabulate` refuses a filter code that neither the codebook nor the file has, and
  lists the valid ones. It returned an empty table, or a total without that group.
- `statcan_census_profile_get_data`: the result's own `release_date` is null when its values came
  out on different days.
