### Fixed

- R and Julia clients: `maple_alberta(lang = "fr")` returned only the newest
  page of a large table; pages are now followed by the row counts.
- R client: `maple_code()` on OSFI, IRCC and CRTC queries lost the names of the
  conditions applied locally.
- Python client: `.code()` did not say that `tail()` and `between()` were left
  out of CMHC, Alberta, CRTC and IRCC scripts; `ms.quebec(lang="en")` was
  ignored.
- R, Python and Julia clients: `institution="all"` with a latest-n keeps the
  latest periods of each institution; a bound that keeps part of an IRCC year or
  quarter is refused; OSFI periods published twice are warned of.
