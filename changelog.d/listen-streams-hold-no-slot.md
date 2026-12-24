### Fixed

- Hosted server: a client that keeps a `subscriptions/listen` stream open (MCP 2026-07-28)
  no longer holds one of the slots for tool calls. A dozen such clients could take every
  slot, and other callers got "Server is busy" (HTTP 503). These streams now have their own
  limit, and `/stats` counts them as `listening`.
