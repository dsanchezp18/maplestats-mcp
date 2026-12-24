### Fixed

- Tools read a value sent in another form instead of refusing it: `"v41690973"` for a
  vector, a table number or census code as a whole number, and a single value where a list
  is expected (`coordinates`, `vector_ids`, `geography_codes`, `members`).
- `calc_ratio`, `calc_rank`, `calc_cagr` and `calc_count_changes`: a series takes
  `"v41690973"` and a whole-number `product_id`, reads `vector` as `vector_id` and
  `table_id` as `product_id`, and names an unknown key instead of dropping it.
- `call_tool` reads `table_id` as `product_id` on the `wds_` tools, and the singular names of the list arguments of
  `wds_get_data_from_vectors` and `statcan_census_profile_get_data`.
