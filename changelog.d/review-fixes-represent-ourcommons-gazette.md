### Fixed

- `represent_search_representatives`: a federal party abbreviation (`CPC`, `PCC`, `LPC`, `PLC`) is
  now searched in the House of Commons only. It used to match "Conservative" or "Liberal" as a
  substring in every legislature, so `CPC` also returned members of the Progressive Conservative
  Party of Ontario and the United Conservative Party, and `LPC` every provincial Liberal party, all
  labelled as federal matches. Combining one of these with `level` provincial or municipal, or
  with a set other than `house-of-commons`, now fails with an error that names the scope given. The
  French words `conservateur` and `parti conservateur` read the House of Commons only when no
  `level` or `representative_set` is given (with a note saying so); with a provincial or municipal
  scope they stay a substring search of that scope, so "Parti conservateur du Québec" is still
  found. A plain word such as `Conservative` is still a substring search across every legislature.
  The tool description now says which abbreviations are federal-only.
- `competition_bureau_search_mergers`: the party filter now matches whole words, with accents and
  case ignored on both sides, not substrings. `TD` used to match every review with a "Ltd."
  company (most of both reports) and inflated `total_matched` and `outcome_counts`; it now finds
  only reviews with a party named TD. Punctuation such as "Ltd." and "&" is read as a word break,
  and "Societe" finds "Société". A prefix such as "Brookf" no longer matches, and the tool
  description says so. A `party` made only of punctuation is refused instead of matching every
  review.
- `ourcommons_list_expenditure_reports`, `ourcommons_get_member_expenditures` and
  `ourcommons_get_member_expenditure_details`: a maintenance or error page served with HTTP 200
  in place of the report list, a quarter page, a summary file or a detail file is no longer kept
  for six hours. The page or file is checked before it is stored, so the tools recover as soon as
  the site does, and a file that is not the expected CSV raises an upstream error where a non-numeric
  amount used to raise a bare `ValueError`. A member's detail lines are now found when the quarter
  page and the summary spell the name or constituency a little differently (HTML entities,
  composed or decomposed accents, typographic apostrophes and dashes); before, such a member came
  back with empty travel, hospitality and contract lists beside non-zero totals. When no page row
  matches a member whose totals are not zero, the result's `provenance.coverage` now says the
  lines could not be read.
- `ourcommons_list_members`, `ourcommons_get_member_roles`, `ourcommons_get_party_standings` and
  `ourcommons_get_ministry`: a response with HTTP 200 that is not XML (an outage or maintenance
  page) is now an upstream error. It used to raise "not found", which said the member or list did
  not exist.
- `gazette_get_notice`: the last notice on a section page no longer picks up the footer and
  navigation text ("Contact us", "Departments and agencies"), or the Canada.ca page-details block
  inside the main content ("Report a problem on this page", "Date modified: ..."); the text ends
  at the end of the notice. A list item or table cell that wraps a paragraph or a sub-list is no
  longer printed twice, and its parts are no longer run together: each paragraph, sub-item or cell
  paragraph is its own line ("Item one", "(a) sub one", "Cell para 1", "Cell para 2"), whether
  the link points at one notice or at the whole page. A line break inside a paragraph reads as a
  space, and a comma after a bold name stays attached to it.
- `gazette_get_issue`: an issue page with no notice links (a maintenance page served with HTTP 200)
  is now an upstream error that is not cached. It used to come back as an issue with no notices
  and stay for 24 hours. Reading an issue's index page with `gazette_get_notice` first no longer
  leaves an unchecked copy for `gazette_get_issue` to fail on.
- `disclosure_search_contracts`, `disclosure_search_grants`, `disclosure_search_travel`,
  `disclosure_search_hospitality` and `disclosure_summarize`: a value range, a sort by value or a
  summary no longer adds every later page to the cached copy of the first page. The cached entry
  had grown to every matching row (up to 100,000) while the cache counted one page, so the cache
  memory limit did not bound it.
