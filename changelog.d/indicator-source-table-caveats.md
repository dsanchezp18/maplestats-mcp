### Fixed

- `statcan_indicators_get_indicators` results now carry the fitness caveats of each
  indicator's source table. The caveat rules matched a table only when it was named in the
  call's arguments or in a result's `product_id`; the indicators feed names it as
  `source_table` (`"14100287"`), so an LFS headline such as Alberta's unemployment rate came
  back without the sampling-variability note. Found in the ChatGPT review recording on
  2026-11-30.
