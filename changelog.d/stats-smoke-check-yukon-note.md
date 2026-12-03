### Fixed

- `/stats`: the live module check that `docker.yml` runs against the hosted server
  after every deploy (`scripts/smoke_test_modules.py --url`) now connects as
  `smoke-check`, a client label left out of `last_7_days` like `uptime-check`. It
  connected under the default MCP client name before, so its roughly 245 calls a run,
  a third of them deliberate failures (its `expect_error` steps), counted as
  `mcp-sdk` callers and filled `top_failing_tools` with tools that only failed on
  purpose. Counts already recorded stay as they were.

### Changed

- `yukon_stats_` and the Yukon portal of `ckan_` (`portal="yt"`): open.yukon.ca answers
  every request with a Cloudflare challenge since at least 2026-12-03. The error now
  says that the Government of Yukon put the portal behind the check, and names the
  StatCan tables with a Yukon member that still answer through `wds_` (17-10-0009-01
  population, 18-10-0004-01 CPI with Whitehorse, 14-10-0292-01 labour force by
  territory, 36-10-0402-01 GDP by industry).
