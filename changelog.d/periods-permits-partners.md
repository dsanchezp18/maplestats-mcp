### Added

- `ircc_monthly_*`: study and work permits held on December 31 of each year since 2000, by
  province and study level, program or census metropolitan area, or by country of
  citizenship (8 IRCC tables published only as Excel files; `query='year_end'` lists them).
  Totals are the ones IRCC publishes, not sums of rounded cells.
- StatCan series: `ref_period_span`, and a reading note, for periods with two ends. Table
  17-10-0021-01's value dated 2025 is July 2025 to June 2026 (2025/2026); only the
  first year was shown.

### Fixed

- `cimt_*`: countries are named in English and French, and can be asked for by name, while
  StatCan's own country list is blocked. 225 trading partners are stored; before, a reply
  showed codes such as 553 for China. Two-letter codes (KR, NZ, UK) work too, and a short
  code that is not known is refused instead of being matched inside another name.
