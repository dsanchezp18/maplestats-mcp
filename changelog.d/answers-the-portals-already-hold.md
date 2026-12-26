### Added

- `worldbank_get_canada_profile`: the World Bank's country metadata for Canada
  (latest census, national accounts reference year, IMF data dissemination
  standard and about 20 other fields).

### Fixed

- `ircc_monthly_query`: answers from the permanent resident tables now carry
  IRCC's own province and Canada totals in `published_totals`. Its CSV files
  suppress small counts, so a sum of their rows fell short: 51,515 for Alberta
  in 2025 where IRCC publishes 51,620.
- `ckan_get_dataset` and `ckan_search_datasets`: Ontario datasets now name the
  branch that maintains them.
- `opendatasoft_vancouver_get_dataset`: now gives the City team responsible for
  the dataset (`data_team`) and its owner.
