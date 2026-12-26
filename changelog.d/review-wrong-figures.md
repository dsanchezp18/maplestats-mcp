### Added

- `pbo_get_publication`: tables carry `units`, the unit of each column as the Parliamentary
  Budget Officer publishes it ("$ millions"). A cost of $19,353 million read as 19,353.
- `statcan_pumf_tabulate`: `statistic="total"` with `value_variable` returns the weighted sum
  of that variable (total income, total hours). It used to return the number of people under
  the variable's name. `share` refuses `value_variable`.

### Changed

- `transit_get_stop_departures` leaves out arrivals nobody can board, a trip's last stop or
  a drop-off-only stop, and says how many. A terminus listed every train twice, once coming
  in and once going out.

### Fixed

- `ckan_datastore_aggregate`: numbers stored as text with a decimal comma or thousands
  separators ("9743,14", "1 234,50", "1,234.56") are read; Laval's contracts summed to half
  their value. Cells that cannot be read are counted on every portal, and "1,234", a thousand
  in English and a decimal in French, is never guessed.
- `nrcan_minerals_get_production`, 1990 to 2014: values written with unquoted thousands
  separators are read whole. The nonmetals total for 2008 came back as 19, not 19,375,536.
- `cer_query_file`: the "Week End" column of the weekly refinery files is read as a date, so
  the latest rows are the latest weeks and not those of January 1990. A column of month/day
  dates is read in the order its own values settle.
- `nfd_query_table`: sums name the provinces with no figure in a summed year.
- `statcan_indicators_get_indicators`: a fall that StatCan shows only with a down arrow has
  its minus sign.
- `ons_get_indicator` and `ons_get_series`: the unemployment, employment and inactivity rates
  and vacancies are three-month averages labelled by their middle month, not their last.
- Spreadsheets read by `nl_stats_`, `bc_stats_`, `mb_stats_`, `ckan_`, `arcgis_hub_` and the
  other file readers give a percentage as shown ("14.7%"), not as the stored fraction (0.147).
