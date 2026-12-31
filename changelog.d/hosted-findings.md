### Fixed

- `cmhc_get_table_options` and `cmhc_get_table_data` with `lang="fr"` and an
  English category name return the French "no such table" error again, not an
  internal `KeyError` that read as an outage and skipped the nearest-category
  fallback.
- `telecom_get_quarterly_trends` refuses a `metric` or `measure` the sheet does not
  hold, listing the valid ones, instead of returning an empty result.
- `telecom_get_plan_prices` states `price_unit`, and gives `region="combined"` (not
  `"national"`) on province and group rows; `telecom_get_quarterly_trends` states in
  `units` what the CRTC workbook says about units.
- `data_search`: French questions on rental vacancy rates and rents list CMHC's
  primary rental market before seniors' housing.
- `osfi_get_data` sets `flag` on a monthly total whose newest month has far fewer
  filers than the month before.
