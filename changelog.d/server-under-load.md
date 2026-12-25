### Fixed

- Reading a large Canadian Grain Commission or IRCC monthly file, and summing an IRCC table's
  rows, no longer holds up every other request to the server: both now run in the
  file-parsing pool. One study permit table (177,700 rows) stopped the server for about 4
  seconds at each query, on a laptop.
- `statcan_pumf_tabulate`: at most two tabulations run at once (new
  `MAPLE_PUMF_MAX_CONCURRENT`, default 2), in a pool of their own. Four at once used to hold
  every file-parsing thread, so other file reads failed at their time budget, and could use
  more memory than the hosted server has. The next ones wait their turn.
