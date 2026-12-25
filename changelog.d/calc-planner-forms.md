### Added

- `calc_ratio`: `numerator_aggregation` and `denominator_aggregation`, for two series that need
  different ones, such as sales summed over the year per person of its average population.
- `plan_query`: `more_topics` names the topics a question also matched past the four planned in full,
  with their tools. They were left out with nothing said.

### Changed

- `calc_rank`: with `product_id` and a starred `coordinate`, the member that contains the others
  (Canada, "Total - Gender") no longer takes a rank; its value is in the new `total` field. A note
  says when the ranking mixes a province with its cities, or when Canada is among listed `series`.

### Fixed

- `reproduce_code`: reads arguments in the forms the tools accept ("v41690973", one name where a list
  is asked, a common alternative name), which it refused after the tool had answered them.
- `calc_ratio`: no longer says a ratio is off by a factor of 12 when the monthly series was summed to
  the year over one at annual rates.
