### Changed

- Hosted server: 180 requests a minute per client (was 120) and 12 request slots
  (was 8); a request now waits up to 10 s for a slot before HTTP 503 (was 5 s).
  On 2026-12-04 slow tool calls held all 8 slots and the endpoint refused almost
  every request for over 20 minutes.

### Added

- `MAPLE_INTERNAL_TOKEN` now also opens a maintainer lane: a call whose
  `X-Maple-Internal` header carries it skips the rate limit and the per-client cap
  and takes one of its own slots (`MAPLE_ADMIN_CONCURRENT_REQUESTS`, default 4), so a
  full public pool cannot lock the maintainer out. A wrong or missing header is an
  ordinary call; with `MAPLE_AUTH_TOKEN` set, the Bearer token is still required.
