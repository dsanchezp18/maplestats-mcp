### Removed

- The `yukon_stats_*` tools and the Yukon portal of the `ckan_*` tools (`portal="yt"`). open.yukon.ca
  has answered automated requests with a Cloudflare challenge since at least 2026-11-10, so none of
  these calls could succeed. StatCan tables with a Yukon member still answer through `wds_`: for
  example 17-10-0009-01 (population), 18-10-0004-01 (Consumer Price Index), 14-10-0292-01 (labour
  force) and 36-10-0402-01 (GDP by industry).
