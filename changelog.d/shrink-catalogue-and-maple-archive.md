### Changed

- The tool catalogue shipped in the package (`tool_catalogue.json`) is 1.7 MB, down from
  3.6 MB: a schema definition that several tools share word for word, such as
  `Provenance`, is stored once and put back when the server loads the file. Every
  tool's name, description, parameters and output schema are unchanged, and
  `tools/list` returns the same bytes as before.
- The Maple Test's recorded answers (the run files of v1 to v4, the LLM judge's cache,
  the v4 review queue and the relay logs; 16.7 MB) are no longer files of the
  repository. They are one archive attached to the GitHub release
  `maple-test-archive-2026-11-28`, and `uv run python scripts/fetch_maple_test_archive.py`
  downloads it, checks its SHA-256 and unpacks it to the same paths. The answer keys,
  the re-grades, the reports and the graded results stay in the repository, and no
  published figure changes. The graded results (`results*.json`) are now written
  without indentation, 9.7 MB where they were 14.1 MB, with the same content.
- Repository housekeeping with no effect on any tool: 123 test fixtures that only
  cleared caches the shared test setup already clears, and 21 constants, type names and
  helpers that nothing used, are removed.
