### Fixed

- Python client: `ms.cmhc()` dated quarters such as "2026/Q3", and French abbreviations such as
  "févr. 1990", as January. Periods are now dated in every form CMHC writes, and a form not known
  stays text. The R and Julia clients, which left quarters, years and "Oct 2026" as text, date
  them too.
- R client: `slice_tail()` and `tail()` on `maple_download()` returned the oldest periods. They
  keep the latest periods of each series, as on `maple_table()`.
- Julia client: a quarter in a condition on `ref_date`, such as `>=("2024-Q1")`, was compared as
  text with the rows and kept the wrong ones; `!=` and `in` ignored years, months and quarters.
- R and Python clients: a value withheld for confidentiality had the status "normal"; `status` now
  gives the reason.
