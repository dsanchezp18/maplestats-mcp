### Added

- Website: Pulse now covers Canada, the ten provinces and the three territories on one page,
  in English and French. A picker switches between Canada, a province and a territory; each
  province has six Statistics Canada series as tiles with sparklines (unemployment rate,
  employment, CPI, average hourly wage, housing starts and population), a side-by-side table
  with Canada and five bar charts. The territories have their own series, because Statistics
  Canada publishes them differently: the Labour Force Survey as three-month moving averages,
  the CPI for the capital city, and average weekly earnings from the payroll survey. Figures a
  geography does not have (real GDP, housing starts for the territories, the policy rate and
  the dollar) show as greyed tiles that link to a coverage table saying what each geography
  publishes and why. Every figure is fetched through `wds_get_data_from_vectors` by
  `scripts/capture_cases.py pulse_provincial pulse_territorial`, which the Website workflow
  re-records beside the Pulse data. The address of the separate provincial page now sends
  visitors to Pulse.
