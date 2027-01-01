### Changed

- Every tool refuses an argument that holds a text longer than 10,000 characters, naming the
  argument and the limit.
- `statcan_lode_query` and the other `statcan_lode_` tools download at most three archives at
  once; a further call waits for room, then asks to be made again.
