### Added

- `statcan_pumf_get_codebook`: `implied_decimals`, the decimals a Labour Force Survey
  microdata file leaves out of its wages and hours.

### Changed

- `statcan_pumf_tabulate`: means of Labour Force Survey wages and hours come out in dollars and
  hours. They were in cents and tenths of an hour, with a note: **do not divide them again**.

### Fixed

- `statcan_pumf_tabulate`: the mean of a 2021 Census income variable or dwelling value left in
  88888888 (not available) and 99999999 (not applicable), which the codebook files do not
  label, so mean total income came out near $20 million. It is now $46,535 for women+ and
  $62,505 for men+, against $46,560 and $62,650 in the Census Profile.
- `statcan_pumf_tabulate`: a blank field is labelled ("Not applicable") and `filters` takes
  `"blank"`, the code the Labour Force Survey codebook gives it; it matched nothing before.
- `minimum_wage_get_rates`: Saskatchewan's rate in force is $15.70, not $15.35. Employment and
  Social Development Canada's file lacks six rates (Prince Edward Island April 2024, New
  Brunswick April 2009, Ontario, Manitoba and Saskatchewan October 2023, Saskatchewan October
  2026) and dates British Columbia's $17.85 a year late (June 2025). Each now comes from the
  jurisdiction's own page, named in `source_url`.
