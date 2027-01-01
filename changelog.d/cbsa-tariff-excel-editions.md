### Fixed

- `cbsa_tariff_list_editions`, `cbsa_tariff_lookup` and `cbsa_tariff_search` no
  longer skip editions that CBSA posts without an Access zip (T2026-3 and
  T2027), which returned the older rates as current. They are read from the
  Excel file; `excel_url` is new and `access_zip_url` is null for them. CBSA's Excel cuts
  very long descriptions, which `provenance.limits` says.
