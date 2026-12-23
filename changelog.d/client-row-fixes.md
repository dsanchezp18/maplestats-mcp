### Changed

- R, Python and Julia clients: `get_data` warns once when the server could not return
  some of the series or applied a limit, naming the refused series with their reasons.
  The fields left out of the rows now hold `failed` whole instead of `"[list]"`.

### Fixed

- R, Python and Julia clients and `reproduce_workbook`: the rows of a query result
  (`wds_query_series`, `wds_query_table`, `eurostat_query_dataset`, `oecd_query_dataset`)
  are read by column name. Refused series are never taken as the rows, a first series
  without observations no longer turns the others into JSON text, and a series without
  observations keeps one row.
- `reproduce_workbook`: the notes and the Source sheet name the series the source did
  not return, with the reasons.
- Python client: the timeout covers the whole reply, although the server's keep-alive
  messages restart httpx's own; redirects are followed, without the token when the
  address is on another host; any status that is not 2xx raises `MapleStatsError`.
- R client: the citation and provenance are kept for a result with a `results` field; a
  column of text and numbers is text, not a list; names that clean alike no longer fail;
  a tool with an argument called `tool` (`docs_find_data_documentation`,
  `feedback_draft_issue`) can be called.
- Julia client: a column of whole and decimal numbers is `Float64`.
- The clients' and the skill's documentation state the hosted server's limit of 180
  requests a minute.
