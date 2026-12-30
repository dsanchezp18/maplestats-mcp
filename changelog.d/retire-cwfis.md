### Removed

- The eight `cwfis_*` tools. Natural Resources Canada closed the Canadian Wildland Fire
  Information System's site as a cyber safety measure (it answers HTTP 403 and 502), so these
  calls could not succeed; retired 2026-12-30. The module code is kept and returns by removing
  one line in `src/maplestats_mcp/retired.py`. Alberta fires still answer through
  `ab_wildfire_`, BC fires through `bcgw_get_active_wildfires`, and national fire statistics
  since 1970 through `nfd_`.
