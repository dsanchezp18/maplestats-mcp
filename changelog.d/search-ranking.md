### Fixed

- `data_search`: a series is matched on the other name its publisher states for
  it, so "policy rate" and "taux directeur" now find the Bank of Canada's target
  for the overnight rate (V39079). Charts published with a Bank report or speech
  rank below the series still updated.
- The `find_and_cite_dataset` prompt and the MapleStats skill no longer point to
  the retired `statcan_reference_` tools; they name `data_search` and
  `statcan_concepts_`.
- `data_search`: unemployment, employment and participation rate questions list
  the Labour Force Survey tables 14-10-0287 and 14-10-0017, and a table found
  both by StatCan's table search and by SDMX is shown as the StatCan table.
- `ab_wildfire_summarize_fire_danger`: the coverage note no longer states a
  fixed count of 807 rating polygons.
- Calling a retired `cwfis_` tool says why it is gone and what to use instead.
