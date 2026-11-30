### Fixed

- `opendatasoft_vancouver_search_datasets` and
  `opendatasoft_vancouver_query_records`: a `query` with an apostrophe
  (`l'Île`, `children's`) was refused by the portal with an ODSQL syntax error,
  because the text went out in a single-quoted literal with the apostrophe
  doubled, which ODSQL does not accept. The text now goes in a double-quoted
  literal: an apostrophe is sent as it is, a double quote and a backslash are
  escaped with a backslash, and a line break becomes a space (the portal
  rejects all of them otherwise, and a trailing backslash could swallow the
  closing quote). Checked live on opendata.vancouver.ca.
