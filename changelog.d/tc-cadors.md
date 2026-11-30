### Added

- `tc_cadors` module: Transport Canada's CADORS (Civil Aviation Daily Occurrence
  Reporting System) open files, about 409,000 aviation incidents and accidents since
  the 1990s. `tc_cadors_search_occurrences` filters by date, province, Transport
  Canada region, aerodrome (identifier or name), operator, aircraft make, model and
  registration, event type and category, newest first by date and UTC time (an
  occurrence with no date comes last either way); `tc_cadors_get_occurrence` returns
  one CADORS number with its aircraft, events and categories (an unknown number is
  answered after the occurrence file alone); `tc_cadors_count_occurrences` counts
  distinct CADORS numbers by year, month, province, region, aerodrome, event type or
  category. Two of the five files are 99 and 92 MB and none is in date order, so each
  is downloaded whole to the server's disk once per daily build (one file at a time,
  within the shared rate limit, resuming a dropped connection from the last byte under
  the file's ETag), converted to Parquet (about 20 MB for all five) and queried from
  there: nothing is held in the shared download cache, a warm query takes a fraction
  of a second, and a download that runs out of a call's time is resumed by the next
  call, the last complete build answering meanwhile with a note. No result is built from
  part of a file, and the files of one result are of one daily build (or, when the host
  left one file behind for hours, both dates are stated), each file's Last-Modified and
  URL listed in the result. Results carry
  Transport Canada's caveat that reports are preliminary and subject to change, the
  dates the file spans and the month from which recent counts are still filling in.
  The files hold no narrative, so there is no search of report text. A hosted
  deployment sets `MAPLE_TC_CADORS_CACHE_DIR` to a persistent volume, or each restart
  downloads the files again.
