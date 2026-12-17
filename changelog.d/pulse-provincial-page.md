### Added

- Website: a Pulse provincial page, in English and French, the provincial counterpart of
  Pulse. For each of the ten provinces it shows six Statistics Canada series as tiles with
  sparklines (unemployment rate, employment, CPI, average hourly wage, housing starts and
  population), a province selector, a side-by-side table with Canada, five bar charts
  comparing the provinces, and each figure's table, vector and release date. Every figure is
  fetched through `wds_get_data_from_vectors` by `scripts/capture_cases.py pulse_provincial`,
  which the Website workflow now re-records beside the Pulse data.
