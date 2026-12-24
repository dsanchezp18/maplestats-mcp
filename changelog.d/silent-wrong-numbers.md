### Fixed

- `aggregation="sum"` is refused for a rate, a percentage, an index or a series at annual
  rates, in the transforms of the `wds_`, `sdmx_` and `boc_` data tools and in `calc_`
  tools. Four quarters of GDP at annual rates used to add up to four times the year's GDP.
- Daily and weekly data: a sum with a missing value inside, and any period with a long hole,
  are null instead of a figure that leaves part of the period out. An index needs data
  that reach both ends of its base period.
- A percent change of a rate is still computed in percentage points when StatCan's list of
  units cannot be read.
- `statcan_pumf_tabulate`: means leave out codes labelled "Not available" or "Unknown", as
  they did "Not stated".
- `wds_query_series`: the example query counts the values behind each yearly average, so a
  part year shows.
