### Changed

- A file over a reader's size limit has its own error code, `[too_large]`, instead of
  `[upstream_error]`. The advice is to give the user the download link or query the source's
  rows; it used to say "retry once", which could never work.
- Hosted server: addresses with extra slashes, such as `/mcp//`, answer 404 instead of a redirect.

### Fixed

- Hosted server: the address with a slash at the end, `/mcp/`, works. It was redirected to a
  plain `http://` address, which clients refuse to follow. It passes the same token, origin and
  rate checks as `/mcp`.
- Hosted server: browser clients on an allowed origin can use the 2026-07-28 protocol. The
  preflight answer now allows the `Mcp-Method` and `Mcp-Name` headers that protocol requires.
- `MAPLE_MAX_REQUESTS_PER_CLIENT` (off by default) no longer counts open `subscriptions/listen`
  streams, so a client that listens for changes can still call tools.
- A call that runs out of time while the server is converting a table, or while another call is
  already fetching the same data, says to make the same call again in about a minute. It used to
  say that retrying would time out again.
- One zip file that fails no longer pauses every other file on the same host: reading part of it
  counts as one failure, whatever the number of attempts, and the error names the HTTP status.
- A file that could not be read because the server was busy with other files says so and asks to
  try again. It was reported as too large. Both messages now have a French version.
- Brief results keep `freshness` when it says how far to trust the values, such as EPCOR's
  "unvalidated monitoring data", Hydro-Québec's raw flows and a partial final year.
- Brief results name the licence for Eurostat, the OECD, the IMF, the World Bank, the NWT Bureau
  of Statistics, the Ontario Energy Board and others whose licence text opens with the source.
  Several gave only "Source: ..." or "Two statements apply."
- `wds_get_cube_metadata`: a brief result returns every member that `member_limit` and
  `member_offset` ask for, not the first 10 of them.
