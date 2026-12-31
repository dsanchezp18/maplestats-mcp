### Added

- `statcan_daily_get_chart_data` reads the data tables behind the charts of
  The Daily and StatCan articles. Article pages behind StatCan's bot check return
  the citation and ask for a browser (refs #567).
- `plan_query` has a route for wages by education level: 14-10-0443, LFS and CIS
  microdata, census income tables and a published chart (#564).

### Fixed

- `statcan_pumf_list_files` gives checked ZIP links for the Canadian Income Survey
  (72M0003X) and the 2021 Census individuals file (98M0001X) while StatCan's
  product pages are blocked, and `statcan_pumf_search` lists them (#562).
