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
Pkg.add("DataFrames") # the examples below load it
```

## Pipelines

Start a query, narrow it with Julia's own `filter` and `last`, and run it with
`collect` or `DataFrame`. At the REPL or in a notebook, showing a query (leave off
the `;`) runs it and prints the rows. A query runs once and keeps them, so a later
`collect` sends nothing; `filter` and `last` make a new query. Nothing else sends a
request.

```julia
using MapleStats, DataFrames

cpi = maple_table("18-10-0004") |>
    filter("Geography" => "Canada") |>
    filter("Products and product groups" => "All-items") |>
    q -> last(q, 3) |>
    DataFrame

select(cpi, :ref_date, :value)
maple_citation(cpi)
```

Output on 2026-12-30:

```
3×2 DataFrame
 Row │ ref_date    value
     │ Date        Float64
─────┼─────────────────────
   1 │ 2026-09-01    170.0
   2 │ 2026-10-01    170.4
   3 │ 2026-11-01    169.3

["Statistics Canada. Table 18-10-0004-01, Consumer Price Index, monthly, not seasonally adjusted. Vector v41690973. Released 2026-12-14."]
```

| Call | What it does |
|---|---|
| `maple_search(words; source=nothing)` | find data in every source (see Find data) |
| `maple_query(found[1, :])` | the query of a search row |
| `maple_table(id)`, `maple_series(names)`, `maple_query(tool; ...)` | start a query |
| `maple_cmhc(series)`, `maple_alberta(table)`, `maple_quebec(table)` | CMHC and provincial tables |
| `maple_osfi(return_id)`, `maple_ircc(table)`, `maple_crtc(table)` | OSFI returns, IRCC monthly and CRTC market tables |
| `maple_trade(direction, hs_code)`, `maple_census(characteristic, geography)`, `maple_climate(station)`, `maple_worldbank(indicator)`, `maple_oecd(indicator)` | trade, 2021 Census, weather, other countries |
| `maple_table(id; transform="yoy_pct_change", frequency="annual")` | ask the server to compute |
| `filter(query; Geography="Canada")`, `filter("name" => condition, query)` | keep rows |
| `last(query, n)` | the `n` latest periods of each series |
| `collect(query)`, `DataFrame(query)` | run it |
| `maple_citation`, `maple_code` | cite it, or get a script for the publisher's data |

Bank of Canada series come one row per series and date (`ref_date`, `series`,
`value`, `label`, `unit`), and `ref_date` is a `Date` in every query, as in the
Python and R clients.

## CMHC, Alberta and Quebec

```julia
using MapleStats, DataFrames

vacancy = maple_cmhc("Vacancy Rate"; geography="Toronto") |>
    filter("bedroom_type" => "Total") |>
    q -> last(q, 3) |>
    DataFrame

found = maple_search("vacancy rate"; source="cmhc")
maple_cmhc(found.id[1]) |> q -> last(q, 1) |> DataFrame

maple_alberta("UnemploymentRates_14100287") |>
    filter("geo_name" => "Alberta") |>
    filter("sex" => "Both sexes") |>
    filter("age" => "15 years and over") |>
    q -> last(q, 3) |>
    DataFrame

maple_quebec("epa-emploi-et-taux-de-chomage-regions-administratives") |> DataFrame
```

## OSFI, IRCC and CRTC

```julia
# A bank return line, all banks. OSFI states no unit, and the newest month of a
# total can be far too small: the query warns of both
maple_osfi("banks:M4"; data_point="0488") |> q -> last(q, 3) |> DataFrame

# Permanent residents admitted to Alberta, one total per year
maple_ircc("ODP-PR-PT_IMMCAT"; group_by=String[], period="year") |>
    filter("province_territory" => "Alberta") |>
    filter("ref_date" => >=("2022")) |>
    DataFrame

# Mobile average revenue per user
maple_crtc("MB-F12") |> q -> last(q, 5) |> DataFrame
```

## Trade, Census, weather and other countries

```julia
# Car imports from Mexico, the last 12 published months (customs basis,
# current dollars, not seasonally adjusted)
maple_trade("imports", "870323"; partner="MX") |> q -> last(q, 12) |> DataFrame

# Crude oil exported to the United States by two provinces, whole years
filter(
    "ref_date" => >=("2023"),
    maple_trade("exports", "2709"; partner="US", province=["AB", "SK"], period="year"),
) |> DataFrame

# 2021 Census: population and median household income
maple_census([1, 229], ["Calgary", "Edmonton"]) |> DataFrame

# Calgary International, July 2025
filter("ref_date" => ("2025-07", "2025-07"), maple_climate("3031092")) |> DataFrame

# GDP per person in the G7, and unemployment in three countries
filter("ref_date" => >=("2020"), maple_worldbank("NY.GDP.PCAP.PP.KD"; compare="G7")) |>
DataFrame
filter("ref_date" => >=("2022"), maple_oecd("unemployment_rate"; compare=["USA", "GBR"])) |>
DataFrame
```

Trade comes from a Statistics Canada web application, not a published API, and
StatCan may block it or its code lists. Some commodity names and the units then
come from stored lists or are missing (a warning says so), and `maple_code` has
no script for it. Census years before 2021 are not covered: StatCan blocks
scripted downloads of them.

## Find data

`maple_search` asks every source at once (the server's `data_search`) and returns
a `DataFrame`, best match first, with the `tool` and `arguments` that fetch each
row.

```julia
found = maple_search("policy rate")
found[:, [:source, :id, :title, :tool]]
maple_query(found[1, :]) |> DataFrame

# The id of a StatCan table or a Bank of Canada series starts a query too
maple_series(found.id[1]) |> q -> last(q, 5) |> DataFrame
maple_search("consumer price index"; source="statcan", limit=5)
maple_search("building permits Ottawa")
```

`source` takes one or a vector of a source (`"statcan"` tables, `"boc"`,
`"cmhc"`, `"eurostat"`, `"ckan:on"`), a family (`"ckan"`, `"socrata"`,
`"arcgis_hub"`, `"sdmx"`), a city or province name, or a group (`"statcan"`,
`"federal"`, `"provincial"`, `"cities"`, `"international"`, `"tools"`).
`"alberta"` is the Alberta Economic Dashboard and `"quebec"` the Institut de la
statistique du Québec. Without it every source is asked (city portals only when
the query names the city). `limit` (20, at most 100), `per_source` and
`timeout_seconds` (2 to 40) bound the search; `lang="fr"` searches in French.

A source that does not answer is named in a warning and listed in
`metadata(found, "failed")`; those not asked are in `metadata(found, "skipped")`.
`needs` names the arguments the search could not fill: give them to
`maple_query(found[1, :]; name=value)`. A StatCan table row runs its metadata
tool; use `maple_table` for the data.

The result has `ref_date`, one column per dimension of a table, and `value`. For a
StatCan value withheld for confidentiality, `status` gives the reason; `get_data` keeps
the source's "normal" beside `security_level`.

A condition can be any function, not only what the server takes: on a table's
dimension it is tried on the member names and the matching members are requested
(`filter("Geography" => startswith("New"), q)`). A dimension goes by its English or
French name, its first words (`products`) or `geo`. A value written out
(`"Canada"`, `!=("Canada")`, `!in([...])`) must be a member, or it is an error;
values inside your own function or `@filter` are not checked. On `ref_date`,
conditions such as `>=("2024")` set the period asked for; anything else
(`filter(:value => >(5), q)`, `filter(row -> ..., q)`) is applied to the rows.

The rules for what you get:

- Without `last` or a period condition, the whole history, fetched in pages when the
  server cannot send it at once.
- Never a part: what cannot be fetched whole is an error.
- At most 300 series a query; use `maple_download` beyond that.
- Steps apply in the order written: `filter(:value => >(5), q)` then `last(q2, 3)`
  is the 3 latest periods above 5, the other way round the rows above 5 among the 3
  latest.
- A query that failed at the REPL is not sent again by showing it; `collect` retries.

### With TidierData

[TidierData](https://github.com/TidierOrg/TidierData.jl) is not a dependency of this
package. Its `@filter` and `@slice_tail` work on a query, before `collect`, and on the
result every TidierData verb does:

```julia
using MapleStats, TidierData

@chain maple_table("18-10-0004") begin
    @filter(geography == "Canada", products_and_product_groups == "All-items")
    @filter(ref_date >= "2026-01-01")
    collect
    @mutate(index = value / first(value) * 100)
    @select(ref_date, value, index)
end
```

Dimensions and periods in `@filter` are asked of the server, as with `filter`; other
columns are tested on the rows. Write a dimension as `geography` or
`products_and_product_groups`. On a query, `ref_date` compares with a year, month,
quarter or day, as in `filter`: `@filter(ref_date >= "2024-Q1")` starts on 1 January 2024
and `ref_date > "2024"` in 2025. Text that is not a period, such as `"2024Q1"`, is an
error. After `collect`, `ref_date` is a `Date`: compare it with `Date(2024, 1, 1)`.
`@slice_tail(n=12)` is `last(query, 12)`, the 12 latest periods of each series.
Other verbs (`@mutate`, `@select`, `@arrange`, `@group_by`) come after `collect`.

### Large tables

`maple_download` fetches a whole StatCan table once and keeps it on disk as an
Arrow file; `filter` reads only the columns it tests. It needs two more packages,
`Pkg.add(["Arrow", "CSV"])`:

```julia
using MapleStats, Arrow, CSV

table = maple_download("18-10-0004")
table |>
    filter("Geography" => "Canada") |>
    filter("Products and product groups" => "All-items") |>
    t -> last(t, 12) |>
    DataFrame
```

If StatCan asks for a bot check, the error gives the link: download the zip in a
browser and pass `zip="path/to/file.zip"`.

## Use

`get_data` is the layer underneath: any tool by name.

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

## What is sent, and terms of use

Each call goes to the server at `url` with the user agent
`maplestats-julia/<version>`, the tool's name and the arguments you pass (a search
sends your query), and the token when you set one. No file of yours is read or
uploaded.

The data stay under each publisher's licence and terms of use, which apply to what
you do with them: read `metadata(df, "provenance").licence`, cite with
`metadata(df, "citation")`, and check `metadata(df, "provenance").caveats` for
the fitness-for-use notes on a result.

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
