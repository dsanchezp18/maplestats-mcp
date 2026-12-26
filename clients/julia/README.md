# MapleStats.jl

A small Julia client for the hosted [MapleStats MCP](https://maplestats.danielstats.io/)
server: Canadian open data from Statistics Canada, the Bank of Canada, CMHC,
provincial agencies and city portals, returned as DataFrames with their
citation in the frame's metadata. It calls the server's `/mcp` endpoint with
HTTP.jl and needs no MCP SDK. Design: [`docs/clients.md`](../../docs/clients.md).

Not in the General registry yet. Install from GitHub:

```julia
using Pkg
Pkg.add(; url="https://github.com/dsanchezp18/maplestats-mcp", subdir="clients/julia")
```

## Use

```julia
using MapleStats

# Find a tool: name, description, arguments and input schema, best match first
search_tools("bank of canada exchange rate")

# Run it and get rows
usd_cad = get_data("boc_get_observations"; series_names=["FXUSDCAD"], recent=5)
metadata(usd_cad, "citation")
metadata(usd_cad, "provenance").licence

# A StatCan series carries its own citation (table, vector, release date)
unemployment = get_data("wds_get_data_from_vectors"; vector_ids=[2062815], latest_n=12)
metadata(unemployment, "citation")

# `end` is a reserved word in Julia: write an argument of that name as var"end"
get_data("earthquakes_search"; start="2026-01-01", var"end"="2026-01-31")

# The raw result, as the server returns it (a JSON3.Object with every field)
call_tool("boc_get_observations"; series_names=["FXUSDCAD"], recent=5)

# The server's compact answer: a list of six or more rows is one CSV text block
call_tool("boc_get_observations"; detail="brief", series_names=["FXUSDCAD"], recent=30)

# Which tools to call for a question that spans sources
plan_query("How has rent in Calgary changed against wages?")

# A script that fetches the same data straight from the publisher, for a
# replication package
code = reproduce_code(
    "boc_get_observations", Dict("series_names" => ["FXUSDCAD"], "recent" => 5)
)
write("code/cleaning/00_download_boc.jl", code.scripts[1].code)
```

`get_data` takes the result's largest list of objects as the rows (a series'
observations become one row each, carrying the series' fields), turns nested
fields into `parent_child` columns and cleans names to snake_case, as
TidierData's `@clean_names` does. JSON `null` becomes `missing`; other values
keep their JSON types, so dates stay text. The metadata keys are `"citation"`,
`"provenance"`, `"left_out"` (fields of the result beside the rows), `"tool"`
and `"arguments"`, all with style `:note`. The rows of a SQL query tool
(`wds_query_series`) are read by column name; a query that matches nothing gives an
empty frame with those columns.

With a tool's `transform` or `frequency`, the values MapleStats computes are in the
column `transformed_value`, with `transformed_unit` and `transformed_formula`, and
`value` stays as published. The Bank of Canada's are in one column per series
(`transformed_fxusdcad`), with the unit and formula in `metadata(df, "left_out")`.
When `frequency` combines months into quarters or years, each combined period is a row
and there is no published `value`.

`get_data` warns once when the server could not return some of the series, naming them, when the result
says rows were cut or is not complete, and when no rows came back but the server says
why, quoting the limits. `metadata(df,
"left_out")["failed"]` holds each refused series with its reason. A tool's standing
limits do not warn: read them in `metadata(df, "provenance").limits`. A result that
states only a total of matches, without saying how many rows it returned, does not warn:
look for the total in `metadata(df, "left_out")`. A series without observations keeps
one row.

`get_data` and `call_tool` ask the server for `detail="full"`: every field the
tool returns, the whole provenance and each list of rows as objects, so the
frame has one column for every field (status codes and `context_*` columns
included). The server's own default, `detail="brief"`, writes a list of six or
more rows as one CSV text block and cuts the provenance, which cannot be read
as rows; only `call_tool` takes `detail`, for when you want that compact form.
`detail` needs server 0.6.0 (2026-11-18) or newer: an older server rejects it, so
the client repeats the call without it and gets the full result. A note the
server states once for several series (`shared_notes`) is written back into each
row's `context_notes`. A column that is missing on every row (for example
`non_numeric`) is still a column, and a result with no observations comes back
as series metadata rows, not an empty frame; when every series was refused, the frame
is empty.

Errors throw `MapleStatsError` with the server's message, which says how to fix
the call. When the hosted server's limit of 180 requests a minute is hit,
`retry_after` holds the seconds to wait.

## Settings

| Setting | Default |
|---|---|
| `Client(; url=...)` or `MAPLESTATS_URL` | `https://mcp.maplestats.danielstats.io/mcp` |
| `Client(; token=...)` or `MAPLESTATS_TOKEN` | none (only a self-hosted server with `MAPLE_AUTH_TOKEN` needs one) |
| `Client(; timeout=...)` | 240 s (the hosted server lets a call run 230 s) |

```julia
local_server = Client(; url="http://127.0.0.1:8000/mcp")
search_tools("rent Calgary"; client=local_server)
```

## Develop

```julia
using JuliaFormatter; format(".")      # .JuliaFormatter.toml: blue style
using Pkg; Pkg.test()                   # recorded responses, no network
```

Set `MAPLESTATS_LIVE=1` to add one call to the hosted server. The recorded
responses in `test/fixtures/` come from `clients/record_fixtures.py`, which
refreshes the fixtures of every client.
