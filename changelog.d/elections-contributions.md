### Added

- `elections_financial_returns_search_contributions`: Elections Canada's public register
  of political contributions as each recipient filed it (contributions to a registered
  party, candidate, riding association, leadership or nomination contestant), read from the
  portal's own search in English or French. Filters by recipient type, party (named in
  either language, so "Parti conservateur" and "Conservative" both work), candidate or
  contestant name, words of the recipient's name, contributor name, contributor province,
  type of contributor, monetary or non-monetary, amount range, date range and return
  status; newest first, paged, with the portal's own count. Names match whole words, and a
  last name is compared with the last name only (the portal matches by first letters, so
  a first name that is another person's last name came back too).
  A search needs a name or both dates. A contributor name also needs a candidate's name, a
  party or both dates, because only those reach the portal (words of the recipient's name
  are applied to the rows afterwards and narrow nothing). Unless a candidate's name or a
  party is given, the dates may span at most 366 days; a contributor name does not lift
  that. A search over 10,000 contributions is refused with the count, since the portal's
  export always carries every row. Amounts are read in each language's own format (English
  `4394.78`, French `4394,78`) and the amount range is sent in the format each form
  accepts, so the same search gives the same totals in both languages. The fiscal year or
  event date is a date, or the year alone when that is all the register gives, and rows
  with neither are counted in the result's limits.
  Rows are contributions as filed: a contributor name can belong to several people and one
  person can appear under several spellings, so the rows for a name are not one person's
  donations. Contributor names, cities and provinces are returned; the postal code the
  register shows is dropped when the rows are read and is never returned or cached.
- `elections_financial_returns_summarize_contributions`: dollars and number of
  contributions of one such search by recipient, party, year, contributor province,
  contributor type or financial report, from the rows read only, with how many rows the
  totals cover. A party's quarterly and annual returns list the same contribution, so a
  total is left empty (null) wherever the rows come from more than one kind of return, for
  a group and for all the rows together, rather than shown as a sum that counts it twice;
  `group_by="financial_report"` gives each return's own total.
