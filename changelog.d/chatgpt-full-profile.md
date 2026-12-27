### Added

- A full ChatGPT profile at `/chatgpt/full/mcp` on the hosted server: every tool under its own
  name, with short descriptions so the list is about 85,000 tokens instead of 220,000.
  `plan_query` says which tools answer a question and the new `read_tool_guide` returns one
  tool's whole description; neither runs another tool. `/mcp` and `/chatgpt/mcp` do not change.
