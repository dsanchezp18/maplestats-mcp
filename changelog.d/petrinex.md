### Added

- New `petrinex` module: Petrinex's public oil and gas data for Alberta and Saskatchewan,
  from its documented public-data API (`www.petrinex.gov.ab.ca/publicdata/API/Files`, no
  login; checked live 2026-11-29). `petrinex_list_files` gives the months published (the
  current production year and the four before it: 2022-01 to 2026-10 on that date) and
  the registers, with the rows and sizes of each;
  `petrinex_get_volumes` returns monthly conventional volumetrics by reporting facility,
  activity, product and well (gas in e3m3, liquids in m3, sulphur in tonnes), filtered
  by facility ID or name, facility type, operator ID or name, product (`oil`, `gas` or a
  code), activity, well UWI or legal location, with totals by product and each row's
  submission date; `petrinex_summarize_production` sums production by product,
  operator, facility, facility type or activity, largest first (activity `PROD`, the
  production reported at batteries and gathering systems, by default);
  `petrinex_search_facilities` and `petrinex_search_wells` search the nightly registers
  of about 163,000 facilities and 315,000 well-to-facility links by name, ID, type,
  operator, status, legal location or UWI; with both provinces the limit is shared
  between them, so Saskatchewan's rows are not crowded out by Alberta's.
  Every file is one whole download (a zip of a zip of a CSV; the host ignores `Range`
  and refuses `HEAD`), so files are read one at a time through the module's limiter
  (one request every two seconds) and a host lock, never in parallel and never by
  range. A call reads at most three monthly files; one that cannot finish inside its time
  ceiling is refused whole, never returned as totals over part of the period. The shared
  40 MB file cap and 200,000-byte response budget are used as they stand: Alberta's
  66.8 MB well infrastructure file is over the cap and is not read (`petrinex_list_files`
  says so and gives its URL), and the other registers no tool needs are listed, not read.
  No month is ever final (a share of rows is amended after the month after production,
  and the result says how many); masked (`***`) and blank volumes are never summed or
  turned into zeros; the public files leave out oil sands plants, waste plants and
  protected facilities, so totals are not provincial production. Totals are listed per
  activity and product (production, receipts and dispositions are never added to one
  another), and opening and closing inventories, which are stocks, are listed month by
  month and never added across months; a ranking across products says it ranks across
  units. A `facility_id` shorter than the 7-character identifier is refused, and one that
  matches several facilities (1,814 Alberta identifiers are shared by two IDs, such as a
  battery and a compressor station) is refused with the IDs listed. A file with a row
  shorter than its header is refused, and a file found damaged while it is read is dropped
  from the cache. Each download is cut off at the time left on the call. Reconciled with Statistics Canada tables 25-10-0086-01 (gas) and 25-10-0063-01
  (crude oil) for three recent months: Saskatchewan gas and oil, Alberta oil and
  condensate are within 1% of them and Alberta gas within 6% (the public file's
  exclusions explain the gap).
  Petrinex's terms (`petrinex.ca/terms`: the material is Government of Alberta
  property, free for non-commercial use with Crown copyright acknowledged, and consent
  must be arranged first for commercial use) are in every result's `provenance.licence`
  (`commercial_use` is `not_allowed`) and caveat, and in the module description.
  `www.petrinex.gov.ab.ca` and `www.petrinex.ca` publish no `robots.txt` (both answer
  404). British Columbia and Manitoba have code reports only, no volumes, so any
  province other than `AB` or `SK` is refused.
