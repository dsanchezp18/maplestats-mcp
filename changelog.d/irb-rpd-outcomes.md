### Added

- New `irb` module: Immigration and Refugee Board of Canada, Refugee Protection Division.
  `irb_get_rpd_outcomes` returns refugee claims by country of alleged persecution and
  calendar year from 2013 (referred, accepted, rejected, abandoned, withdrawn and other,
  total finalized, pending), by country name in English or French or ISO code, with an
  acceptance rate labelled with its formula and totals that say which quarters they
  cover; the current year is named as a partial year. The default source is the IRB's own
  yearly web tables, the only place with those outcomes. They fall under the IRB's
  non-commercial terms (commercial redistribution needs the Government of Canada's
  permission), which every result, the module description and the tool descriptions
  state. `table="decisions"` reads the IRB's open-data files on open.canada.ca
  (positive, negative, other) as of a snapshot quarter, under the Open Government
  Licence - Canada and a coverage of their own (every decision rendered since 2013),
  which those results state. `irb_list_quarters` lists the years, the
  current year's coverage and the snapshot files with their dates.
- A "--" in the IRB's tables is a number the IRB withheld: every value under 20 and,
  so that a hidden value cannot be worked out from a total, sometimes the next-lowest
  value, which can be 20 or more. It stays null with "--" in `markers`, never 0 or
  any other number, and a total that would need it is left null.
- Decisions line up with claims as follows: positive and negative are the yearly tables'
  accepted and rejected (to within a few cases from 2020, widely apart for 2013 to
  2019, because the files count every decision rendered since 2013 and the tables only
  claims referred on or after 2012-12-15), and only other differs from abandoned
  plus withdrawn and other.
- Rows the IRB does not tie to a state (Stateless, Unknown, Blank, England, Northern
  Ireland, UK protected person, Nevis, Yugoslavia) match by their English or their
  French label, on either language's page or file.
- Dataset lookups and file downloads from open.canada.ca are paced with the buckets
  `ckan_read_resource` uses for that host, which has a 20-second crawl delay.
