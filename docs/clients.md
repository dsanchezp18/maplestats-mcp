# Per-language clients: design note

Status: proposed 2026-11-07; Stata added 2026-12-23. Covers the roadmap row "Per-language clients"
and the Notion page "Architecture decision: Python core, hosted REST + MCP,
per-language clients" (2026-09-14, status note of 2026-10-19).

## What the clients are for

The MCP server is used by an AI agent. The clients are for a researcher
writing an R, Python, Julia or Stata script: find a tool, call it, get a data frame
back with its source attached. They are thin. Every tool, every source quirk
and every citation stays in the Python server; a client knows only how to
talk to `/mcp` and how to turn a tool result into rows. The R package is the
exception for three sources (see [Direct sources in R](#direct-sources-in-r)).

## What the clients call: the MCP endpoint, no REST layer

The 2026-09-14 decision planned a plain REST/JSON facade beside `/mcp`,
mainly because Stata and SAS cannot speak MCP's transport. For R, Python and
Julia it is not needed. Checked live against
`https://mcp.maplestats.danielstats.io/mcp` on 2026-11-07 (server 0.4.8):

1. `POST /mcp` with a JSON-RPC `initialize` request and
   `Accept: application/json, text/event-stream` answers HTTP 200 with
   `content-type: text/event-stream` and an `mcp-session-id` header. The body
   is one `event: message` whose `data:` line is the JSON-RPC response.
2. `notifications/initialized` with that session id answers HTTP 202.
3. `tools/call` on `call_tool` (`{"name": tool, "arguments": {...}}`) answers
   one `event: message` with `result.structuredContent`, the tool's Pydantic
   model as JSON, `provenance` included (checked with `boc_get_observations`
   and `wds_get_data_from_vectors`). A tool error comes back as
   `result.isError: true` with the message in `result.content[0].text`
   (checked with an unknown Valet series).

That is ordinary HTTP plus reading one `data:` line, which `httpx`, `httr2`
and `HTTP.jl` all do without an MCP SDK. The clients therefore speak the
streamable HTTP transport directly. Stata does it through the Java it ships
(see [Stata](#stata)). A REST facade stays an option for a later SAS client;
nothing here depends on it, and nothing here changes the server.

Transport rules the clients follow:

- One session per client object, opened lazily on the first call. The hosted
  server drops idle sessions after 5 minutes (`session_idle_timeout=300` in
  `asgi.py`); on HTTP 404 for a known session the client opens a new one and
  repeats the request once.
- Protocol version `2025-06-18`, sent as `mcp-protocol-version` after
  `initialize`.
- Request timeout 240 s: the hosted server lets a tool call run 230 s. In Python it
  covers the whole reply, although the server's keep-alive messages restart httpx's
  own timeout.
- The Python client follows a redirect (301, 302, 307, 308; five at most) with the
  same POST, and leaves the token out when the address is on another host. Any other
  status that is not 2xx raises.
- Full results. Since 0.6.0 (2026-11-18) `call_tool` answers in a brief form by
  default: a list of six or more rows is one `{"format": "csv", "rows": n,
  "csv": "..."}` block instead of objects, the provenance keeps only what a
  citation needs, and per-row codes are left out. The tidy rule below reads
  lists of objects, so the clients send `detail: "full"` as a top-level argument
  of `call_tool`, beside `name` and `arguments` (not inside `arguments`), on
  every call that goes through it. `search_tools` has its own `detail` (see
  Search) and `plan_query` takes none. Only the raw call lets a user choose
  `"brief"`; `get_data` always asks for `"full"`. The 2026-11-07 check above
  predates the brief default, which is why the first recordings (all under six
  rows) hid the difference. A server older than 0.6.0 does not know the
  argument and rejects it ("detail is not a parameter of this tool"): the client
  then repeats the call once without it, and the older server answers in full.
  `search_tools` uses the same test for its own `detail`. The refusal must say
  the argument is unknown, so a tool's own error that happens to mention
  "detail" is raised, not repeated. On the raw call, a `detail` the user gives
  for `search_tools` or `plan_query` goes inside that tool's arguments, where it
  is read (`plan_query` takes none, and the server's error says so).
- HTTP 429 (180 requests a minute per client) raises an error that carries
  `Retry-After`; the client does not sleep and retry on its own.
- A `User-Agent` of `maplestats-<language>/<version>`. No token: the hosted
  endpoint is public. `MAPLESTATS_URL` (and a `url` argument) point a client
  at a self-hosted or local server; `MAPLESTATS_TOKEN` adds a bearer token for
  one started with `MAPLE_AUTH_TOKEN`.

## Grammar

On top of the five operations below, each client has a small grammar: find data,
start a query, narrow it, run it. Nothing is sent until the query is used.

| Step | Python (`import maplestats as ms`) | R | Julia |
|---|---|---|---|
| Find data | `ms.search(words)` | `maple_search(words)` | `maple_search(words)` |
| Query of a search row | `ms.query(found[0])` | `maple_query(found[1, ])` | `maple_query(found[1, :])` |
| StatCan table | `ms.table(number)` | `maple_table(number)` | `maple_table(number)` |
| Series | `ms.series(names)` | `maple_series(names)` | `maple_series(names)` |
| CMHC table | `ms.cmhc(series, survey)` | `maple_cmhc(series, survey)` | `maple_cmhc(series; survey)` |
| Alberta Economic Dashboard | `ms.alberta(table)` | `maple_alberta(table)` | `maple_alberta(table)` |
| Quebec (ISQ) table | `ms.quebec(table)` (or `ms.isq`) | `maple_quebec(table)` | `maple_quebec(table)` |
| OSFI financial return | `ms.osfi(return_id, data_point, institution)` | `maple_osfi(return_id, data_point, institution)` | `maple_osfi(return_id; data_point, institution)` |
| IRCC monthly table | `ms.ircc(table, group_by, period, filters)` | `maple_ircc(table, group_by, period, filters)` | `maple_ircc(table; group_by, period, filters)` |
| CRTC market table | `ms.crtc(table, sector, series)` | `maple_crtc(table, sector, series)` | `maple_crtc(table; sector, series)` |
| Any tool | `ms.query(tool, ...)` | `maple_query(tool, ...)` | `maple_query(tool; ...)` |
| Keep rows | `.filter()`, `.tail(n)`, `.between()` | `filter()`, `slice_tail(n =)` | `filter`, `subset`, `last(q, n)` |
| Run | `.collect()` | `collect()` | `collect`, `DataFrame` |
| Cite, script | `.citation`, `.code()` | `maple_citation()`, `maple_code()` | `maple_citation`, `maple_code` |

The CMHC functions take the same arguments in the same order (`series`, `survey`,
`dimension`, `breakdown`, `geography`, `year`, `month`, `filters`, `lang`), and
`series` also takes the `id` of a CMHC search row.

The OSFI, IRCC and CRTC functions take the `id` of an `"osfi"`,
`"ircc_monthly"` or `"telecom"` search row. All three give `ref_date` as a date
(a fiscal quarter such as `"2026-Q1"` for OSFI's quarterly returns) and refuse a
reply the server cut:

- OSFI: `filter()` also takes `data_point` and `institution`; `ref_date` and the
  tail are sent as `start`, `end` and `latest_n`, one request per series. Each
  query warns that no unit is stated and that the newest month of a total can be
  badly incomplete.
- IRCC: a one-value condition on a dimension and the years of `ref_date` are sent
  to the server. Longer answers are read a few years at a time; if one year does
  not fit, the query fails and asks for a narrower one. Suppressed counts stay,
  counted in `suppressed_cells`.
- CRTC: the years of `ref_date` are sent; `sector` follows the tab's name.

Every client downloads a whole
StatCan table (`download`, `maple_download`). Each client's README states what
`filter` and the other steps take.

**Find data** calls the server's `data_search`, one search over every source's
catalogue, with `detail: "full"`, and takes its `source`, `lang`, `limit`,
`per_source` and `timeout_seconds`. The result is one row per match: `source`,
`id`, `title`, `description`, `kind`, `tool`, `arguments`, `needs`, `period`,
`url`, `score`, `also_in` (`arguments` is a named list in R, a `Dict` in Julia,
JSON text in Python). The clients add to what the server returns:

- With a `source` given, `per_source` defaults to `limit`, and with one source
  its own rows come first (`"statcan"` is a server group that also holds census,
  microdata and SDMX rows).
- `"alberta"` and `"quebec"`, names the R package had before, are sent as
  `ab_economic` and `isq`. Other spellings go to the server as written.
- A CMHC row's `id` is `"survey/series"`, which the CMHC query functions take.
- A question about the policy rate puts V39079 first, which the server's text
  ranking does not.
- Sources that failed or timed out raise a warning and are kept with the result
  (`attr(x, "failed")`, `.failed`, `metadata(df, "failed")`), as are those not
  asked (`skipped`).

## Minimal API

The same five operations in each language, named in each language's style.

| Operation | Python (`maplestats`) | R (`maplestats`) | Julia (`MapleStats`) |
|---|---|---|---|
| Find tools | `search_tools(query)` | `maple_search_tools(query)` | `search_tools(query)` |
| Plan a multi-source question | `plan_query(question)` | `maple_plan_query(question)` | `plan_query(question)` |
| Call a tool, raw result | `call_tool(tool, **args)` | `maple_call_tool(tool, ...)` | `call_tool(tool; args...)` |
| Call a tool, tidy rows | `get_data(tool, **args)` | `maple_get_data(tool, ...)` | `get_data(tool; args...)` |
| Script that re-fetches it | `reproduce_code(tool, args, language)` | `maple_reproduce_code(tool, args, language)` | `reproduce_code(tool, args; language)` |

Each language also has a client object (`Client`, `maple_client()`,
`MapleStats.Client`) holding the URL, timeout and session; the functions above
use a default one and take an optional client.

- **Search** returns a data frame with one row per tool: `name`,
  `description`, `arguments` and `input_schema`. The clients ask the server
  for `search_tools(detail="full")` by default, which gives the whole
  description and the input schema as JSON text (`arguments` is then null).
  `detail="brief"` gives the server's compact answer instead: a one-line
  description and `arguments`, the input schema as a one-line signature
  (`{series_names: str[], recent?: int, lang?: "en"|"fr"}`), with
  `input_schema` null. Against a server older than the compact search
  (before 2026-11-09), which rejects `detail`, the clients repeat the search
  without it and read the full form.
- **Raw result** is the decoded `structuredContent` (a dict, list or `Dict`),
  in its full form unless the caller passes `detail="brief"`.
- **Tidy rows** apply the rule `reproduce_workbook` already uses
  (`modules/reproduce/workbook.py::rows_and_left_out`), ported line for line:
  - A query result always wins. When the result, or an object up to two levels
    inside it, holds `columns` (a list of names) and `rows` (lists of cells, each as
    long as `columns`), as `wds_query_series` returns, those rows are the data,
    keyed by column name, however long the other lists are (`series` is then left
    out as `"[list]"`). Of several, the one with most rows is taken, the first met
    on a tie, outer levels first. A repeated name gets the first free number (`avg`,
    `avg_2`). `columns` then does not count as left out.
  - When that `rows` is empty, the query matched nothing: there are no rows, and the
    clients' empty frame keeps the column names.
  - A sheet read as cells (`header` and `rows`) counts as a query result. So do the lines
    of an ISQ static table (`cells`, beside an empty `rows`), as `column_1`, `column_2`...
  - Without a query result, the list the result names as its data becomes the rows (`rows`,
    `records`, `observations`, `ranked`, `awards`..., `averages`, in that order; an empty `rows`,
    `records` or `observations` means nothing was found), else the largest list of objects (searched four levels deep). A latest value, one
    row per series, would otherwise lose to `series`, a list as long that describes them. Neither search enters `provenance`, `context` or `failed`, so a
    call that refused more series than it returned still gives the observations.
  - When there is no list of objects but `failed`, every series was refused: there are
    no rows, and `failed` is left out in full.
  - When those objects hold their own list of objects (a series and its
    observations), every inner object is a row and carries the outer object's other
    fields. The inner list is the field with the most inner objects over all the
    outer ones, not only the first; ties go to the first field met. An outer object
    with no inner rows keeps one row, so a series without observations stays visible.
    An inner field named like an outer one is prefixed with its list
    (`co_applicants.institution`). When the outer objects hold figures and the inner
    list is not their data (`observations`, `values`, `points`...), the clients warn
    that those figures repeat: a sum would count them once per inner object.
  - Nested objects become dotted names and scalar lists become `"; "`-joined text.
  - The fields beside the rows are "left out": scalars with their value, lists and
    objects as `"[list]"` or `"[object]"`. The clients keep `failed` whole (each
    refused series with its reason); the workbook states those series in its notes.

  `row_rules.json`, the same file in each client's fixtures, holds a case for each
  part of the rule; `tests/test_client_tidy_parity.py` runs them on the server's
  copy. Names are then cleaned to
  snake_case as `clean_names` does. No value conversion beyond JSON's own
  types: dates stay text, so the client never guesses a type the server did
  not state. A full result carries every field the tool returns, so the frame
  has a column for each (a StatCan observation's status codes, a series'
  `context_*` fields); nothing is dropped as empty, so a column that is null on
  every row (`non_numeric`) is still a column. A result with no observations
  comes back as series metadata rows, not an empty frame (an empty query and a call
  whose every series was refused do give an empty frame). Before the rows are
  taken, a note the server states once for several items (a top-level
  `shared_notes` list, with "shared_notes[i]" in each item, as
  `shared/brief.py::share_repeated_notes` writes it in brief and full results
  alike) is written back wherever the reference stands as a whole value or list
  item, and `shared_notes` is not reported as left out. This step is the
  clients' own: `rows_and_left_out` itself stays the port, and the raw result
  keeps `shared_notes` as the server sent it.
- **Computed values get their own column.** With a tool's `transform` or `frequency`,
  the values in `transformed.points` go on the published row of the same period, as
  `transformed_value` (the Bank's: `transformed_<series code>`), and `value` stays as
  published. When `frequency` combines periods, the combined ones are the rows. Like the
  notes, this is a step of the Python, R and Julia clients before the row rule;
  `computed_values.json`, the same file in each client's fixtures, holds its cases. The
  Stata client puts the computed values in `value` itself (see below).
- **A partial result warns.** `get_data` gives one warning (`warnings.warn`,
  `rlang::warn` with class `maplestats_warning`, `@warn`) when `failed` is not empty,
  naming the refused series and their reasons (the first five), and when the result
  itself says rows were cut, quoting `provenance.limits`. Rows were cut when one of
  `truncated`, `has_more`, `more_groups`, `more_hits` or `exceeded_transfer_limit` is
  true. A result without such a flag is compared by its counts: the rows returned
  (`returned_count`, `returned`, `rows_returned`, `records_returned`, `number_returned`,
  else the length of `rows`) against the rows matched (the first present of
  `matching_rows`, `total_matched`, `total_matches`, `total_matching`, `rows_matched`,
  `records_matched`, `number_matched`, `matched_count`, `reports_matched`, `total_count`,
  `total_rows`). A result that states only a total, beside a list not called `rows`, does
  not warn. A result whose `complete` or `scan_complete` is false warns too, quoting
  `provenance.coverage`.
- **Limits alone do not warn**, since they can be a tool's standing caps, unless no rows
  came back: they can then name the argument to add, such as a workbook's `sheet`. The
  Stata client adds them to its "no observations" error. Read them in
  the provenance: `result.provenance["limits"]` in Python,
  `attr(x, "provenance")$limits` in R, `metadata(df, "provenance").limits` in Julia.
  The raw call never warns: its result holds every field.
- **Column types.** Whole and decimal numbers in one column give a decimal column.
  In Python and R, a column that mixes text and numbers is text.
- **A tool with an argument called `tool`** (`docs_find_data_documentation`,
  `feedback_draft_issue`): in R, give the tool's name first and unnamed, then
  `tool = `. Naming the tool itself (`tool = "boc_get_observations"`) works for every
  other tool. Python and Julia take the tool's name by position only.
- **Citations travel with the frame.**
  - R: attributes on the tibble, `attr(x, "provenance")` (the list),
    `attr(x, "citation")` (character, one per distinct citation, from
    `context.citation` where the source gives one, else built from
    `provenance.source`, `url` and `queried_at`), `attr(x, "tool")` and
    `attr(x, "arguments")`.
  - Julia: DataFrames.jl metadata, `metadata(df, "citation")` and the same
    keys, with style `:note` so they survive most transformations.
  - Python: polars frames cannot carry attributes, so `get_data` returns a
    small `Result` dataclass: `.data` (`polars.DataFrame`), `.provenance`,
    `.citation` (list of str), `.left_out` (fields beside the rows, as the
    workbook's Source sheet lists them), `.tool`, `.arguments`, `.raw`. The
    frame is the one thing most code touches; the rest is one attribute away.
    `pandas` is not a dependency; `.data.to_pandas()` works when `pyarrow` and
    `pandas` are installed.
- **Errors** are raised, never returned: a tool's `isError` result, a
  JSON-RPC error and a non-2xx HTTP answer each raise the language's error
  type (`MapleStatsError` in Python and Julia, an `rlang` condition of class
  `maplestats_error` in R) with the server's message, which already says how
  to fix the call.

Deliberately left out: one wrapper function per tool (about 500 tools that
change every week; `search_tools` is the index), caching (the server caches
upstream), async (one call at a time is the right pace against a 180 a minute
limit), and value typing.

## Names and where they live

- Python: distribution `maplestats`, import `maplestats`. R: package
  `maplestats`, functions prefixed `maple_` (as `cansim` uses `get_cansim_*`, a
  prefix keeps tab completion useful). Julia: `MapleStats.jl`. Check each name
  is free on PyPI, CRAN and the General registry before the first release.
- In this repository, under `clients/python/`, `clients/r/`,
  `clients/julia/` and `clients/stata/`. One repository keeps the clients next to the tool surface
  they depend on and the design rule they port, and lets one pull request
  change both when the result shape changes. Each package manager
  accepts a package in a subfolder (PyPI builds from any folder; CRAN takes the
  built tarball; the General registry records a `subdir`; `net install` reads any
  folder, and SSC keeps its own copy of the files). Move a client to
  its own repository only if it gains outside maintainers.
- None of them is a dependency of the server, and the server's `pytest`,
  `ruff` and `pyright` runs do not reach `clients/` (`testpaths` is `tests`
  and `src`). Each client has its own project file, lint configuration and
  tests.

## Packaging: not now

No release to PyPI, CRAN, the General registry or SSC yet. Install from GitHub:

```bash
pip install "git+https://github.com/dsanchezp18/maplestats-mcp#subdirectory=clients/python"
```

```r
pak::pak("dsanchezp18/maplestats-mcp/clients/r")
```

```julia
using Pkg; Pkg.add(url="https://github.com/dsanchezp18/maplestats-mcp", subdir="clients/julia")
```

```stata
net install maplestats, from("https://raw.githubusercontent.com/dsanchezp18/maplestats-mcp/main/clients/stata")
```

## Direct sources in R

Since 0.1.2 the R package reads Statistics Canada (WDS and the full-table file), the
Bank of Canada (Valet) and CMHC (HMIP) from the publisher, so `maple_table()`,
`maple_members()`, `maple_series()`, `maple_download()` and `maple_cmhc()` work with
the server down. `call_publisher()` (`clients/r/R/publishers.R`) takes the tool name
and arguments the package used to send and returns a result of the same shape, so the
grammar above it did not change. `statcan.R`, `valet.R`, `cmhc.R` and `transform.R` are
ports of `modules/statcan/wds`, `modules/boc`, `modules/cmhc` and
`shared/transform.py`: a change to a rule there (default members, citations, withheld
values, transforms, request limits) needs the same change in R. `maple_code()`,
`maple_search()` and every other source still call the server.

`maple_deflate()` (R only, since 0.1.3) does the arithmetic of Stata's `deflate` and reads
units with the same patterns (`clients/r/R/deflate.R`, `Basis.java`). The user chooses the
column, the base and the index, so it warns where the Stata command stops: a real series, a
percentage, an index, a count, an unknown unit. A value whose whole period the index does
not cover is missing, as in Stata, with a warning.

## Stata

Stata has no HTTP client that can send a POST request with headers, so the
command's work is done in Java, which Stata has shipped since version 17: nothing
else has to be installed. (Stata's Python integration needs a Python that the user
installs and that Stata can load.) `maplestats.ado` parses the subcommand and calls
a jar with `javacall`; the jar holds the transport, a JSON reader and
the tidy rule, a port of the Python client's `tidy.py`.

What differs from the other clients:

| Operation | Stata |
|---|---|
| Find StatCan tables and Bank of Canada series | `maplestats find unemployment rate` |
| Show a StatCan table's dimensions and members | `maplestats table 14-10-0287` |
| Load a table's series by member names | `maplestats table 14-10-0287, geography(Alberta) labour(Unemployment rate) data(1) clear` |
| Find tools | `maplestats search "query"` |
| One tool's options | `maplestats describe tool` |
| Plan a multi-source question | `maplestats plan "question"` |
| Call a tool, raw result | `maplestats raw tool, options saving(file.json)` |
| Call a tool, tidy rows | `maplestats get tool, options clear` |
| Script that re-fetches it | `maplestats code tool, options saving(file.do)` |
| StatCan vectors, Bank of Canada series | `maplestats series unrate=v2062815, from(2020m1)` (or `vector`), `maplestats boc usd=FXUSDCAD, latest(24) merge` |
| A whole StatCan table, filtered | `maplestats download 18-10-0004, geography(Alberta) latest(24) clear` |
| Public use microdata, labelled | `maplestats pumf` (the list), `maplestats pumf lfs, year(2024) month(3 9) clear` |
| Constant dollars | `maplestats deflate wage, base(2020) by(geography)` |
| Cite the data in memory | `maplestats cite`, or `maplestats cite, bibtex` |

- **Arguments are Stata options**, and option text has no types. The command reads
  the tool's input schema (`search_tools` on its exact name, `detail="full"`, once
  per Stata session) and sends numbers, true or false, and lists as the schema
  asks. A list is typed with blanks between items. An option the tool does not
  have, or a required one left out, stops before the call.
- **Rows become the dataset in memory.** Unsaved data need `clear`, and are kept if
  the call fails. All-number columns are numeric, true and false are 1 and 0, the
  rest is text; a column with no value on any row is numeric missing. Names longer
  than 32 characters are cut and numbered.
- **Rows are ready to use**, where the other clients return them as they come. Text
  that is a day, month, quarter or year on every row becomes a Stata date (a
  frequency in the result turns first-of-month dates into months, quarters or
  years); `2010-11` may be a fiscal year and stays text when every value reads as
  one. A StatCan series keeps its 10 main fields of about 30, `context.` and
  `values.` are dropped from names, and labels hold the title and unit. `rawdates`
  and `allvars` undo the first two.
- **Statistics Canada, the Bank of Canada and CMHC's housing portal need no server.** The
  jar calls the publisher itself, by the rules of the server's own modules, and gives the
  same result as the server's tool. `find`, `search`, `plan`, `code` and every other source
  go through the server. A captcha or refusal stops the command.
- **Computed values are the rows.** With `transform` or `frequency` the server
  returns the published levels and the computed values; `get` loads the computed ones
  and puts the formula in the notes.
- **`vector` and `boc` load time series**, as Stata's `import fred` does: one variable
  per series, named by `newvar=series` or by its number, a time variable called `date`
  whatever the source calls it, and `tsset` done. `last()`, `from()` and `to()` replace
  each source's own period arguments and take Stata's way of writing dates (`2020m1`).
  `long` keeps one row per series and period. `get` loads any tool's rows as they come.
- **`find` and `table` need no codes.** `find` searches the headline figures, the table
  titles and the Bank's series at once; a headline names the table most people want,
  which a title search can miss (14-10-0287 does not have "unemployment rate" in its
  title). `table` turns a table's dimensions into options, as the SSC package `dbnomics`
  does, named by the first word that tells them apart. A member is typed by name, by a
  part of it that fits only one, or by number, in either language. A dimension left out
  takes its total, and the command says so; without a total it stops and lists the choices,
  so no series is picked silently. The members become a coordinate, the coordinate a
  vector, and `vector` loads it, so `r(vectors)` can pin the same series later.
- **A long result comes in parts.** When the server trims an answer to its response
  budget, `get`, `vector` and `table` ask again for half the vectors at a time, and for one
  vector's older periods by their dates. No cap changes. With `transform` or `frequency` one
  long series is still trimmed, and the command says so: a change computed in two parts
  would be wrong where they meet.
- **`merge` alone joins by date**: `merge m:1` on the time variable in memory, keeping
  its observations, so it serves a time series and a panel. That variable is the one
  `tsset` declared or one with a plain name (`date`, `month`, `year`); never any other
  that happens to hold dates, since a hiring date would match too. Without a period it
  asks for the span of the data in memory. `merge(type vars, options)`
  is Stata's own `merge`.
- **A panel joins a panel.** `table ..., long merge` matches on the date and on the
  dimensions with several members (`geography`), brings only the values, and lists the
  names in memory that the table does not have. In long form `vector_id` keeps the vector
  number, with the members' names as its value labels.
- **`deflate`** puts variables in constant dollars with the all-items CPI (18-10-0004), for
  Canada, one place, or the place of each row. It averages the months of a quarter or year
  itself, uses only whole periods, and adds the index to the data's sources. The user decides
  what to deflate: a series already in constant dollars, one that is not money or one without
  a known unit gets a warning, never a refusal.
- **Shape and place are options**: `wide` (one variable per series), `tsset`,
  `append`, `merge()`, `frame()`. Rows load in a frame of
  their own first, so a failed call changes nothing. `append` and `merge()` stop when
  the time variable counts months in one dataset and quarters in the other. `wide`
  has no variable for quality flags, so it prints them and keeps them in the notes.
- **What is typed means what the screen shows.** A member is found by its exact name, a postal
  abbreviation, the number in the list, and last the start of a word in its name. `append` takes
  the shape of the data in memory. An option without effect gets a note, never silence.
- **`all` reads every page.** A result that says it holds 50 of 2,383 rows is announced in
  red. With `all`, `get` raises `limit` to what the tool accepts and moves `offset` until
  every row is in, at most 60 calls. No server cap changes.
- **`cache(folder)`** saves the result under a name made from the server, the
  tool and its options, and a later run reads it without the server. It never expires; `replace`
  fetches again.
- **`download` takes a whole table** from StatCan's own zip
  (`www150.statcan.gc.ca/n1/tbl/csv/`), keeps it, and reads it twice: once to count the rows that
  match the members and periods typed, once to put them in Stata, so rows left out are never held.
  Member names come from the table's metadata, as with `table`. StatCan's captcha is not worked
  around: the command prints the file's address and reads a zip downloaded in a browser
  (`using file.zip`). With a tool's name, `download` is `get, all cache()`.
- **French**: `lang(fr)` or `global MAPLESTATS_LANG fr` also changes the command's
  own messages. Stata's own errors stay in Stata's language. The help is in both languages, and
  `db maplestats` opens a dialog.
- **Citations** go to `r(citation)` and to the dataset's notes, so they stay in the
  saved `.dta`. `cite` gives more than three vectors of one table as one source; the tool, arguments and provenance are dataset characteristics.
- **What is missing is said.** Series the server could not return and the limits it
  applied are printed and kept in the notes, with its cautions.
- **Errors** set a return code: 198 for a wrong option, 498 for a tool's error, 677
  for a connection or HTTP failure, 429 included.
- It needs server 0.6.0 or newer (it does not repeat a call without `detail`).

The jar is committed, because `net install` copies files and cannot
compile. `clients/stata/build.py` rebuilds it (it needs Stata's `sfi-api.jar`,
which cannot be redistributed), and its manifest holds a hash of the sources that
CI checks. Its name holds the version (`maplestats_<version>.jar`): Stata keeps a jar
open once used, so an update under the same name fails on Windows until Stata
restarts. CI has no Stata: it tests the jar's Java classes on Windows, macOS and
Linux, with Java 11, 17 and 21, and
`clients/stata/test/run_stata.py` runs the command itself on a computer with Stata.

## Tests

Each client's tests run without network access against recorded responses:
the SSE bodies of `initialize`, `search_tools` (full and brief), a Bank of
Canada call, a WDS vector call and a tool error, saved under each client's test fixtures by
`clients/record_fixtures.py`. The data calls are full-detail results, and the
Bank of Canada and WDS calls are recorded again with 12 rows (`boc_long`,
`wds_long`), each with a `_brief` twin: the answer the server gives when
`detail` is left out. `wds_two` holds two series that share a note, as the
server's `shape()` writes it (`shared_notes`). The test servers answer a `call_tool` without
`detail="full"` with the twin, so a client that stops asking for full fails its
12-row tests; a result under six rows keeps its rows as objects either way,
which is how the first recordings missed the problem. The 12-row recordings and the rebuilt
`boc` and `wds` were first written on 2026-11-26 without network access, by
running the server's own `call_tool` and shaping code over hand-filled models
(values past the originally recorded ones are illustrative); `wds_two` was
shaped by `shape()` alone over hand-filled models, and its two series, values
and notes are illustrative. Running `record_fixtures.py` replaces them all with
live recordings. One live test per client, skipped unless
`MAPLESTATS_LIVE=1`, runs search, a small Bank of Canada call and the tidy
conversion against the hosted server.

Conventions: Python uses `ruff` (format and check), type hints checked by
`pyright`, and returns polars frames; R uses the native pipe, tidyverse style,
`styler` and `lintr`, `httr2` for HTTP and `testthat` for tests; Julia uses
`HTTP.jl`, `JSON3.jl`, `DataFrames.jl` and `JuliaFormatter`.

## How this relates to `reproduce_code`

They answer different needs and do not replace each other.

- A **client** goes through MapleStats: one interface to every source, the
  server's validation and error messages, citations attached. It needs the
  server to be up, and it is the quick way to explore.
- **`reproduce_code`** writes a script that goes straight to the publisher
  (`cansim`, Valet, CKAN, the source's own files) with no MapleStats in the
  path. It is what belongs in a replication package, because it keeps working
  if MapleStats changes or goes away.

The bridge is `reproduce_code()` in each client: explore with `get_data`,
then ask for the script that fetches the same rows directly and save it into
the project. A client never writes or runs that script on its own.

## Order of work

1. This note (one pull request).
2. Python client, with tests.
3. R client, with tests.
4. Julia client, with tests.

5. Stata client, with tests (2026-12-23), then its submission to SSC once the
   commands have settled.

Each is its own pull request.
