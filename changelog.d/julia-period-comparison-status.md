### Fixed

- Julia client: a year, month or quarter compared with `ref_date` in TidierData's `@filter` or in
  a function, such as `ref_date >= "2024-Q1"`, was compared as text and kept the wrong rows. It is
  now compared by its days, as in `filter("ref_date" => >=("2024-Q1"))`, and text that is not a
  period is an error.
- Julia client: a value withheld for confidentiality had the status "normal"; `status` now gives
  the reason, as in the R and Python clients.
