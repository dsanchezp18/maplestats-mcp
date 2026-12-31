### Fixed

- `cihi_*` and `cihi_workforce_*`: when CIHI's load balancer refuses the server's
  network (a bare HTTP 403 on every page), the tools now say the source is
  unavailable from there and not to retry now, instead of reporting an unexpected
  upstream response. The live smoke tests report it as skipped, not failed.
