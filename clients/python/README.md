# maplestats (Python)

A small Python client for the hosted [MapleStats MCP](https://maplestats.danielstats.io/)
server: Canadian open data from Statistics Canada, the Bank of Canada, CMHC,
provincial agencies and city portals, returned as polars frames with their
citations. It calls the server's `/mcp` endpoint over plain HTTP and needs no
MCP SDK. Design: [`docs/clients.md`](https://github.com/dsanchezp18/maplestats-mcp/blob/main/docs/clients.md).

```bash
pip install maplestats
```

The development version installs from GitHub:

```bash
pip install "git+https://github.com/dsanchezp18/maplestats-mcp#subdirectory=clients/python"
```

## Use

A query is lazy: nothing is sent until it is used. It is used by `.collect()`,
`.citation`, `.code()`, `len(q)`, `q["value"]`, any polars DataFrame method
(`q.select(...)`, `q.to_pandas()`, which needs pandas and pyarrow), or by showing
it in a notebook or with `print`. It runs once and keeps the result.

```python
import maplestats as ms
import polars as pl

ms.search("consumer price index", limit=3)  # see "Find data" below

cpi = ms.table("18-10-0004").filter(geo=["Canada", "Alberta"], products="All-items")
latest = cpi.tail(3)
latest.collect()  # polars.DataFrame
latest.citation  # one line per series
latest.code("r")  # a script that reads it from Statistics Canada
```

```text
shape: (6, 14)
┌────────────┬───────────┬─────────────────────────────┬───────┬───┐
│ ref_date   ┆ geography ┆ products_and_product_groups ┆ value ┆ … │
│ date       ┆ str       ┆ str                         ┆ f64   ┆   │
╞════════════╪═══════════╪═════════════════════════════╪═══════╪═══╡
│ 2026-09-01 ┆ Canada    ┆ All-items                   ┆ 170.0 ┆ … │
│ 2026-10-01 ┆ Canada    ┆ All-items                   ┆ 170.4 ┆ … │
│ 2026-11-01 ┆ Canada    ┆ All-items                   ┆ 169.3 ┆ … │
│ 2026-09-01 ┆ Alberta   ┆ All-items                   ┆ 178.6 ┆ … │
│ 2026-10-01 ┆ Alberta   ┆ All-items                   ┆ 179.0 ┆ … │
│ 2026-11-01 ┆ Alberta   ┆ All-items                   ┆ 178.0 ┆ … │
└────────────┴───────────┴─────────────────────────────┴───────┴───┘

['Statistics Canada. Table 18-10-0004-01, Consumer Price Index, monthly, not seasonally adjusted. Vector v41690973. Released 2026-12-14.',
 'Statistics Canada. Table 18-10-0004-01, Consumer Price Index, monthly, not seasonally adjusted. Vector v41692327. Released 2026-12-14.']
```

`filter()` takes a table's dimensions by name or first words (`geo`, `products`):
a member, a list, `"all"`, `geo="provinces"` (the ten provinces), a function of
the member name, or a polars expression (`pl.col("gender") == "Women+"`), which
picks members the same way. A member that does not exist is an error, also in
`!=` and `~is_in`. `tail(n)` keeps the n latest periods of each series and
`between("2024-01", "2024-12")` keeps a range. Steps apply in the order written:
`.tail(12).filter(pl.col("value") > 170)` looks at the last 12 periods,
`.filter(pl.col("value") > 170).tail(12)` at the last 12 that pass.

- Without `tail` or `between` the whole history comes back, in several requests
  when the server trims it. What cannot be returned whole raises.
- One query fetches at most 300 series, as in the R package; use `ms.download`
  for more.
- The period column is `ref_date`, a date, for tables, series, CMHC, Alberta and
  downloads.
- A dimension left out gets its total or headline member. When there is none,
  the error lists every dimension still missing and a call to paste.

```python
ms.table("18-10-0004", transform="yoy_pct_change").filter(
    geo="Canada", products="All-items"
).between("2026-09").collect()

# Bank of Canada series and StatCan vectors
ms.series(["FXUSDCAD", "V39079"]).tail(3).collect()
ms.series("v41690973").between("2026-09", "2026-11").collect()

# CMHC: one row per period and column of CMHC's table, with its quality letter
rents = ms.cmhc("Vacancy Rate", "Rms")
rents.filter(geo="Toronto", dwelling_type="Apartment", bedroom_type="Total").tail(
    3
).collect()
```

```text
┌────────────┬───────────┬───────────────┬──────────────┬───────┬─────────┐
│ ref_date   ┆ geography ┆ dwelling_type ┆ bedroom_type ┆ value ┆ quality │
╞════════════╪═══════════╪═══════════════╪══════════════╪═══════╪═════════╡
│ 2024-10-01 ┆ Toronto   ┆ Apartment     ┆ Total        ┆ 2.5   ┆ a       │
│ 2025-10-01 ┆ Toronto   ┆ Apartment     ┆ Total        ┆ 3.0   ┆ a       │
│ 2026-10-01 ┆ Toronto   ┆ Apartment     ┆ Total        ┆ 3.6   ┆ a       │
└────────────┴───────────┴───────────────┴──────────────┴───────┴─────────┘
```

```python
# Alberta Economic Dashboard: 6.4, 7.3, 6.9 for September to November 2026
ms.alberta("UnemploymentRates_14100287").filter(
    geo="Alberta", sex="Both sexes", age="15 years and over"
).tail(3).collect()

# Institut de la statistique du Québec: a dynamic table, read whole
ms.quebec("epa-emploi-et-taux-de-chomage-regions-administratives").collect()

# Any other tool
ms.query("boc_search_series", query="policy rate", limit=3).collect()

# A whole StatCan table, downloaded once, kept as Parquet, as a LazyFrame
# Same column names and ref_date type as ms.table
ms.download("18-10-0205").filter(pl.col("geography") == "Canada").collect()
```

`ms.download` keeps the file in `MAPLESTATS_CACHE`, else the user's cache folder
(`refresh=True` downloads it again). StatCan answers some networks with a bot
check; the package does not try to get past it. Download the zip in a browser and
pass it: `ms.download("18-10-0205", zip="18100205-eng.zip")`.

## OSFI, IRCC and CRTC

```python
# A bank return line, all banks. OSFI states no unit, and the newest month of a
# total can be far too small: the query warns of both
ms.osfi("banks:M4", data_point="0488").tail(3).collect()

# Permanent residents admitted to Alberta, one total per year
ms.ircc("ODP-PR-PT_IMMCAT", group_by=[], period="year").filter(
    province_territory="Alberta"
).between("2022").collect()

# Mobile average revenue per user
ms.crtc("MB-F12").tail(5).collect()
```

## Trade, Census, weather and other countries

```python
# Car imports from Mexico, the last 12 published months (customs basis,
# current dollars, not seasonally adjusted)
ms.trade("imports", "870323", partner="MX").tail(12).collect()

# Crude oil exported to the United States by two provinces, whole years
ms.trade("exports", "2709", partner="US", province=["AB", "SK"], period="year").between(
    "2023"
).collect()

# 2021 Census: population and median household income
ms.census([1, 229], ["Calgary", "Edmonton"]).collect()

# Calgary International, July 2025
ms.climate("3031092").between("2025-07", "2025-07").collect()

# GDP per person in the G7, and unemployment in three countries
ms.worldbank("NY.GDP.PCAP.PP.KD", compare="G7").between("2020").collect()
ms.oecd("unemployment_rate", compare=["USA", "GBR"]).between("2022").collect()
```

Trade comes from a Statistics Canada web application, not a published API, and
StatCan may block it or its code lists. Some commodity names and the units then
come from stored lists or are missing (a warning says so), and `.code()` has no
script for it. Census years before 2021 are not covered: StatCan blocks
scripted downloads of them.

## Find data

`ms.search()` asks every source at once (the server's `data_search`) and returns
a polars frame, best match first: `source`, `id`, `title`, `description`, `kind`,
`tool`, `arguments` (JSON text), `needs`, `period`, `url`, `score`, `also_in`.
A row carries what fetches it, so `ms.query()` takes it as it is.

```python
found = ms.search("policy rate")
found.select("source", "id", "title", "tool")
ms.query(found.row(0, named=True)).collect()  # or ms.query(found[0])

# The id of a StatCan table or a Bank of Canada series starts a query too
ms.series(found["id"][0]).tail(5).collect()
ms.search("consumer price index", source="statcan", limit=5)
ms.table("18-10-0004")

# A place in the query brings its city or provincial portals
ms.search("building permits Ottawa")

cmhc = ms.search("vacancy rate", source="cmhc")
ms.cmhc(cmhc["id"][0])  # "Primary Rental Market/Vacancy Rate (%)"
```

`source` takes one or more of a source (`"statcan"` tables, `"boc"`, `"cmhc"`,
`"eurostat"`, `"ckan:on"`), a family (`"ckan"`, `"socrata"`, `"arcgis_hub"`,
`"sdmx"`), a city or province name, or a group (`"statcan"`, `"federal"`,
`"provincial"`, `"cities"`, `"international"`, `"tools"`). `"alberta"` is the
Alberta Economic Dashboard and `"quebec"` the Institut de la statistique du
Québec. Without it every source is asked (city portals only when the query
names the city). `limit` (20, at most 100), `per_source` and `timeout_seconds`
(2 to 40) bound the search; `lang="fr"` searches in French.

A source that does not answer raises one warning and is listed in `found.failed`;
those not asked are in `found.skipped` (a polars operation returns a frame without
these). `needs` names the arguments the search could not fill: give them to
`ms.query(row, name=value)`. A StatCan table row runs its metadata tool; use
`ms.table()` for the data.

## The low-level layer

```python
import maplestats as ms

# Find a tool: name, description, arguments and input schema, best match first
ms.search_tools("bank of canada exchange rate")

# Run it and get rows
result = ms.get_data("boc_get_observations", series_names=["FXUSDCAD"], recent=5)
result.data  # polars.DataFrame
result.citation  # ["Source: boc. https://www.bankofcanada.ca/valet/... (queried ...)"]
result.provenance  # source, URL, dates, licence, caveats
result.left_out  # fields of the result beside the rows

# A StatCan series carries its own citation (table, vector, release date)
lfs = ms.get_data("wds_get_data_from_vectors", vector_ids=[2062815], latest_n=12)
lfs.citation

# The raw result, as the server returns it (every field, the whole provenance)
ms.call_tool("boc_get_observations", series_names=["FXUSDCAD"], recent=5)

# The server's compact answer: a list of six or more rows is one CSV text block
ms.call_tool(
    "boc_get_observations", detail="brief", series_names=["FXUSDCAD"], recent=30
)

# Which tools to call for a question that spans sources
ms.plan_query("How has rent in Calgary changed against wages?")

# A script that fetches the same data straight from the publisher, for a
# replication package
code = ms.reproduce_code(
    "boc_get_observations", {"series_names": ["FXUSDCAD"], "recent": 5}
)
print(code["scripts"][0]["code"])
```

`get_data` takes the result's largest list of objects as the rows (a series'
observations become one row each, carrying the series' fields), turns nested
fields into `parent_child` columns and cleans names to snake_case. It does not
convert types: dates stay text. The rows of a SQL query tool (`wds_query_series`) are read by
column name; a query that matches nothing gives an empty frame with those columns.

With a tool's `transform` or `frequency`, the values MapleStats computes are in the
column `transformed_value`, with `transformed_unit` and `transformed_formula`, and
`value` stays as published. The Bank of Canada's are in one column per series
(`transformed_fxusdcad`), with the unit and formula in `result.left_out`.
When `frequency` combines months into quarters or years, each combined period is a row
and there is no published `value`.

`get_data` warns once when the server could not return some of the series, naming them, when the result
says rows were cut or is not complete, and when no rows came back but the server says
why, quoting the limits. `result.left_out["failed"]`
holds each refused series with its reason. A tool's standing limits do not warn: read
them in `result.provenance["limits"]`. A result that states only a total of matches,
without saying how many rows it returned, does not warn: look for the total in
`result.left_out`. A series without observations keeps one row.

`get_data` and `call_tool` ask the server for `detail="full"`: every field the
tool returns, the whole provenance and each list of rows as objects, so the
frame has one column for every field (status codes and `context_*` columns
included). The server's own default, `detail="brief"`, writes a list of six or
more rows as one CSV text block and cuts the provenance, which cannot be read
as rows; only `call_tool` takes `detail`, for when you want that compact form.
`detail` needs server 0.6.0 (2026-11-18) or newer: an older server rejects it, so
the client repeats the call without it and gets the full result. A note the
server states once for several series (`shared_notes`) is written back into each
row's `context_notes`. A column that is null on every row (for example
`non_numeric`) is still a column, and a result with no observations comes back
as series metadata rows, not an empty frame; when every series was refused, the frame
is empty.

Errors from the server raise `maplestats.MapleStatsError` with its message,
which says how to fix the call. A busy server (HTTP 503 with `Retry-After`) is
asked again after 2, 5 and 10 s. `maplestats.RateLimited` (a subclass) means the
hosted server's limit of 180 requests a minute; it carries `retry_after`. A reply that is not
complete within the timeout raises `httpx.ReadTimeout`.

## What is sent, and terms of use

Each request goes to the server you point the client at (the hosted one by
default). It carries a user agent naming the client and its version, the tool
name and the arguments, search text or question you pass, and the token when you
set one. Do not put personal or confidential information in them.

The data belong to their publishers. Each publisher's licence or terms of use
apply: read them in `result.provenance` before you reuse or redistribute the data,
and read `result.provenance.get("caveats")` for quality warnings. The MIT licence
of this package covers the client code only.

## Settings

| Setting | Default |
|---|---|
| `Client(url=...)` or `MAPLESTATS_URL` | `https://mcp.maplestats.danielstats.io/mcp` |
| `Client(token=...)` or `MAPLESTATS_TOKEN` | none (only a self-hosted server with `MAPLE_AUTH_TOKEN` needs one) |
| `Client(timeout=...)` | 240 s (the hosted server lets a call run 230 s) |

```python
with ms.Client(url="http://127.0.0.1:8000/mcp") as local:
    local.search_tools("rent Calgary")
```

## Develop

```bash
uv sync
uv run ruff format . && uv run ruff check .
uv run pyright
uv run pytest                      # recorded responses, no network
MAPLESTATS_LIVE=1 uv run pytest    # adds one call to the hosted server
```

The recorded responses in `tests/fixtures/` come from
`clients/record_fixtures.py`, which calls the hosted server and refreshes the
fixtures of every client.
