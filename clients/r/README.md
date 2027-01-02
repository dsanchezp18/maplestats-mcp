# maplestats (R)

Canadian open data from Statistics Canada, the Bank of Canada, CMHC, provincial
agencies and city portals, returned as tibbles with their citation attached.
Statistics Canada, Bank of Canada and CMHC data come straight from the publisher;
the rest comes through the hosted [MapleStats MCP](https://maplestats.danielstats.io/)
server (see [Where the data come from](#where-the-data-come-from)). Design:
[docs/clients.md](https://github.com/dsanchezp18/maplestats-mcp/blob/main/docs/clients.md).

Install the development version from GitHub:

```r
pak::pak("dsanchezp18/maplestats-mcp/clients/r")
```

## Find data

`maple_search()` asks every source at once (the server's `data_search`) and
returns a tibble, best match first. Each row has the `tool` and `arguments`
that fetch it, so `maple_query(found[1, ])` runs it.

```r
library(maplestats)

found <- maple_search("policy rate")
found[c("source", "id", "title", "tool")]
maple_query(found[1, ]) |> collect()

# The id of a StatCan table or a Bank of Canada series starts a query too
maple_series(found$id[[1]]) |> slice_tail(n = 5)
tables <- maple_search("consumer price index", source = "statcan", limit = 5)
maple_table("18-10-0004")

# A place in the query brings its city or provincial portals
maple_search("building permits Ottawa")

cmhc <- maple_search("vacancy rate", source = "cmhc")
maple_cmhc(cmhc$id[[1]]) # "Primary Rental Market/Vacancy Rate (%)"
```

`source` takes one or more of a source (`"statcan"` tables, `"boc"`, `"cmhc"`,
`"eurostat"`, `"ckan:on"`), a family (`"ckan"`, `"socrata"`, `"arcgis_hub"`,
`"sdmx"`), a city or province name, or a group (`"statcan"`, `"federal"`,
`"provincial"`, `"cities"`, `"international"`, `"tools"`). `"alberta"` is the
Alberta Economic Dashboard and `"quebec"` the Institut de la statistique du
Québec. Without it every source is asked (city portals only when the query
names the city). `limit` (20, at most 100), `per_source` and `timeout_seconds`
(2 to 40) bound the search; `lang = "fr"` searches in French.

A source that does not answer is named in a warning (class
`maplestats_warning`) and listed in `attr(found, "failed")`; those not asked
are in `attr(found, "skipped")`. `needs` names the arguments the search could
not fill: give them to `maple_query()` by name, as in
`maple_query(row, name = value)`. A StatCan table row runs its metadata
tool; use `maple_table()` for the data.

## Pipelines

Start a query and narrow it with `dplyr`. It runs when you print or use it, and
keeps what it fetched; build it again to fetch newer data.

| Step | Functions |
|---|---|
| Find data | `maple_search()`, over every source; see [Find data](#find-data) |
| Start a query | `maple_table()`, `maple_series()`, `maple_cmhc()`, `maple_alberta()`, `maple_quebec()`, `maple_osfi()`, `maple_ircc()`, `maple_crtc()`, `maple_trade()`, `maple_census()`, `maple_climate()`, `maple_worldbank()`, `maple_oecd()`, `maple_query()` (any other tool) |
| Narrow it | `dplyr::filter()`, `dplyr::slice_tail(n = )` |
| Run it | print it, plot it or use it; `dplyr::collect()` gives the tibble |
| Constant dollars | `maple_deflate()`; see [Constant dollars](#constant-dollars) |
| Cite and reproduce | `maple_citation()`, `maple_code()` |
| A whole StatCan table | `maple_download()` (needs `arrow`); `maple_cache_list()`, `maple_cache_clear()` |

```r
library(maplestats)
library(dplyr)

cpi <- maple_table("18-10-0004") |>
  filter(
    geo %in% c("Canada", "Alberta"),
    products == "All-items",
    ref_date >= "2024"
  ) |>
  collect()

maple_citation(cpi)

# Year-over-year change of a StatCan vector
maple_series("v41690973", transform = "yoy_pct_change") |>
  slice_tail(n = 12) |>
  collect()

# A Bank of Canada series, and the R script that fetches it without MapleStats
rates <- maple_series("FXUSDCAD") |> slice_tail(n = 5)
collect(rates)
writeLines(maple_code(rates, "r"), "00_download_boc.R")

# CMHC, and the Alberta Economic Dashboard
maple_cmhc("Vacancy Rate", geography = "Toronto") |>
  filter(bedroom_type == "Total", ref_date >= "2015") |>
  collect()

maple_alberta("UnemploymentRates_14100287") |>
  filter(geo_name == "Alberta", sex == "Both sexes", age == "15 years and over") |>
  slice_tail(n = 12) |>
  collect()

# A whole table, kept on disk and read without loading it
maple_download("18-10-0004") |>
  filter(geography == "Canada", products_and_product_groups == "All-items") |>
  collect()
```

You rarely need `collect()`. Printing, `ggplot2::ggplot()`, `as.data.frame()`,
`as_tibble()`, `write.csv()`, `head()`, `tail()`, `maple_citation()`, `maple_code()`, `mutate()`,
`select()`, `rename()`, `arrange()`, `group_by()`, `summarise()`, `count()`,
`distinct()`, `pull()` and joins that start from the query run it themselves:

```r
library(ggplot2)

maple_series("FXUSDCAD") |>
  slice_tail(n = 250) |>
  ggplot(aes(ref_date, value)) +
  geom_line()
```

`$`, `[`, `nrow()`, `dim()` and `summary()` run it too. You do need
`collect()` for functions that read the object's structure (`lm()`, `tidyr`
verbs), for `maple_download()`'s `arrow` dataset, and for the other `dplyr` verbs:
`slice()`, `slice_head()`, `slice_min()`, `slice_max()`, `slice_sample()`,
`relocate()`, `rename_with()`, `transmute()`, `reframe()`, `tally()`,
`add_count()`, `rowwise()`, `group_split()`, `semi_join()`, `anti_join()`,
`cross_join()`, `nest_join()` and `ungroup()`. On a query, those stop and say so.

### Constant dollars

```r
# Average hourly wages in 2020 dollars, in a new column `value_real`
maple_table("14-10-0064") |>
  filter(
    geo == "Canada", wages == "Average hourly wage rate",
    type == "Both full- and part-time employees",
    ref_date >= "2015", ref_date <= "2024"
  ) |>
  maple_deflate(value, base = 2020)

# With another index: any query or data frame with `ref_date` and `value`
alberta <- maple_table("18-10-0004") |>
  filter(geo == "Alberta", products == "All-items")
maple_table("14-10-0064") |>
  filter(geo == "Alberta", wages == "Average hourly wage rate", ref_date == "2024") |>
  maple_deflate(value, base = "2020-Q1", index = alberta)
```

You choose the column and the base (a year, a quarter or a month). Each value is
multiplied by the average index of the base and divided by the average index of the
whole period it covers. The default index is the all-items CPI for Canada (table
18-10-0004, not seasonally adjusted), read from Statistics Canada; the MapleStats server is
not used. The function refuses no column: it warns when one is already real (constant or
chained dollars, "at 2017 prices", a volume index, a name ending in `_real`), is not an
amount of money (a percentage, an index, a count, an exchange rate), has no known unit, or covers fiscal or academic
years. A value whose whole period the index does not cover, such as the current year, is
`NA`, with a warning that gives the dates; a base it does not cover is an error. One index applies to every
row: to give each province its own, deflate each province's rows apart.

### OSFI, IRCC and CRTC

```r
# Cash held at the Bank of Canada and other regulated institutions, all banks.
# OSFI states no unit, and the newest month of a total can be far too small.
maple_osfi("banks:M4", data_point = "0488") |>
  slice_tail(n = 3) |>
  collect()

# Permanent residents admitted to Alberta, one total per year
maple_ircc("ODP-PR-PT_IMMCAT", group_by = character(), period = "year") |>
  filter(province_territory == "Alberta", ref_date >= "2022") |>
  collect()

# Mobile average revenue per user
maple_crtc("MB-F12") |>
  slice_tail(n = 5) |>
  collect()
```

### Trade, Census, weather and other countries

```r
# Car imports from Mexico, the last 12 published months (customs basis,
# current dollars, not seasonally adjusted)
maple_trade("imports", "870323", partner = "MX") |>
  slice_tail(n = 12) |>
  collect()

# Crude oil exported to the United States by two provinces, whole years
maple_trade("exports", "2709",
  partner = "US", province = c("AB", "SK"), period = "year"
) |>
  filter(ref_date >= "2023") |>
  collect()

# 2021 Census: population and median household income
maple_census(c(1, 229), c("Calgary", "Edmonton")) |>
  collect()

# Calgary International, July 2025
maple_climate("3031092") |>
  filter(ref_date >= "2025-07", ref_date <= "2025-07") |>
  collect()

# GDP per person in the G7, and unemployment in three countries
maple_worldbank("NY.GDP.PCAP.PP.KD", compare = "G7") |>
  filter(ref_date >= "2020") |>
  collect()
maple_oecd("unemployment_rate", compare = c("USA", "GBR")) |>
  filter(ref_date >= "2022") |>
  collect()
```

Trade comes from a Statistics Canada web application, not a published API, and
StatCan may block it or its code lists. Some commodity names and the units then
come from stored lists or are missing (a message says so), and `maple_code()`
has no script for it. Census years before 2021 are not covered: StatCan blocks
scripted downloads of them.

### Where downloads are kept

`maple_download()` writes Parquet copies to the folder in the
`MAPLESTATS_CACHE` environment variable, else to
`tools::R_user_dir("maplestats", "cache")`. Nothing else is written to disk,
and the copies stay until you remove them:

```r
maple_cache_list()
maple_cache_clear("18-10-0004") # one table
maple_cache_clear()             # every copy
```

Results are long: one row per series and period, with `ref_date` as a `Date`,
the same day again in `date` (the column name `cansim` users know) and `value`. A Bank of Canada result has a `series` column, not one column per
series. A join by `ref_date` keeps one `date` column.
A join keeps the citations of both sides; `maple_code()` refuses a
joined result, so call it on each query.

How `filter()` works:

* On a StatCan table, a condition on one dimension (`==`, `%in%`, `!=`,
  `str_detect()`, `startsWith()`) is matched against the table's members, and
  only those series are requested. A dimension goes by its column name, its
  name (backticked if it has spaces), its first word (`products`) or, for the
  first one, `geo`. `geo == "provinces"` means the ten provinces and `"all"`
  every member. `maple_members()` lists a table's members.
* A name on the left is always the dimension. On the right, your own variables
  are read when `filter()` is called (`geo == where`, or `.env$where`).
* A value that is not a member is an error, under `!=`, `!` and `|` too.
* A dimension with no total needs a filter; the error lists the dimensions and
  gives a call to paste.
* Conditions on `ref_date` or `date` narrow the request. `"2024"`, `"2024-03"`
  and `"2024-Q1"` mean the whole period.
* Anything else (on `value`, or across columns) is applied after the rows
  arrive.
* On a collected tibble, `filter()` takes the same dimension names and dates. There a
  column comes before a variable of yours with the same name, as in `dplyr`; `.env$x`
  is always the variable. `maple_download()` takes the dates, and its columns by name.
* `slice_tail(n = )` on a query keeps the latest `n` periods of **each
  series** (a message says so when there are several), and so it does on
  `maple_download()`, before `select()` or `summarise()`. After `collect()` it is
  `dplyr`'s: the last `n` rows of the tibble.

A query returns the whole history unless you narrow it, asking in several
requests when one would be too large. It stops with an error rather than
return part of a result, and a query is limited to 300 series: beyond that, use
`maple_download()`.

CMHC, Alberta and Quebec take the same verbs, applied to their own columns.
Quebec tables arrive as the publisher lays them out, in French unless you give
`lang = "en"`. For British Columbia, use
the [bcdata](https://github.com/bcgov/bcdata) package; this one does not repeat
it. Other sources are reachable with `maple_query()`.

## Where the data come from

| Functions | Where they go |
|---|---|
| `maple_table()`, `maple_members()`, `maple_series()` with a vector, `maple_deflate()` | Statistics Canada's Web Data Service |
| `maple_download()` | Statistics Canada's file of the whole table |
| `maple_series()` with a Bank of Canada name | The Bank of Canada's Valet API |
| `maple_cmhc()` | CMHC's Housing Market Information Portal |
| `maple_search()`, `maple_code()`, `maple_query()`, `maple_alberta()`, `maple_quebec()`, `maple_osfi()`, `maple_ircc()`, `maple_crtc()`, `maple_trade()`, `maple_census()`, `maple_climate()`, `maple_worldbank()`, `maple_oecd()` and the functions under [Every tool](#every-tool) | The MapleStats server |

The first four rows work when the MapleStats server is down. `transform`,
`frequency` and the other computations of `maple_table()` and `maple_series()` run on
your computer, with the server's rules.

Requests to a publisher are spaced (20 a second to Statistics Canada, 10 to the
Bank of Canada, 2 to CMHC) and a busy one is asked again twice. When a publisher
answers with a check that only a person in a browser can pass, the call stops with an error
of class `maplestats_blocked`; nothing tries to get past it. Statistics Canada locks
its data from midnight to 8:30 a.m. Eastern while it updates them. CMHC has no API, so
`maple_cmhc()` reads the portal's pages and its CSV export, and can stop working if
they change; the first query for a metropolitan area takes longer, because it reads
the list of areas of every province.

## What is sent, and on what terms

A publisher receives the request for its data and a `maplestats-r/<version>` user
agent. A call to the MapleStats server sends the same user agent, the tool name and
its arguments (your search words included), and your token if you set one.
Nothing else from your session or files is sent.

The data belong to their publishers. Read `attr(x, "provenance")$licence` and
`$commercial_use` for the terms that apply to a result, and `$caveats` for what
to know before you use a figure. Data read straight from a publisher carry the
licence, and for CMHC which places a table covers, but not the server's other notes.

## Every tool

The pipelines cover the main sources. These reach everything the server offers:

```r

# Find a tool: name, description, arguments and input schema, best match first
maple_search_tools("bank of canada exchange rate")

# Run it and get rows. Wrap a length-one vector in I() when the tool
# expects an array.
usd_cad <- maple_get_data(
  "boc_get_observations",
  series_names = I("FXUSDCAD"),
  recent = 5
)
attr(usd_cad, "citation")
attr(usd_cad, "provenance")$licence

# A StatCan series carries its own citation (table, vector, release date)
unemployment <- maple_get_data(
  "wds_get_data_from_vectors",
  vector_ids = I(2062815),
  latest_n = 12
)
attr(unemployment, "citation")

# The raw result, as the server returns it (every field, the whole provenance)
maple_call_tool("boc_get_observations", series_names = I("FXUSDCAD"), recent = 5)

# The server's compact answer: a list of six or more rows is one CSV text block
maple_call_tool(
  "boc_get_observations",
  series_names = I("FXUSDCAD"),
  recent = 30,
  detail = "brief"
)

# Which tools to call for a question that spans sources
maple_plan_query("How has rent in Calgary changed against wages?")

# A script that fetches the same data straight from the publisher, for a
# replication package
code <- maple_reproduce_code(
  "boc_get_observations",
  list(series_names = I("FXUSDCAD"), recent = 5)
)
writeLines(code$scripts[[1]]$code, "code/cleaning/00_download_boc.R")
```

`maple_get_data()` takes the result's largest list of objects as the rows (a
series' observations become one row each, carrying the series' fields), turns
nested fields into `parent_child` columns and cleans names to snake_case, as
`janitor::clean_names()` does. It does not convert types: parse dates with
`lubridate::ymd()` yourself. The attributes are `citation`, `provenance`,
`left_out` (fields of the result beside the rows), `tool` and `arguments`;
`summarise()` drops them, so read them before it. The rows of
a SQL query tool (`wds_query_series`) are read by column name; a query that matches
nothing gives an empty tibble with those columns.

With a tool's `transform` or `frequency`, the values MapleStats computes are in the
column `transformed_value`, with `transformed_unit` and `transformed_formula`, and
`value` stays as published. The Bank of Canada's are in one column per series
(`transformed_fxusdcad`), with the unit and formula in `attr(x, "left_out")`.
When `frequency` combines months into quarters or years, each combined period is a row
and there is no published `value`.

`maple_get_data()` warns once (class `maplestats_warning`) when the server could not return
some of the series, naming them, when the result
says rows were cut or trimmed to fit the server's size budget, or is not complete, and when no rows came back but the server says
why, quoting the limits. `attr(x, "left_out")$failed` holds each refused series with its reason. A tool's
standing limits do not warn: read them in `attr(x, "provenance")$limits`. A result that
states only a total of matches, without saying how many rows it returned, does not warn:
look for the total in `attr(x, "left_out")`. A series without observations keeps one
row.

Two tools have an argument called `tool` themselves. Give the tool's name first and
unnamed: `maple_get_data("docs_find_data_documentation", tool = "boc_get_observations")`.

`maple_get_data()` and `maple_call_tool()` ask the server for `detail = "full"`:
every field the tool returns, the whole provenance and each list of rows as
objects, so the tibble has one column for every field (status codes and
`context_*` columns included). The server's own default, `detail = "brief"`,
writes a list of six or more rows as one CSV text block and cuts the
provenance, which cannot be read as rows; only `maple_call_tool()` takes
`detail`, for when you want that compact form. `detail` needs server 0.6.0
(2026-11-18) or newer: an older server rejects it, so the client repeats the
call without it and gets the full result. A note the server states once for
several series (`shared_notes`) is written back into each row's
`context_notes`. A column that is null on every row (for example
`non_numeric`) is still a column, and a result with no observations comes back
as series metadata rows, not an empty tibble; when every series was refused, the tibble
is empty.

Errors are conditions of class `maplestats_error` with the server's message,
which says how to fix the call. A `maplestats_rate_limited` error (the hosted
server allows 180 requests a minute) carries `retry_after`. A busy server (503)
is asked again after 2, 5 and 10 seconds.

## Settings

| Setting | Default |
|---|---|
| `maple_client(url = )` or `MAPLESTATS_URL` | `https://mcp.maplestats.danielstats.io/mcp` |
| `maple_client(token = )` or `MAPLESTATS_TOKEN` | none (only a self-hosted server with `MAPLE_AUTH_TOKEN` needs one) |
| `maple_client(timeout = )` | 240 s (the hosted server lets a call run 230 s) |

```r
local <- maple_client(url = "http://127.0.0.1:8000/mcp")
maple_search_tools("rent Calgary", client = local)
```

## Develop

```r
styler::style_pkg(indent_by = 2, scope = "tokens")
lintr::lint_package()
roxygen2::roxygenise()
testthat::test_local()        # recorded responses, no network
```

Set `MAPLESTATS_LIVE=1` to add one call to the hosted server. The recorded
responses in `tests/testthat/fixtures/` come from `clients/record_fixtures.py`,
which refreshes the fixtures of every client.
