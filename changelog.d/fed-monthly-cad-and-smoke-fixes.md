### Removed

- `fed_get_indicator` no longer offers `cad_per_usd_monthly`. The Federal Reserve's H.10 file of
  2026-12-08 dropped every monthly currency average, and the Fed publishes no separate G.5 data
  file. For the monthly average of the Canadian dollar, use the Bank of Canada's FXMUSDCAD
  (`boc_get_observations`); the Fed's business-day rate stays available as `cad_per_usd`.

### Fixed

- Canada Vigilance reaction search reads the extract again. Since 2026-12-03 Health Canada wraps the
  old ZIP, stored uncompressed, inside an outer ZIP whose header gives no sizes; the reader now walks
  into the inner ZIP instead of stopping.
- `nrcan_energy_use` tables: the site's ColdFusion error page (served with HTTP 200, and laid out in
  a table) is reported as the source being unavailable, and is no longer returned and cached for
  24 hours as a table titled with the error.
