### Fixed

- `ckan_` tools and the other CKAN portals: when a portal's own search index fails, the
  error now says the portal is failing (`upstream_unavailable`) and that nothing in the
  request needs correcting. It used to be `invalid_input`, which asked the caller to
  correct an argument (Ontario's catalogue, 2026-12-25). Search errors now quote the
  index's reason instead of the query CKAN echoes before it.
