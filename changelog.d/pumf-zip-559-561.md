### Fixed

- `statcan_pumf_*`: a ZIP address that does not exist is now reported as not found
  (HTTP 404) instead of the source being down.
- `statcan_pumf_*`: ZIP members compressed with Deflate64 (method 9) are read, so
  the CIS 2017 file works. This adds the `inflate64` dependency (LGPL-2.1-or-later).
- `statcan_pumf_*`: Stata layouts without labels are parsed, so the 2016 Census
  individuals file has column positions and can be tabulated.
