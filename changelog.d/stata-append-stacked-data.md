### Fixed

- Stata 0.6.15: `append` fills an empty period in memory only when the data are a plain time
  series. In stacked data (a panel, repeated periods, or a variable of your own, such as a region)
  it wrote values into another unit's rows; it adds new rows there. Counts of one read correctly
  ("1 observation"), and the `base()` message mentions half-years.
