# maplestats 0.1.3

* `maple_deflate()` puts a column in the dollars of a year, quarter or month, by the
  all-items Consumer Price Index for Canada or an index you give. It deflates
  whatever you choose, and warns when the column is already real, is not an amount
  of money or has no known unit.

# maplestats 0.1.2

* `maple_table()`, `maple_members()`, `maple_series()`, `maple_download()` and
  `maple_cmhc()` read Statistics Canada, the Bank of Canada and CMHC directly, and
  work when the MapleStats server is down. Arguments, columns, values and citations
  are the same. `attr(x, "provenance")` holds fewer fields for them: the source, URL,
  time and licence, and for CMHC the coverage. The other sources, `maple_search()`
  and `maple_code()` still need the server.
* `slice_tail()` on a 2021 Census table (98-10) keeps the latest periods of each
  series; it kept one series in all.
* `maple_cmhc()` says which places a national or provincial construction table
  covers, and when the French and English portals give different tables.
* A long daily StatCan series, such as a rate since 1960, comes back whole; it was
  refused as too large.
* `maple_trade()`, `maple_census()`, `maple_climate()`, `maple_worldbank()` and
  `maple_oecd()` query Canada's trade by HS code, 2021 Census Profile values,
  weather station records, World Bank indicators and OECD comparisons.
* A condition on `ref_date` that keeps part of a yearly or quarterly IRCC total,
  such as `between()`, is refused like a comparison.
* `slice_tail()` and `tail()` on `maple_download()` keep the latest periods of each
  series; they returned the oldest rows.
* `maple_cmhc()` gives a `ref_date` for quarters ("2026/Q3"), years and periods such
  as "Oct 2026".
* `status` gives the reason a value is withheld for confidentiality, not "normal".

# maplestats 0.1.1

First release.

* Pipelines: `maple_table()`, `maple_series()`, `maple_cmhc()`,
  `maple_alberta()`, `maple_quebec()` and `maple_query()` start a query that
  `dplyr`'s `filter()`, `slice_tail()` and `collect()` narrow and run.
* `maple_osfi()`, `maple_ircc()` and `maple_crtc()` query OSFI financial
  returns, IRCC monthly immigration tables and CRTC telecom market tables.
* Results are long, with `ref_date` as a `Date`; `maple_members()` lists a
  table's members, and `filter()` takes `"provinces"` and `"all"`.
* Printing a query runs it and keeps the rows; `ggplot2`, `as.data.frame()`
  and `as_tibble()` take a query without `collect()`.
* `maple_download()` keeps a whole StatCan table on disk as Parquet and reads it
  with `arrow`.
* `maple_search()` searches every source at once; `maple_query()` takes one of
  its rows. `maple_citation()` and `maple_code()`.
* `maple_get_data()` warns when the server trimmed a result to its size budget.
* A busy server (HTTP 503) is asked again after 2, 5 and 10 seconds.
* Column names keep the digits of subscripts (`co2_t`), and lists joined into
  a cell write logicals as `True` and `False`, as the Python client does.
* `maple_search_tools()` keeps `null` defaults in `input_schema`.
* `maple_cmhc()` takes the `id` of a `maple_search()` row as `series`, and reads
  French tables and tables without a column breakdown.
* `maple_cache_list()` and `maple_cache_clear()` show and remove the copies
  `maple_download()` keeps; the `MAPLESTATS_CACHE` folder is used when set.
* A malformed server reply is a `maplestats_error`.
* `slice()`, `slice_head()`, `relocate()`, `semi_join()`, `anti_join()` and
  `ungroup()` on a query say to `collect()` first.
