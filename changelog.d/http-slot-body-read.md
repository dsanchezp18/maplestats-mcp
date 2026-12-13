### Fixed

- Hosted `/mcp`: a request that never finished sending its body no longer holds one of the 12 request slots. The body is now read, within 10 s, before the request asks for a slot; a body that has not arrived by then is refused with HTTP 408, and a body past the 2 MB cap that declared no length is refused with 413 (it used to read as a disconnect). On 2026-12-13 requests waiting in `request.body()` held slots until their clients left, during episodes that refused about 9% of `/mcp` requests with HTTP 503 "Server is busy".
- Hosted `/mcp`: a request that holds a slot for longer than the tool timeout plus 10 s is stopped and the slot freed (HTTP 504 if its response had not started). Nothing a tool does is cut sooner: tool calls keep `MAPLE_TOOL_TIMEOUT_SECONDS`.

### Added

- `GET /stats` has an `in_flight` section: how many `/mcp` requests are reading their body, waiting for a slot and running, with how long the oldest has been in each step, and the running ones counted by protocol method (a fixed list; anything else is `other`). The access log writes a line only when a response starts, so a request that holds a slot without answering was invisible. The maintainer's own lane (`X-Maple-Internal`) is not counted. `refused_requests` gains the reasons `slow_body` and `hold_timeout`.
