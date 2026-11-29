### Changed

- The tool catalogue shipped in the package (`tool_catalogue.json`) is 1.7 MB, down from
  3.6 MB: a schema definition that several tools share word for word, such as
  `Provenance`, is stored once and put back when the server loads the file. Every
  tool's name, description, parameters and output schema are unchanged, and
  `tools/list` returns the same bytes as before.
- The Maple Test's recorded answers and graded results are no longer files of the
  repository: the run files of v1 to v4, the LLM judge's cache, the v4 review queue,
  the relay logs (16.7 MB) and the four `results*.json` files (14.1 MB). They are two
  archives attached to the GitHub release `maple-test-archive-2026-11-28`, and
  `uv run python scripts/fetch_maple_test_archive.py` downloads them, checks each
  SHA-256 and unpacks them to the same paths. The answer keys, the re-grades and the
  reports (`results*.md`) stay in the repository, and no published figure changes. The
  results files are archived as they were produced, without their indentation: today's
  grader and keys do not rebuild any of them byte for byte, so they are the record of
  the published tables.
- Repository housekeeping with no effect on any tool: 123 test fixtures that only
  cleared caches the shared test setup already clears, and 21 constants, type names and
  helpers that nothing used, are removed.
