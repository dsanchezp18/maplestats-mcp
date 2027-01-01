### Fixed

- `senate_list_votes`, `senate_get_vote`: when the Senate's site sends its votes pages
  to its own "Unexpected error" page (a 303, seen since December 31, 2026), the tools now
  say that the source is down, instead of reporting an unexpected HTTP 303. The live smoke
  tests report it as skipped, not failed.
- `aer_get_well_licence_archive_link`: when a ZIP of this year or last year is not there,
  the note now names the months AER has posted, read from its ST1 page, or says that the
  yearly ZIP has replaced the monthly ones. In early January the year just ended has only
  monthly files, and the tool said there was no file.
