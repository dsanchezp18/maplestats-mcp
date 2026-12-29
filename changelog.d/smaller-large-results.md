### Added

- `detail="table"` on `call_tool`: every field and the whole provenance, as
  `"full"` gives them, with long row lists as CSV text and shared fields stated
  once. `"full"` is unchanged.
- `calc_summary`: the average, change, minimum and maximum of up to 60 StatCan or
  Bank of Canada series over a period, computed on the server.

### Changed

- Brief results (the default) write ECCC and other GeoJSON point features as CSV
  rows, with a point as `lon` and `lat`.
