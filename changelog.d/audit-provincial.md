### Fixed

- `ab_wildfire_get_fire_danger` and `ab_wildfire_summarize_fire_danger`: a rating more
  than three days old is now said to be old, and `provenance.as_of` is the rating's own
  time instead of the layer's last edit (ratings from 1 November read as current on 30
  December).
- Transit: a feed whose agency name is published as `NA` is named from its feed id.
- `ab_opendata_get_population_projection`: `areas` is empty for Alberta instead of
  listing the scenario sheets.
- `arcgis_hub_query_feature_layer`: date fields are ISO 8601 UTC text instead of epoch
  milliseconds.
- `petrinex_search_wells`: `query` with `jurisdiction="SK"` is refused with the fields
  to use instead, since Saskatchewan's file has no well names.
- `bc_env_list_streamflow_gauges`: the station list is cached for 6 hours instead of 15
  minutes, so the 66 to 70 second read is rarer.
- `nwt_stats_search_files`: a search of every topic reads three pages at a time and
  stops after two outages, so it no longer opens the breaker for the other NWT tools.
- ISQ outage errors point to Statistics Canada's population tables only for population
  and migration questions.
