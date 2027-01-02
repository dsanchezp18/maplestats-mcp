### Added

- `calc_deflate`: puts up to 10 StatCan or Bank of Canada series of your choice in the prices of
  a base year, quarter or month, with the all-items CPI for Canada (18-10-0004) or another price
  index. It never refuses a series for its unit: it warns when one is already real (constant or
  chained dollars, a volume index), is not an amount of money, or has no known unit. Same
  arithmetic as `maplestats deflate` in Stata.
