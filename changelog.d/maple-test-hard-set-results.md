### Changed

- Maple Test: first results on the hard held-out set (H-01 to H-25), run December 3 and 4
  with MapleStats hosted, Claude with web search, the model alone, CanData-MCP, mcp-canada,
  free ChatGPT and the Gemini app. MapleStats answered 88.0%, the other arms 4.0% to 60.0%.
  Report in `tests/maple_test/results_v4_hard.md`; benchmarks page and README updated.

### Fixed

- Maple Test runner: servers started by `run` no longer inherit the runner's own Python
  variables (`__PYVENV_LAUNCHER__`, `UV_*`), which made `uvx mcp-canada` fail with
  "SRE module mismatch".
