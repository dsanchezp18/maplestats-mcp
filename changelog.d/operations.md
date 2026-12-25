### Added

- `/health` on the server and on the chat gives the `commit` that is running, and each Azure deploy
  fails if it is not the one just rolled out. The version alone stays the same between releases.

### Fixed

- Chat demo: the day's question and token budgets no longer start again with each deploy. They are
  read from the saved usage counts.
- Weekly live check: a source behind a Cloudflare bot check (open.alberta.ca, for GitHub's runners)
  is reported as not checked, not as a changed answer key, and the Maple Test v3 questions from the
  other sources are still compared.
