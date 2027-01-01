### Added

- `reproduce_code` writes two more languages: `spss`, syntax for IBM SPSS Statistics
  and the free GNU PSPP (downloads with curl; delimited UTF-8 text and StatCan full
  table ZIPs, Excel on SPSS only), and `matlab`, one script for MATLAB and GNU Octave
  (delimited text, ZIP and simple JSON). Tested on PSPP 2.0.0, SPSS 25 and Octave
  8.4.0; not run on MATLAB.
- The `scripts[].language` field of `reproduce_code` and `wds_get_full_table_download`
  gains the values `spss` and `matlab` (the latter tool still returns only Python).
