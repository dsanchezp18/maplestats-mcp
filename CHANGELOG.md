# Changelog

All notable changes are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project
uses [semantic versioning](https://semver.org/) while it is in beta.
Changes not yet released are in [`changelog.d/`](changelog.d/), one file
each; `scripts/build_changelog.py` writes them in here at release time.

## [Unreleased]

## [0.11.0] - 2026-12-30

A search across every source's catalogue (`data_search`), fixes from a live audit of the
whole tool surface, and pipeable interfaces in the R, Python, Julia and Stata clients.
Tools whose publisher closed or blocks the source are retired, a breaking change.

### Added

- `cmhc_get_table_data` takes `year` (and `month`) for a past edition of a breakdown
  table. Before, only the latest edition could be read.
- `data_search`: one search for tables, series, datasets and indicators across
  Statistics Canada, the Bank of Canada, CMHC, provincial and federal
  catalogues, the CKAN, ArcGIS Hub and Socrata portals and the international
  publishers, in English or French. Each result names the tool and arguments
  that fetch it, and the answer lists the sources that failed, were blocked,
  timed out or were not asked.
- `wds_get_data_from_cube_coord` takes `members` (dimension and member names, in
  English or French) and `start_period` / `end_period`, so a known table is read
  in one call. A dimension left out is filled only when its total is unambiguous;
  otherwise the call is refused with every missing dimension and its choices.
- `wds_get_cube_metadata` gives each dimension's `sql_column` in `wds_query_table`.
- `cmhc_get_table_data` gives `dwelling_type`, and the citation names it, so rows
  with apartments are not read as apartments only.
- `cmhc_dt_read_table` reads the figures in a CMHC data table's Excel file, for
  any geography (city Rental Market Report files included) and past edition.
- `ckan_read_resource` and `ckan_describe_resource` open ZIP files of CSV and
  Excel tables (`member`), and `ckan_datastore_aggregate` now counts and totals
  the rows of a file that has no DataStore table (`member`, `sheet`).
- `opendatasoft_vancouver_query_records` takes `group_by`; a grouped query, or a `select` of
  aggregate functions only, returns one row per group (it repeated the same total once per record).
- `detail="table"` on `call_tool`: every field and the whole provenance, as
  `"full"` gives them, with long row lists as CSV text and shared fields stated
  once. `"full"` is unchanged.
- `calc_summary`: the average, change, minimum and maximum of up to 60 StatCan or
  Bank of Canada series over a period, computed on the server.
- Stata 0.6.8: `maplestats download <table>` gets a whole Statistics Canada table once, keeps it
  and loads only the members, periods and variables asked for, without holding the other rows in
  memory. A zip downloaded in a browser is read with `using`, for when StatCan answers with its
  captcha. `maplestats download <tool>` keeps every page of a tool's result.
- Stata 0.6.8: `maplestats series` for vectors and Bank of Canada series, and `latest()` as a
  synonym of `last()`.
- While StatCan's Web Data Service is down or paused, the `wds_` data tools answer from StatCan's full-table file where they can, and say so in the provenance. Where they cannot, the error names the file to download.
- `ckan_search_pdf` also reads a PDF linked from a dataset, when the file is on the portal's own government host and that host's robots.txt allows it.
- `statcan_census_profile_get_data` accepts place names (`Toronto`, `Kingston, ON`) as well as DGUIDs. An ambiguous name is refused with the candidates.

### Changed

- Shorter server instructions (essentials in the first 2,000 characters),
  `search_tools`, `call_tool` and `plan_query` descriptions and plan guidance;
  `plan_query` uses the short form of the fitness notes.
- Fewer input tokens per answer: the server instructions are about a third
  shorter, with the same tool prefixes and rules; brief catalogue results carry
  shorter notes, leave out the usual "current" archive status and give a table's
  release as a date.
- `search_tools` shows the shape of object arguments (a filter's `column`, `op`
  and `value`; a member map) and four tools say how to call them in their one-line
  description, so fewer first calls fail.
- `reproduce_code`: a SAS program for a CSV or zipped CSV download has an
  `opensas` switch, so it also runs on OpenSAS (free, without PROC HTTP or ZIP
  support) once the file is saved by hand. Stata do-files fall back to
  `import delimited` without `maxquotedrows()` and no longer stop when a log is
  already open, so a plain CSV do-file runs on OpenDTA.
- Brief results (the default) write ECCC and other GeoJSON point features as CSV
  rows, with a point as `lon` and `lat`.
- Stata client 0.6.7: the help files give the author's email address.
- Stata 0.6.8: the command's own messages are in French with `lang(fr)` or `MAPLESTATS_LANG fr`.
- `wds_get_data_from_cube_coord` with `members` also fills a dimension left out when
  the table's own member names leave one headline choice: "All ages" or the widest
  "N years and over" age group, "Estimate" beside standard errors, "Seasonally
  adjusted" on a monthly table, "Total, all industries" and "Both sexes". A Labour
  Force Survey figure now takes one call. Each filled choice is listed in the new
  `filled_dimensions` field and in `provenance.limits`; a member you name wins.

### Removed

- The eight `cwfis_*` tools. Natural Resources Canada closed the Canadian Wildland Fire
  Information System's site as a cyber safety measure (it answers HTTP 403 and 502), so these
  calls could not succeed; retired 2026-12-30. The module code is kept and returns by removing
  one line in `src/maplestats_mcp/retired.py`. Alberta fires still answer through
  `ab_wildfire_`, BC fires through `bcgw_get_active_wildfires`, and national fire statistics
  since 1970 through `nfd_`.
- The `yukon_stats_*` tools and the Yukon portal of the `ckan_*` tools (`portal="yt"`). open.yukon.ca
  has answered automated requests with a Cloudflare challenge since at least 2026-11-10, so none of
  these calls could succeed. StatCan tables with a Yukon member still answer through `wds_`: for
  example 17-10-0009-01 (population), 18-10-0004-01 (Consumer Price Index), 14-10-0292-01 (labour
  force) and 36-10-0402-01 (GDP by industry).
- `statcan_reference_search_documents`, `statcan_reference_search_analysis`,
  `statcan_reference_search_data`, `statcan_reference_get_publication` and
  `statcan_reference_get_section_text` are retired (2026-12-30): StatCan's Cloudflare
  check blocks the pages and PDFs they read for every automated client. Use
  `statcan_concepts_search` for definitions, `statcan_surveys_get_survey_metadata` for
  survey methods and `wds_search_cubes` for tables. `MAPLE_STATCAN_REFERENCE=1` brings
  them back once the pages answer again.

### Fixed

- Alberta Economic Dashboard table queries accept years and months as inclusive date bounds.
- Invalid date bounds are rejected instead of silently ignored.
- `pmra_*` tools say that pest-control.canada.ca is refusing connections, without advising a
  retry in a minute.
- `elections_results_get_historical_candidates` keeps the candidate file (CC0) on disk
  (`MAPLE_ELECTIONS_CACHE_DIR`) and says plainly when Harvard Dataverse is rate limiting.
- `eccc_search_collections` ignores punctuation and requires each word, so "climate daily"
  finds the daily climate collection.
- `hc_vigilance_search_reactions` describes a partial read as an incomplete subset of an
  unordered file, not as missing only newer reports.
- `tc_cadors_*` say recent months are essentially missing from the files;
  `ircc_backlog_get_backlog` leads with the age of its data; an empty `pmprb_` medicines search
  says the lists end with 2021.
- A truncated `telecom_get_*` result keeps the newest rows instead of the oldest.
- `draw_number`, `election_id` and `province_id` accept whole numbers.
- `reproduce_code`: scripts for `eurostat_get_data`, `eurostat_compare` and
  `eurostat_query_dataset` read JSON-stat metadata instead of the values; they
  now download the same query as SDMX-CSV.
- `reproduce_code`: `ons_get_series` and `ons_get_indicator` scripts read the
  monthly list for quarterly and annual series; `who_compare_countries` fetched
  Canada only; `gleif_get_entity` and `gleif_get_ownership` returned
  relationship links; `worldbank_get_canada_profile` returned one nested row.
  Where one script cannot return what the tool did (GLEIF parents, some WHO
  breakdowns), no script is written and the note says why. The World Bank
  profile has R and Python scripts only.
- `reproduce_code`: a tool refused as `upstream_paused` was reported as
  `invalid_input`.
- `ilo_*`: an HTTP 500 counts as an outage, so the second route is tried.
- `ecb_search_series`: a key with no code is refused with the reason, instead of
  being redirected to the ECB's block page.
- `abs_*`: data and structure calls still work while the ABS dataflow list is down.
- `plan_query`: comparisons with another country (and "UK", "British") reach the
  international tools, and WHO for life expectancy and health spending.
- Website and README: removed the MCPLookup badge, whose links answer 404.
- `ab_wildfire_get_fire_danger` and `ab_wildfire_summarize_fire_danger`: a rating more
  than three days old is now said to be old, and `provenance.as_of` is the rating's own
  time instead of the layer's last edit (ratings from 1 November read as current on 30
  December).
- Transit: a feed whose agency name is published as `NA` is named from its feed id.
- `ab_opendata_get_population_projection`: `areas` is empty for Alberta instead of
  listing the scenario sheets.
- `arcgis_hub_query_feature_layer`: date fields are ISO 8601 UTC text instead of epoch
  milliseconds.
- `petrinex_search_wells`: `query` with `jurisdiction="SK"` is refused with the fields
  to use instead, since Saskatchewan's file has no well names.
- `bc_env_list_streamflow_gauges`: the station list is cached for 6 hours instead of 15
  minutes, so the 66 to 70 second read is rarer.
- `nwt_stats_search_files`: a search of every topic reads three pages at a time and
  stops after two outages, so it no longer opens the breaker for the other NWT tools.
- ISQ outage errors point to Statistics Canada's population tables only for population
  and migration questions.
- The 200,000-byte response budget is now measured on what a `brief` or `table`
  result actually sends (long row lists as CSV), so series are no longer cut
  when the sent form would fit. `detail='full'` and direct calls are cut as before.
- `transit_get_route_summary` and `transit_get_stop_departures`: a route number
  shared by several route ids now reads the one with trips on the date, and says
  so in `provenance.limits`; a route given by name or as "route 10" gets the
  close route ids in the error.
- `calc_*`: the "each series needs exactly one of" error says what the refused
  series held.
- Reject Calgary permit address filters containing only wildcard characters instead of returning unfiltered permits.
- Accept year and month date bounds for Bank of Canada observations, common provincial names for CKAN portals, and suggest the vector data tool for `wds_get_series_data`.
- CKAN aggregation now rejects incomplete DataStore pages instead of returning partial totals.
- CKAN column errors suggest a close match when one is available.
- CKAN aggregation reads the file when a resource still marks a removed DataStore table as active.
- CMHC tables of a single total row with no row-label column (British Columbia's starts
  by dwelling type) were refused as not being the CSV export.
- When CMHC's default combines row houses and apartments, the filter note now says so
  and names the apartments-only filter.
- An unknown tool name is now answered with tools of the same source.
- Reject non-numeric NAICS filters in merger searches instead of reporting no matches.
- `wds_query_table`: SQL that names a missing column is refused before the table
  is read, with the table's columns and a working query; `sex`, `industry` and
  other unambiguous words name their dimension; the row-limit error names what to
  narrow; a small slice of a large table is read by coordinate instead of
  downloading the whole file.
- Reject missing or invalid Edmonton police occurrence counts instead of reporting zero matches.
- `cmhc_dt_get_download_url` gives a Rental Market Report's city or province file,
  which CMHC's resolver answers with no link.
- When statistique.quebec.ca does not answer, the Institut de la statistique du
  Québec tools name the Statistics Canada tables that cover its administrative
  regions.
- Limit waits for ISQ and BC Data Catalogue requests during outages and clarify where to retry or find available regional figures.
- Recognize valid Ontario Energy Board filter columns when other filters match no rows.
- Reject impossible dates in PBO information-request filters and fiscal years with an incorrect four-digit end year in proactive-disclosure filters.
- Accept English and French province names, regardless of case or accents, in CRA tax-statistics area and province filters.
- `cmhc_` tools accept a province's postal code (`ON`) for `geography_id`, and `cwfis_get_hotspots` accepts a province name (`Alberta`) for `agency`. Both were refused before.
- Accept English and French province names in provincial election queries and suggest a close match for misspellings.
- Reject CER queries whose start date is after their end date.
- `statcan_pumf_search` answers from ODESI on Borealis while StatCan's search
  refuses automated clients, and `statcan_pumf_list_files` lists the recent
  monthly Labour Force Survey ZIPs, each checked, when the product page does.
- A French question about unemployment in Quebec now finds the Statistics Canada indicators tool through `search_tools`.
- Reject blank Eurostat filters instead of silently broadening the request.
- Reject reversed date ranges in Canadian Dairy Commission market data queries.
- `reproduce_code`: the SAS program joins a quoted cell that holds a line break,
  which it used to split into extra rows.
- `reproduce_code`: the R script for StatCan vectors no longer keeps cansim's `val_norm`, which
  divides percentages by 100; it writes `value_normalized` as the other languages do.
- `reproduce_code`: scripts read numbers with thousands separators ("1,006" or a no-break
  space) and decimal commas ("12,5") as numbers; R read "12,5" as 125.
- `reproduce_code`: a CSV that is not UTF-8 (CMHC's French export) is read as Windows-1252; the
  R script failed on it.
- `reproduce_code`: Opendatasoft scripts return the fields, not the record wrapper.
- `reproduce_code`: totals a tool asks for beside its rows are no longer described as pages, and a
  grouping word or an inclusive end date is no longer reported as unfiltered.
- `reproduce_code`: date-range StatCan vector scripts have the derived columns of latest-N ones.
- `reproduce_code`: the Stata Bank of Canada script is long, one row per date and series.
- SDG data requests with filters now report when an indicator has no published observations, instead of treating every filter column as unknown.
- Normalize the session returned by `senate_list_votes` when the supplied session has surrounding spaces.
- Stata client: a search that matched nothing loaded its counts as one observation
  in place of the data in memory; it now stops with return code 2000.
- Stata client: after `get ..., all` loaded every row, the result could still say
  that it showed only the first ones ("showing 3 of 253 tables from offset 0").
- Stata client: `maplestats code` now says why the server returned no script.
- Stata client: a wrong `base()` of `maplestats deflate` was reported as an error in
  `from()`, and two quoted places in `geography()` as one unknown member.
- Stata client, security: text from the server or from a `cache()` file could run
  as a Stata command. A backtick or `$name` in it is now made inert, and names that
  go into commands and links are checked.
- Stata client: the message for a server that cannot be reached now suggests
  checking the connection and `help netio`.
- `statcan_lode_list_databases` returns the database list with a note when StatCan's
  bot check blocks a product page, and `statcan_lode_list_files`, `_describe` and
  `_query` read ODHF, ODEF and the National Address Register from ZIP addresses verified
  on 2026-12-30 when it does. The other databases' files stay blocked.
- `cimt_` tools name commodities from CBSA's Customs Tariff when StatCan's code lists are
  blocked (headings, HS6, 10-digit import codes and their units), and say so.
- `wds_get_changed_cube_list` with no date gives the last release day when today has none
  and reports it in the new `release_date` field; `wds_get_changed_series_list` says there
  is no release today.
- `rdaas_get_classification_exclusions` takes `query`, `limit` (default 100) and `offset`
  and reports `total_count`, instead of returning every entry at once.
- `statcan_concepts_search` retries on word stems when a query matches nothing
  ("employment" finds "Employed").
- `check_answer` no longer counts figures it could not re-read in `checked`.
- `statcan_delta_read_table` says how many more calls a deep table may need.
- A misspelled tool name called directly is answered with the closest tool name.
- Reject zero as a vehicle recall model year instead of silently ignoring the filter.
- Reject mobile technology filters on Internet plan prices instead of silently ignoring them.
- Calls that were refused for a near miss now run: `wds_query_table` takes `latest_n`,
  periods written `2026-1` or `2026-Q1`, the columns `ref_date`, `geo` and a quoted
  dimension name, and near spellings of dimension and member names (also in the full-table
  download script); cube coordinates may use commas, and a list may go in `coordinate`;
  other spellings of the latest-periods argument (`recent`, `last_n`, `periods`) are read;
  CMHC categories, fields and filters are matched when only case, a unit in parentheses or
  a plural differs; `ckan_datastore_aggregate` takes `sum(column)`, `count(*)` and column
  names in another case; the census profile takes province names; `calc_` series may be a
  bare vector id or Bank of Canada name.
- A condition of `ckan_datastore_aggregate` written with `operator` was read as `=`, giving
  a wrong total. It is now read as `op`, and unknown keys are refused.
- Refusals name the closest members or categories, the missing coordinate dimensions, or
  the tool that finds the identifier.
- Reject empty wildfire bounding boxes and unknown tide station series filters instead of silently returning misleading results.
- Avoid reporting a World Bank Data360 breakdown as a country total when another breakdown for the same year has a missing value.

## [0.10.0] - 2026-12-27

New sources (Legal Entity Identifiers, the US Federal Register, Canada's
sanctions list, minimum wages since 1965, household inflation), a ChatGPT
profile, and two rounds of review fixes to figures, sources and French. Two
breaking changes: `salary_summarize`'s `threshold` can now be null, and
`toronto_get_ward_profile` no longer returns `councillor`.

### Added

- `worldbank_get_canada_profile`: the World Bank's country metadata for Canada
  (latest census, national accounts reference year, IMF data dissemination
  standard and about 20 other fields).
- `calc_ratio`: `numerator_aggregation` and `denominator_aggregation`, for two series that need
  different ones, such as sales summed over the year per person of its average population.
- `plan_query`: `more_topics` names the topics a question also matched past the four planned in full,
  with their tools. They were left out with nothing said.
- Chat demo: a **Figure check** tab under each answer that fetched data. Each number in the answer is marked as in the data the server returned (with its series and period), computed from two returned values (with the formula), or not found. It runs on the tool results already in hand, with no extra data call or model call. Not found does not mean wrong, and the tab says so; whole numbers under 10, years, table numbers and vector ids are not checked. English and French.
- Chat demo: three more starter questions that depend on a distinction: Canada's annual inflation rate in 2025 (annual average, not December to December), whether Toronto rents grew faster than family incomes (constant against current dollars), and the average rent in Toronto in 1985 (a series that does not exist).
- A full ChatGPT profile at `/chatgpt/full/mcp` on the hosted server: every tool under its own
  name, with short descriptions so the list is about 85,000 tokens instead of 220,000.
  `plan_query` says which tools answer a question and the new `read_tool_guide` returns one
  tool's whole description; neither runs another tool. `/mcp` and `/chatgpt/mcp` do not change.
- A ChatGPT profile at `/chatgpt/mcp` on the hosted server: 37 tools, each listed and called
  under its own name, with no `search_tools`, `call_tool` or `plan_query`. OpenAI's plugin
  guidelines ask for every operation to be its own tool. `/mcp` does not change.
- Canada's consolidated autonomous sanctions list, from Global Affairs Canada's XML file
  (Open Government Licence - Canada): `gac_sanctions_search` finds the people, entities and
  ships listed under a regulation by name or alias, regulation, kind, IMO number or listing
  date, and says how each name matched; `gac_sanctions_summarize` counts listings by
  regulation, kind or year. Every result says that the list has no force of law, may lag the
  regulations, leaves out United Nations lists and Criminal Code terrorist entities, and that
  a similar name is not an identification.
- `gleif_search_entities`, `gleif_get_entity` and `gleif_get_ownership`: Legal Entity
  Identifiers (LEI) of Canadian companies, from GLEIF's public data (CC0 1.0). Find an entity
  by name, business registry number, province or status, read its record, and list its direct
  and ultimate parents or its direct subsidiaries. Federal registry numbers are also given in
  the form `ised_corporations_get_corporation` takes, so a company that holds an LEI can now
  be found by name. A parent is the company that consolidates the accounts, not a shareholder;
  an entity that names none returns the reason it gave. Sole proprietors are not returned.
  MapleStats is independent of GLEIF.
- Optional Google Connected Apps domain verification via
  `MAPLE_GOOGLE_CONNECTED_APPS_TOKEN` at `/.well-known/google-connected-apps`,
  independent of the existing OpenAI challenge.
- `cpi_personal_index`: estimated 12-month inflation for renters, for owners with or
  without a mortgage, or for the user's own spending by category, beside the official CPI
  for Canada, with what each category adds, up to 60 months of history and the formula.
- Website: a household inflation page with the same estimates since January 2023 and a
  calculator that runs in the browser and sends nothing.
- Both say how far the estimate can be off: it ran above the official CPI by 0.4 points on
  average in 2023, and a single group cannot be checked. For owners with a mortgage they also
  give the rate if 65% of each payment were interest, as in Statistics Canada's debt service
  table, instead of the 48% that fits the CPI basket.
- `GET /stats` has an `in_flight` section: how many `/mcp` requests are reading their body, waiting for a slot and running, with how long the oldest has been in each step, and the running ones counted by protocol method (a fixed list; anything else is `other`). The access log writes a line only when a response starts, so a request that holds a slot without answering was invisible. The maintainer's own lane (`X-Maple-Internal`) is not counted. `refused_requests` gains the reasons `slow_body` and `hold_timeout`.
- `statcan_pumf_get_codebook`: `implied_decimals`, the decimals a Labour Force Survey
  microdata file leaves out of its wages and hours.
- `minimum_wage_get_rates`: the general minimum wage of every province, territory and the
  federal jurisdiction, each change since 1965 and those already announced, from Employment
  and Social Development Canada (Open Government Licence - Canada). Where the file gives two
  rates for one date with nothing to tell them apart, both are returned and marked.
- `smoke.yml` can run one live script by name.
- `arcgis_hub_*`: two Newfoundland and Labrador portals. `portal="nl_geohub"` is the
  provincial GeoHub (25 datasets: wildfires since 2006, forest harvest, resource roads,
  aquaculture sites) and `portal="nl_water"` the Water Resources GeoHub (30 datasets: flood
  hazard zones, water supply areas, permits, dams). Most items carry the Open Government
  Licence - Newfoundland and Labrador; each item's own licence is in `license_info`. The rows
  of Provincial Protected Areas are not served, because its terms forbid giving copies to a
  third party.
- `/health` on the server and on the chat gives the `commit` that is running, and each Azure deploy
  fails if it is not the one just rolled out. The version alone stays the same between releases.
- `ircc_monthly_*`: study and work permits held on December 31 of each year since 2000, by
  province and study level, program or census metropolitan area, or by country of
  citizenship (8 IRCC tables published only as Excel files; `query='year_end'` lists them).
  Totals are the ones IRCC publishes, not sums of rounded cells.
- StatCan series: `ref_period_span`, and a reading note, for periods with two ends. Table
  17-10-0021-01's value dated 2025 is July 2025 to June 2026 (2025/2026); only the
  first year was shown.
- Website: Pulse now covers Canada, the ten provinces and the three territories on one page,
  in English and French. A picker switches between Canada, a province and a territory; each
  province has six Statistics Canada series as tiles with sparklines (unemployment rate,
  employment, CPI, average hourly wage, housing starts and population), a side-by-side table
  with Canada and five bar charts. The territories have their own series, because Statistics
  Canada publishes them differently: the Labour Force Survey as three-month moving averages,
  the CPI for the capital city, and average weekly earnings from the payroll survey. Figures a
  geography does not have (real GDP, housing starts for the territories, the policy rate and
  the dollar) show as greyed tiles that link to a coverage table saying what each geography
  publishes and why. Every figure is fetched through `wds_get_data_from_vectors` by
  `scripts/capture_cases.py pulse_provincial pulse_territorial`, which the Website workflow
  re-records beside the Pulse data. The address of the separate provincial page now sends
  visitors to Pulse.
- `elections_provincial_*`: the Quebec general election of 5 October 2026 (127 ridings,
  final results), which is now the default for `province="qc"`; pass `election="2022"` for
  the previous one. Elections Quebec now writes party codes without dots
  ("PLQ/QLP"), and the `party` filter still finds each abbreviation. The Conservatives' code
  is PCOQ in 2026, when PCQ is the Parti communiste's.
- `sdmx_get_data` and `sdmx_get_vector_data`: observations of a table whose years run July to
  June carry `ref_period_span`, and a note says what the latest one covers. Births "2025" are
  those of July 2025 to June 2026.
- `pbo_get_publication`: tables carry `units`, the unit of each column as the Parliamentary
  Budget Officer publishes it ("$ millions"). A cost of $19,353 million read as 19,353.
- `statcan_pumf_tabulate`: `statistic="total"` with `value_variable` returns the weighted sum
  of that variable (total income, total hours). It used to return the number of people under
  the variable's name. `share` refuses `value_variable`.
- Stata client in `clients/stata`: the `maplestats` command searches the tools, loads
  a tool's rows as the dataset in memory with the citation in its notes, and saves the
  do-file that fetches the same data from the publisher. It uses the Java that Stata
  17 and newer ship, so there is nothing else to install. Install it with
  `net install maplestats, from("https://raw.githubusercontent.com/dsanchezp18/maplestats-mcp/main/clients/stata")`.
- Stata client 0.3.0: `maplestats vector unrate=v2062815, from(2020m1)` and
  `maplestats boc usd=FXUSDCAD, last(24)` load Statistics Canada and Bank of Canada
  series as time series: one variable per series, a variable `date`, `tsset` done.
  `merge` adds series to the observations in memory by date, for a time series or a
  panel; `merge(type vars)`, `append` and `frame()` put rows elsewhere.
- Stata client: dates load as Stata dates, and StatCan series keep their main variables
  with titles and units as labels. `get` can reshape (`wide`), `tsset` and keep results in
  a `cache()` folder for runs without the server. New: `maplestats cite` (text or
  BibTeX), messages and help in French, and a dialog box (`db maplestats`).
- Stata client 0.4.0: data can be found and loaded without codes. `maplestats find
  unemployment rate` lists the Statistics Canada tables and Bank of Canada series with
  those words, `maplestats table 14-10-0287` shows a table's dimensions and members, and
  `maplestats table 14-10-0287, geography(Alberta) labour(Unemployment rate) data(1)
  from(2020m1) clear` loads the series.
- Website: a page for the Stata command, in English and French, linked from Connect.
- Stata client 0.5.0: `maplestats deflate wage, base(2020)` puts variables in constant dollars
  with the Consumer Price Index, for Canada, one place, or each row's own province.
- Stata client: `maplestats table ..., long merge` adds a panel to a panel by date and
  geography, and `names()` names the values of a panel. One province's values go to its own
  rows only, and the command says so when they go to every row.
- Stata client: `maplestats get tool, all` loads every row that matches, page by page.
- Stata client 0.6.0: `geography(AB)`, `geography(10 7)`, `from(.)`, `from(tm(2020m1))`, `freq(m)`,
  `names()` for vectors and Bank of Canada series, and `if`/`in` with `maplestats deflate`.
- Stata client: `maplestats code` without a tool writes a script for the data in memory, and
  `script(r)` chooses its language; `language(r)` still works.
- Stata client: `merge` stores `r(n_merged)` and `r(n_unmatched)`.
- `/stats` now says how results are read. `detail_mode` counts each call by the format it
  asked for (`brief` or `full`, call_tool's `detail` argument, or `direct`, a tool called by
  its own name, which answers in full), by tool and by kind of client. It also gives
  the size of results in five ranges of estimated tokens per mode (under 1k, 1k to 5k, 5k
  to 20k, 20k to 50k, 50k or more), the estimated tokens delivered per day, which tools had a
  result cut by the 200,000-byte response budget, and for each tool the share of its
  `call_tool` calls that asked for `full` (a tool whose callers mostly ask for full is a tool
  whose brief result falls short; reported from five calls up). Counts only: no arguments,
  text, result content, address or session identifier is kept, and nothing links one call to
  another. Added 2026-12-14, to see whether models choose the brief format sensibly.
- `us_register_search` and `us_register_get_document`: US proclamations, executive
  orders, agency notices and rules from the US Federal Register, to follow the US
  measures that affect trade with Canada. Results give titles, abstracts, dates,
  amendment notes, the total number of matches and links to the official PDF, never
  the legal text. Each says, in English or French, that these are documents and not
  duty rates, and that a later document may amend or revoke an earlier one.
  `plan_query` sends questions about US tariffs to them.

### Changed

- `arcgis_hub_search_datasets` searches each portal's whole catalogue by default,
  not only its datasets, so `total_count` is the catalogue size (Open Ottawa: 715
  items, not 306) and spreadsheets, linked files, documents, maps and apps are
  found without a flag. `include_all` now defaults to true; pass `include_all=false`
  for datasets only. On portals that list only "all", the default `Feature Service`
  filter no longer applies unless `item_type` is passed.
- The website menu links to the benchmarks page, which has a new title.
- `calc_rank`: with `product_id` and a starred `coordinate`, the member that contains the others
  (Canada, "Total - Gender") no longer takes a rank; its value is in the new `total` field. A note
  says when the ranking mixes a province with its cities, or when Canada is among listed `series`.
- The privacy policy and the terms name both addresses of the hosted server, `/mcp` and
  `/chatgpt/mcp`.
- The ChatGPT directory package points to `/chatgpt/full/mcp`, the profile with every tool.
- `/chatgpt/full/mcp`: `reproduce_workbook` writes the rows it is given and no longer runs another
  tool by name. OpenAI's scan read that argument as a generic executor.
- R, Python and Julia clients: `get_data` warns once when the server could not return
  some of the series, naming them with their reasons, or when the result says rows were
  cut, quoting `provenance.limits`. Limits alone do not warn. The fields left out of the rows now hold `failed` whole instead of `"[list]"`.
- `statcan_pumf_tabulate`: means of Labour Force Survey wages and hours come out in dollars and
  hours. They were in cents and tenths of an hour, with a note: **do not divide them again**.
- Payroll Explorer is now a dashboard laid out like the MapleStats Payroll Shiny app, with Ledger and Trends tabs under a bar that holds the fiscal year and the choice of dollars. Ledger has the year's tiles, the salary bands beside the role categories, and the employee table with year, category, title, minimum and maximum amount filters, a reset button and a CSV download (up to 1,000 rows, never names). Trends has tiles comparing the latest year with the first, the trend chart for all employees or one role category, the role mix beside it, and the table by year. The tab, year, dollars, measure, category and filters are kept in the page address, so a link reopens the same view. A province switch at the top of the bar shows the same dashboard for Alberta and Ontario: the year's tiles, salary bands, people listed or median pay by ministry or sector, the trend for everyone or one ministry or sector, the ministry or sector mix, the table by year, and a live employee search by title, employer and amount with the same CSV download. Every province can be shown in dollars of its latest year, using its own CPI (18-10-0005-01). Ontario gets B.C.'s inflation-adjusted bar: how many people earned more than $100,000 of 2021 raised with prices, since Ontario's own $100,000 bar has not moved since 1996.
- Render backup: `render.yaml` sets `MAPLE_PRELOAD=0`, so the free 512 MB instance opens its
  port at once and loads each module on its first call. Preloading every module there made
  deploys fail when `/health` did not answer in time (2026-11-10 and 2026-12-12). The Azure
  endpoint still preloads.
- Python, R, Julia and Stata clients, and `reproduce_workbook`: a field of an inner list that
  has the same name as an outer field is prefixed with its list
  (`co_applicants_institution`). It used to replace the outer value: an award paid to one
  university was shown under another. The clients also warn when the outer figures repeat on
  several rows.
- Python, R and Julia clients: a call with `transform=` or `frequency=` gives the computed
  values as a numeric column, `transformed_value` (`transformed_<code>` for each Bank of Canada
  series), beside the published `value`. They were left as text in the metadata. Values
  combined to a longer period become the rows.
- Chat: **Figure check** compares only the periods an answer is likely to mean (the latest one
  against the one before, a year earlier or the first, and the periods it names), and accepts a
  percentage only from a change, a share or a gap between two percentages. On a long series it
  used to mark almost any wrong percentage as "Computed".
- Chat: `/stats` counts a question whose visitor left before the end as `abandoned`, and its
  tokens count toward the day's budget.
- `plan_query`: new topics for births, deaths, marriages and divorces; education; poverty;
  and tourism, each naming its main Statistics Canada tables. "How many people live in",
  "murder" and government debt also open a topic. The general guidance is shorter.
- `search_tools` ranks plain-language queries faster: tool descriptions are read for table
  and vector numbers only when the query holds one.
- `phac_infobase_query`: a filter value that its column never holds ("Female" for "Females") is an
  error that lists the column's values, where it returned an empty result. Values that exist but
  never occur together still return an empty result.
- `transit_rt_get_service_alerts`: with a route or stop filter, alerts about the whole agency (a
  strike) are kept, and an alert about one trip is found by that trip's route.
- A response over the size limit that lists several series one after the other keeps the
  latest rows of every series, and says how many of each. It used to drop the first series
  whole and call the rest "the most recent".
- A file over a reader's size limit has its own error code, `[too_large]`, instead of
  `[upstream_error]`. The advice is to give the user the download link or query the source's
  rows; it used to say "retry once", which could never work.
- Hosted server: addresses with extra slashes, such as `/mcp//`, answer 404 instead of a redirect.
- `statcan_pumf_tabulate` refuses a filter code that neither the codebook nor the file has, and
  lists the valid ones. It returned an empty table, or a total without that group.
- `statcan_census_profile_get_data`: the result's own `release_date` is null when its values came
  out on different days.
- Payroll page: the Alberta figures say how many people listed have a base salary under
  $100,000. Alberta also lists people who signed a severance, who pull the mean and median down.
- `docker-compose.yml` reads an optional `.env` file, so every setting in the documented table
  works in Docker. Most were ignored without a word.
- `transit_get_stop_departures` leaves out arrivals nobody can board, a trip's last stop or
  a drop-off-only stop, and says how many. A terminus listed every train twice, once coming
  in and once going out.
- `bc_env_get_snow_station_data`: names in `variables` that the station does not
  report are now an error listing what it does report (`SWE` answered 0 readings; the
  column is `SW`). When only some are unknown, a note names them, and
  `bc_env_get_air_station_data` does the same for `parameters`.
- `salary_search` leaves names out unless `include_names=true`, and the Payroll page opens on
  totals: its list of posts loads when the reader opens it.
- Live-check alerts come only from main and include scripts cut by the time limit; the Render
  backup deploys only after CI passes.
- `wds_get_cube_metadata`: `dimension` also takes the dimension's name ("Geography"). In a brief
  result, a call that looks up members (`dimension`, `member_query` or `member_offset`) leaves out
  the table's footnotes, says so, and gives them with `footnote_limit=10`; they were half of it.
- `search_tools`: the line on `wds_query_table`, `wds_query_series`, `eurostat_query_dataset` and
  `oecd_query_dataset` now names the SQL table (`obs`) and its main columns. In saved benchmark
  runs, the first query of nearly every answer failed for want of them.
- The server instructions, `search_tools`' description and `plan_query`'s description no longer say to use MapleStats "before web search or memory", or that web pages and memory "often hold older or revised figures". They still say what the server covers and to fetch the values, not stop at a table number. OpenAI's plugin review reads a comparison with other sources, or an instruction to prefer a plugin, as a finding on a listing; the same text goes to every client.
- Stata client 0.6.1: Bank of Canada data are cited by the names of their series, as in "Bank of
  Canada. USD/CAD (FXUSDCAD).", on the screen, in the notes and in BibTeX. The BibTeX title was
  "Data read with boc_get_observations"; its key is the same.
- Stata client: a busy server (HTTP 503) is asked again, up to three times over 17 seconds.
- Stata client: `maplestats find` lists one headline figure per table.
- Stata client 0.6.5: `append` with nothing in memory is a first load, with the variable `date`
  and one variable per series, so a loop can start with it. `merge` stops when the data already
  have a variable of the new one's name; it used to keep the old values and give them the new
  series' title and flags. The label of a computed variable names its transform.
- Stata has its own item in the website menu, next to Benchmarks, instead of a
  place under Guides.
- Stata client: a result with only some of the matching rows says so in red, for example 50 of
  2,383, and stores the total in `r(n_matched)`.
- Stata client: panels show the members' names instead of vector numbers, the main variables have
  readable labels, and many vectors of one table are cited as one source.
- Stata client: `append` keeps the shape of the data in memory. It added long rows under data with
  one variable per series, in other variables.
- Stata client: `append` stops when a variable it would continue holds another series, unless you
  named it.
- Stata client: `vector`, `boc` and `table` load the whole series when no period is typed. They
  loaded 12 periods, or 30 dates for the Bank of Canada; `last(12)` still does.
- Stata client: `r(n_matched)` is now `r(n_available)`; the old name still works.
- Stata client: error messages say what to type, without the notes meant for AI agents.
- Website: the Stata page is now a small site for the `maplestats` command, laid out like those of
  other Stata packages: a home page with installation, a quick start and a table of commands, a
  page of examples, and the whole help file on a page of its own. In English and French.
- `wds_query_series`, `wds_query_table`, `eurostat_query_dataset` and `oecd_query_dataset` prepare
  their rows without holding up other callers, and once instead of twice when the SQL has an
  aggregate.
- `statcan_surveys_search_surveys`, `statcan_surveys_search_rdc_holdings` and
  `statcan_surveys_search_rtra_datasets` answer a repeated search faster: the page is parsed once
  a day, not on each search.
- `/stats` `result_size` (calls, mean and largest result per tool) is now saved with the call
  counts and survives a restart; before it covered only the calls since the last restart,
  which left a few hundred results after a deploy. The counts for this section start at the
  deploy that adds them, and a few minutes of them can be lost while an old and a new revision
  save into the same file during a rollout.
- A request refused because its host's circuit breaker is open now has its own error code, `[upstream_paused]`, instead of `[upstream_unavailable]`. The message says that MapleStats itself is up and only that source is paused, gives the time to retry in UTC and in Eastern time, and the fix points to `docs://status` and `statcan_check_access`. The French message says the same. On 2026-12-09 a five-failure pause on StatCan's WDS read as MapleStats being down. `CircuitOpen` is still an `UpstreamUnavailable`, so code that catches that class is unaffected; a client that matched the text `[upstream_unavailable]` should also accept `[upstream_paused]`, as the smoke scripts now do.

### Removed

- The Maple Test harness, questions, answer keys, recorded answers, replay tests and weekly
  key check are no longer in this repository. The result reports stay in `tests/maple_test/`.
  The published figures can no longer be reproduced from the repository.

### Fixed

- `ab_economic_*`: when the Government of Alberta's site is switched off (Azure answers
  HTTP 403, "This web app is stopped"), the error is coded `[upstream_unavailable]` and says
  so, where it was `[upstream_error]` with a piece of the page's HTML.
- `ircc_monthly_query`: answers from the permanent resident tables now carry
  IRCC's own province and Canada totals in `published_totals`. Its CSV files
  suppress small counts, so a sum of their rows fell short: 51,515 for Alberta
  in 2025 where IRCC publishes 51,620.
- `ckan_get_dataset` and `ckan_search_datasets`: Ontario datasets now name the
  branch that maintains them.
- `opendatasoft_vancouver_get_dataset`: now gives the City team responsible for
  the dataset (`data_team`) and its owner.
- Tools read a value sent in another form instead of refusing it: `"v41690973"` for a
  vector, a table number or census code as a whole number, and a single value where a list
  is expected (`coordinates`, `vector_ids`, `geography_codes`, `members`).
- `calc_ratio`, `calc_rank`, `calc_cagr` and `calc_count_changes`: a series takes
  `"v41690973"` and a whole-number `product_id`, reads `vector` as `vector_id` and
  `table_id` as `product_id`, and names an unknown key instead of dropping it.
- `call_tool` reads `table_id` as `product_id` on the `wds_` tools, and the singular names of the list arguments of
  `wds_get_data_from_vectors` and `statcan_census_profile_get_data`.
- `bis_get_series`, `bis_compare_countries`, `bis_describe_dataset` and
  `bis_list_datasets` keep working while the BIS statistics API is down, as it
  was in late December 2026. They then read the BIS's bulk download file for
  the dataset (the same series, up to 15 MB zipped), say so in the answer and
  give the day the file was written. The largest banking and debt securities
  files are not read; the error gives their download link.
- `cbsa_border_wait_times` with `lang="fr"`: the agency's French feed now writes each wait as
  "0 semaine, 0 jour, 0 heure, 15 minutes", which came back as `other` with no minutes; it
  is read as 15 minutes again. "Temporarily closed" is now `closed` in both languages.
- `reproduce_code`: reads arguments in the forms the tools accept ("v41690973", one name where a list
  is asked, a common alternative name), which it refused after the tool had answered them.
- `calc_ratio`: no longer says a ratio is off by a factor of 12 when the monthly series was summed to
  the year over one at annual rates.
- `cgc_weekly_describe`, `cgc_weekly_query`, `cgc_exports_describe` and `cgc_exports_query`: current
  data again. The Canadian Grain Commission moved to canada.ca in October 2026 and left old copies
  on its former site, so the weekly figures stopped at the week ending October 4 and the exports at
  the file of September 29. Weekly files before crop year 2018-19 are still read from the
  former site.
- `/chatgpt/mcp`: results no longer name tools that address does not offer. The clause or sentence
  that names one is cut, and the values, citations and other caveats stay. Error messages, which
  already left out the gateway tools, now leave out every tool that is not listed.
- `ckan_` tools and the other CKAN portals: when a portal's own search index fails, the
  error now says the portal is failing (`upstream_unavailable`) and that nothing in the
  request needs correcting. It used to be `invalid_input`, which asked the caller to
  correct an argument (Ontario's catalogue, 2026-12-25). Search errors now quote the
  index's reason instead of the query CKAN echoes before it.
- R, Python and Julia clients and `reproduce_workbook`: the rows of a query result
  (`wds_query_series`, `wds_query_table`, `eurostat_query_dataset`, `oecd_query_dataset`)
  are read by column name, whatever other lists the result holds; a query that matches
  nothing gives no rows (the clients keep its column names). Refused series are never taken as the rows, a first series
  without observations no longer turns the others into JSON text, and a series without
  observations keeps one row. A call whose every series was refused gives no rows.
- `reproduce_workbook`: the notes and the Source sheet name the series the source did
  not return, with the reasons; when none came back, the error names them.
- Python client: the timeout covers the whole reply, although the server's keep-alive
  messages restart httpx's own; redirects are followed, without the token when the
  address is on another host; any status that is not 2xx raises `MapleStatsError`.
- R client: the citation and provenance are kept for a result with a `results` field; a
  column of text and numbers is text, not a list; names that clean alike no longer fail;
  a tool with an argument called `tool` (`docs_find_data_documentation`,
  `feedback_draft_issue`) can be called.
- R and Julia clients: any status that is not 2xx raises, a redirect that was not
  followed included.
- Julia client: a column of whole and decimal numbers is `Float64`.
- The clients' and the skill's documentation state the hosted server's limit of 180
  requests a minute.
- Results over the response budget: a table whose rows are lists (a SQL result, a file
  preview) loses whole rows at the end, where every row used to lose its last columns and
  no longer matched `columns`.
- Brief results: columns `x_en` and `x_fr` that hold figures (English and French pupils)
  are both kept; one was dropped as a translation of the other. A SQL result keeps every
  column the `SELECT` named that has a value, where codes and default flags such as
  `decimals` or `status` were removed or blanked.
- A result built from a last good copy, served while a source answers with a bot check, is
  no longer stored as fresh, so every call that gets it carries the caveat. A page found
  to be bad (a maintenance notice) is no longer kept as the last good copy.
- Two simultaneous calls for the same data in English and French each get an error in
  their own language.
- File downloads wait as long as a `Retry-After` header asks (up to 30 seconds), and a
  download still refused with HTTP 429 is coded `[upstream_unavailable]` and says to try
  again later. An accented response header no longer hides a 404 or 503.
- Hosted `/mcp`: a request that never finished sending its body no longer holds one of the 12 request slots. The body is now read, within 10 s, before the request asks for a slot; a body that has not arrived by then is refused with HTTP 408, and a body past the 2 MB cap that declared no length is refused with 413 (it used to read as a disconnect). On 2026-12-13 requests waiting in `request.body()` held slots until their clients left, during episodes that refused about 9% of `/mcp` requests with HTTP 503 "Server is busy".
- Hosted `/mcp`: a request that holds a slot for longer than the tool timeout plus 10 s is stopped and the slot freed (HTTP 504 if its response had not started). Nothing a tool does is cut sooner: tool calls keep `MAPLE_TOOL_TIMEOUT_SECONDS`.
- `isq_get_table`: the region, sex, age group or year of each row is back. Tables whose page has
  drop-down filters (26 of 39 sampled) came back with the rows of every choice mixed together and
  nothing to tell them apart. The filters are now the first columns, and rows follow their order.
- `cwfis_list_situation_reports` and `cwfis_get_situation_report`: say that the service is offline
  while the Government of Canada keeps it closed as a cyber safety measure, not a bare "HTTP 403".
- `cwfis_` and `bcgw_` tools: an outage page is reduced to its title instead of pasted as HTML.
- Hosted server: a client that keeps a `subscriptions/listen` stream open (MCP 2026-07-28)
  no longer holds one of the slots for tool calls. A dozen such clients could take every
  slot, and other callers got "Server is busy" (HTTP 503). These streams now have their own
  limit, and `/stats` counts them as `listening`.
- `statcan_pumf_tabulate`: the mean of a 2021 Census income variable or dwelling value left in
  88888888 (not available) and 99999999 (not applicable), which the codebook files do not
  label, so mean total income came out near $20 million. It is now $46,535 for women+ and
  $62,505 for men+, against $46,560 and $62,650 in the Census Profile.
- `statcan_pumf_tabulate`: a blank field is labelled ("Not applicable") and `filters` takes
  `"blank"`, the code the Labour Force Survey codebook gives it; it matched nothing before.
- `minimum_wage_get_rates`: Saskatchewan's rate in force is $15.70, not $15.35. Employment and
  Social Development Canada's file lacks six rates (Prince Edward Island April 2024, New
  Brunswick April 2009, Ontario, Manitoba and Saskatchewan October 2023, Saskatchewan October
  2026) and dates British Columbia's $17.85 a year late (June 2025). Each now comes from the
  jurisdiction's own page, named in `source_url`.
- Chat demo: the day's question and token budgets no longer start again with each deploy. They are
  read from the saved usage counts.
- Weekly live check: a source behind a Cloudflare bot check (seen on open.alberta.ca) is reported
  as not checked, not as a changed answer key, and the Maple Test v3 questions from the
  other sources are still compared.
- Payroll Explorer's inflation-adjusted chart titles said "FYE FYE 2026 dollars".
- Payroll: a slow answer no longer replaces a newer search, and a CSV keeps the province it
  was asked for. Previous and Next page through the search on screen.
- Payroll: growth after inflation is measured above the bar raised with prices (B.C. total
  pay +55.5% since FYE 2007, not +300.0%); Alberta's, whose bar moves each year, is not compared.
- Payroll: a ministry with no row in a year shows a gap, not zero; Ontario's chart names its
  own $100,000 bar; salary filters accept any amount; labels no longer show `&amp;`.
- Payroll: the page says that a title and employer can identify a person, that B.C.'s lists
  leave out deputy ministers and appointees, and that it is an independent project.
- `cimt_*`: countries are named in English and French, and can be asked for by name, while
  StatCan's own country list is blocked. 225 trading partners are stored; before, a reply
  showed codes such as 553 for China. Two-letter codes (KR, NZ, UK) work too, and a short
  code that is not known is refused instead of being matched inside another name.
- The privacy policy and the terms name `/chatgpt/full/mcp`, the address with every tool for ChatGPT.
- Pulse: the refresh no longer stops in the first days of January, when the latest bond
  yields are still last year's. Year-to-date changes name their year ("in 2026").
- Pulse: when a province's or territory's latest value is late or suppressed, every place
  shows the latest month they all have (an older figure used to appear under the newer
  month). A series three months behind the others stops the refresh instead.
- Pulse: the 2-10 year spread and the breakeven use days both yields have.
- Pulse: a failed refresh falls back to the last good capture (the committed files are the
  second fallback), turns a job red, and past releases are no longer announced as next.
- Pulse: corrected texts on the timing of monthly and provincial GDP, on the 10-year yield
  (it is not the benchmark for five-year mortgages) and on breakeven inflation; chart
  sources name only the tables plotted; "since" years come from the data.
- `reproduce_code` and `wds_get_full_table_download`: the script that rebuilds a table
  through WDS keeps the whole of its last period. With `end_period="2025"` it dropped
  2025's months (and with `"2025-03"` that month's days) that the file route kept; both
  routes now apply the same bounds, in R, Python and Stata.
- `reproduce_code`: `wds_get_full_table_download` with `format="sdmx"` is refused with a
  next step, where it returned scripts that download the CSV, a different file.
- `ckan_datastore_aggregate`: on portals without SQL, a condition on a timestamp column
  compares dates, so `=` a bare date no longer counts zero rows, and `!=` and `not_in`
  leave out empty (null) cells as the SQL portals do. A date with no time zone is read as
  UTC when the column has one.
- `wds_get_data_by_reference_period_range` and `wds_query_series`: a start after the
  end is refused; WDS answers it with no observations and no error.
  `wds_get_changed_series_data` checks the vector id before calling WDS.
- Errors: a timeout, a refused connection or an HTTP 5xx or 429 that a module let through
  is coded `[upstream_unavailable]`, and other HTTP errors `[upstream_error]`, where both
  were `[error]`.
- `search_tools`: the Canadian Dairy Commission's `cdc_` tools are no longer ranked down
  as a foreign publisher's.
- Website: the home page's federal budget example quotes the Parliamentary Budget
  Officer's October 2026 outlook, no longer June's, and the build finds the outlook's
  fiscal table by its columns, so a new capture no longer breaks it.
- The same clients and `reproduce_workbook` read the list a result names as its data (`rows`,
  `records`...) before a longer one. The latest value of a series, or a short result, came back
  as the list that describes it, with no warning. A sheet read by `bc_stats_read_file` and its
  like gives its rows, not the list of sheets.
- Stata client 0.6.3: a period with two ends keeps `ref_period_span`, and the server's notes
  on each series go to the dataset's notes, with the one on a July-to-June year in red.
- Stata client 0.6.3: `all` reads every name the tools use for the count of matches
  (`number_matched`, `total_candidates`...) and says so when a tool gives none.
- Chat: a suppressed or missing value is written with its status, not drawn as a bar of 0.
- Stata client 0.6.3, from its own review: without `to()`, periods after today load (projection
  tables gave 2 years of 51); `merge` asks for every period in memory; a suppressed value says so;
  a period without data is error 2000 and keeps the data in memory; and long `merge` stops when
  the geography in memory is a number with labels, instead of giving every place one place's values.
- Python, R, Julia and Stata clients and `reproduce_workbook`: a result whose figures are in
  `averages` (`telecom_get_city_plan_prices`) or in `cells` (the static tables of
  `isq_get_table`) came back empty, with no warning. Its figures are now the rows; those of a
  static table are in `column_1`, `column_2` and so on.
- Python, R, Julia and Stata clients: a result with no rows quotes the server's limits, which can
  name the argument to add. A workbook with several sheets used to look empty instead of asking
  for `sheet`.
- Python, R, Julia and Stata clients: they say so when `hc_vigilance_search_reactions` returns
  only some of the reports that match, and when any tool says that its result is not complete.
- R and Julia clients: a server address that redirects with HTTP 301 or 302 works, as in Python.
- Python, R and Julia clients: the version is now 0.1.1. It had stayed at 0.1.0, so `pip install`
  kept the old code; the Python README gives the command that updates it. Stata is 0.6.6.
- Chat: **Figure check** marks a correct change in a count published in thousands ("rose by
  33,800", "33.8 thousand") as computed. The days of dates, the table numbers inside links and
  index bases (2002=100) are no longer checked as figures, nor take the place of real ones.
- Website: when the data of the Pulse page cannot be refreshed, the
  household inflation page keeps the index refreshed in the same build.
- Privacy page: it now says that some public source files are kept across restarts of the server.
- R client: `ms_get_data()` lost the decimals after the fourth of a number inside a list, and
  `ms_search_tools()` those of a tool's argument limits.
- Python, R and Julia clients: `get_data()` warns when a map layer's result was cut
  (`exceeded_transfer_limit`).
- Julia client: the help and the README show how to pass an argument called `end`.
- Chat: an answer over more than 8 series kept only 8 in the table and in the figure check, with
  no notice. Both now cover the rest, and a line says how many series the chart draws.
- Chat: in French, correct figures in thousands or billions were marked "Introuvable".
- Website: a CI run that finished late for an older commit, or a scheduled rebuild after a
  failed one, could publish the wrong version of the site.
- `plan_query`: everyday French questions open the topic their English form does: house
  prices, gasoline, water levels, gold production, budget deficits, research and
  development, fish catches, manufacturing sales, road deaths, seniors' residences, nurses.
- `plan_query`: "export", "import", "HS code", "import duty", "job" and "salary" reach the
  trade, customs tariff and wage tools; only some plural forms did.
- `plan_query`: questions about provincial pay lists get the `salary_*` tools for Ontario and
  Alberta as well as British Columbia, with each list's threshold. A topic with no step for
  the place named is no longer returned empty; the general search steps are given instead.
- `plan_query`: pay questions that name one of those provinces, deputy ministers' included, begin
  with its pay list, not with federal spending or Job Bank wages.
- `plan_query`: questions about vehicle sales or registrations and road deaths begin with the
  Statistics Canada tables, not with recalls and bus stops.
- `plan_query` with `lang='fr'`: every ready-made call asks the tool for French, and
  the search words it suggests are French where the tool reads one language.
- `search_tools` and the website's search: "how many" and "how much" no longer rank tools;
  "us" (the pronoun) and the French "eu" are no longer read as the United States and the
  European Union; Alberta, Ontario and Quebec electricity tools rank lower for another
  province's question.
- `statcan_pumf_`: a ZIP address with a query, fragment or percent-encoding is read as the
  plain address, so variants no longer download the same archive again. At most three
  microdata downloads run at once; a further one is refused with a message to retry.
- French planner texts: "Pour un ratio" (said "rapport"), inventory "revised back to 1990"
  and releases "back to 2012" (said "until"), and "déclarants" for tax filers.
- `skills/maplestats/SKILL.md`: the header is valid YAML again.
- `jobbank_*`: the region "Vancouver" is the Lower Mainland--Southwest economic region, which holds
  the city. It returned the wages of Vancouver Island and Coast.
- `pmprb_get_report_table`: in Table 10, "Intramural" is a row above its own lines instead of part
  of every column name, which made the grand total read as intramural spending. The tables of one
  figure carry the report's sub-heading in `subtitle` ("(a) Absolute change in millions of
  dollars", "(b) Relative change in percent"), so counts, dollars and percentages can be told apart.
- `pmra_get_residue_limits`: an answer with no match says that a general limit of 0.1 ppm applies to
  a food with no limit of its own (Food and Drug Regulations, B.15.002).
- `socrata_query_dataset_rows`: `limits` says when the page is full and more rows may match.
- `cra_digital_economy_registry_*`, `pmra_*` and `pmprb_*`: reading their large pages and files no
  longer holds up the server's other calls.
- `eurostat_query_dataset` and `oecd_query_dataset`, on a server where they are switched off: the
  error names `eurostat_get_data` or `oecd_get_data`, not Statistics Canada tools.
- French answers: errors from `call_tool`, argument checks, and IMF, OECD, OEB, ECCC, Elections
  Canada and Statistics Canada requests are in French throughout, with one suggested fix instead of
  two; numbers are written "10 000" and "1,5"; and `statcan_pumf_tabulate`'s variance method and the
  reasons why `cihi_workforce_*` does not read a sheet are in French.
- `ircc_processing_get_time`: "UK" is the United Kingdom, not Ukraine. A country is matched
  by its code, a usual short name or whole words, and one without a time gets its own message.
- `elections_results_` and `ourcommons_`: a riding is found however its hyphen or dash is
  written ("Toronto-Danforth"), and one that matches nothing gets the closest names.
- `statcan_daily_`: today's release is no longer marked as scheduled once its article is out,
  and `get_article` by title says so when a newer release is due out that day.
- `wds_query_table`: members with a classification code are found, with it ("Manufacturing
  [31-33]") or without it.
- `check_answer`: a figure labelled in French or with a province's short name
  ("Colombie-Britannique", "B.C.") is no longer reported as the wrong place.
- `plan_query`: questions about immigration, refugee claims, sanctions or foreign aid are not
  refused for naming another country.
- `transit_*`: for up to three hours after an agency replaced its feed, an answer could join new
  trips to old tables and fail or show no trips; its tables now come from one version of the feed.
- `transit_get_feed_info` and the transit timetables: a feed without the two dates of
  `feed_info.txt` is dated from its calendar files, and a date outside them is refused, where it
  returned an empty timetable. A route number shared by two routes says which one runs that day.
- `finance_frt_get_table`: a Fiscal Reference Tables page in two units gives the unit of each
  column in `info.column_units`, and repeated headings are named by their unit ("Actual (per
  cent of potential GDP)") instead of "Actual (2)".
- `minimum_wage_*`: a rate set for one group (women, men, a zone) no longer ends the rates of the
  others, so Ontario in 1967 and Prince Edward Island in 1970 return every rate in force. A day for
  which the file has only one group's rate says so.
- `isq_get_table`: headings that span several columns or rows sit over their own figures.
- `mb_stats_*`: a year-to-date tile says that its value covers January to the end of the quarter,
  in `value_covers`.
- `oeb_query_dataset`: `where` compares numbers as numbers: 1.5 no longer matches 15, nor 5 match -5.
- `ckan_read_resource`, `arcgis_hub_query_file`, `ab_opendata_read_resource` and the ECCC, NWT and
  Saskatchewan file readers: `limits` names the columns with cells cut at 500 characters, and counts
  the rows with cells past the last column of the table found.
- `eps_summarize_occurrences`: by month, a `top` smaller than the number of months returns the
  latest months, where it returned the oldest, and says what is left out.
- `gazette_list_issues` and `gazette_get_issue`: extra editions of the Canada Gazette are listed
  with their number and can be opened by date, or by date and number (`2026-12-21-x10`).
- `elections_provincial_get_results` and `elections_provincial_get_seats`: Champlain in 2003 and
  Saint-Jean in 1994 say that their figures are those of the new election held after a tie.
- `nrcan_minerals_get_series`: a total that crosses 2001 and 2002 says that oil and gas leave it.
- `cgc_query_exports`: a destination the file spells several ways (South Korea and Republic of
  Korea, Russia and Russian Federation, Saint Lucia and St. Lucia) is read whole from any of its
  names, and `limits` names the labels.
- `nrcan_fuel_prices_get_prices`: the current month carries the note that it is not over, as the
  current week did.
- `plan_query`: a question about national or provincial housing starts begins with
  StatCan's all-areas table (34-10-0158) and says that CMHC's portal tables for Canada
  and the provinces cover only centres of 10,000 people or more. Its CMHC calls name the
  starts category, and a French plan's CMHC calls use CMHC's French names.
- `plan_query`: Saskatchewan and Alberta oil questions each get a Petrinex call for their
  own province, and Ontario, Quebec and Alberta electricity steps, and British Columbia's
  wildfire map, stay out of plans about other provinces.
- `plan_query`: a population question about a year after 2021, or about now, begins with
  the population estimates and names the table for metropolitan areas (17-10-0148).
- `plan_query` and `check_answer` read "à Québec", "RMR de Québec" and "région de Québec"
  as Quebec City, not the province.
- `plan_query`: "fires" no longer brings Ontario municipal finances (FIR), nor
  "Trois-Rivières" and "Rivière-du-Loup" the weather tools. For a question about another
  country, the message says that `search_tools` finds the international tools.
- `cmhc_get_table_data`: `aggregate='annual'` and `'ytd'` work for Canada and the
  provinces. Results for them state which areas the table covers, and that CMHC's French
  and English portals answer the same starts request with different tables.
- `cmhc_*`: portal results carry CMHC's own data licence, which allows reuse and sale
  with its notice, instead of the website's personal-use terms. The Excel tables
  (`cmhc_dt_*`) keep the website's terms.
- `cmhc_get_table_data`: a "-" cell (no units exist) is null with the flag "-" in a table of
  rents, rates, prices or durations; it stays 0 in a table of counts. A quarterly French
  table states its period, and an unknown category says its name must be in the language
  of `lang`.
- `calc_rank` without a period ranks the latest period that most series have, so one
  suppressed place no longer moves the ranking back years.
- Hosted server: the address with a slash at the end, `/mcp/`, works. It was redirected to a
  plain `http://` address, which clients refuse to follow. It passes the same token, origin and
  rate checks as `/mcp`.
- Hosted server: browser clients on an allowed origin can use the 2026-07-28 protocol. The
  preflight answer now allows the `Mcp-Method` and `Mcp-Name` headers that protocol requires.
- `MAPLE_MAX_REQUESTS_PER_CLIENT` (off by default) no longer counts open `subscriptions/listen`
  streams, so a client that listens for changes can still call tools.
- A call that runs out of time while the server is converting a table, or while another call is
  already fetching the same data, says to make the same call again in about a minute. It used to
  say that retrying would time out again.
- One zip file that fails no longer pauses every other file on the same host: reading part of it
  counts as one failure, whatever the number of attempts, and the error names the HTTP status.
- A file that could not be read because the server was busy with other files says so and asks to
  try again. It was reported as too large. Both messages now have a French version.
- Brief results keep `freshness` when it says how far to trust the values, such as EPCOR's
  "unvalidated monitoring data", Hydro-Québec's raw flows and a partial final year.
- Brief results name the licence for Eurostat, the OECD, the IMF, the World Bank, the NWT Bureau
  of Statistics, the Ontario Energy Board and others whose licence text opens with the source.
  Several gave only "Source: ..." or "Two statements apply."
- `wds_get_cube_metadata`: a brief result returns every member that `member_limit` and
  `member_offset` ask for, not the first 10 of them.
- StatCan's quarterly population (17-10-0009) and non-permanent residents (17-10-0121) had
  null year-over-year and annual changes: StatCan files both as "Occasional Daily". Transforms
  now compare each quarter with the one a year before, and `context.frequency` says "Quarterly",
  with StatCan's own label in a note.
- `reproduce_code` for a whole StatCan table with `members` kept no row when the file writes a
  code after the name ("Colon and rectum [C18.0-C18.9, C19.9, C20.9, C26.0]"), and stopped on a
  column whose name ends with a space. Names now match with or without the code, in English or
  French, and an unknown dimension or member is refused.
- The scripts that rebuild a StatCan table through WDS write the same columns as StatCan's file
  when the first dimension is not called "Geography" (17-10-0022) and when members have a code
  (36-10-0434).
- `wds_query_table` said that a 2021 Census table (98-10) did not match its own dimensions. It now
  says that census files have another layout, and which tools read them.
- `statcan_pumf_tabulate`: Labour Force Survey files that call the variable SEX (2006 and 2010, for
  example) get standard errors and quality bands; when a survey's method cannot run, the note names
  what is missing.
- `statcan_pumf_tabulate`: a mean or total of the Census file's dwelling value or shelter cost says
  that it counts each household once per member, and which filter gives one record per household.
- `statcan_census_profile_get_data` gave every value the release date of the first. Each value has
  its own `release_date`.
- `cimt_get_trade` with `annualize` says when the latest year is not complete, and how many months
  each row sums (`months_covered`). It also says that StatCan's service sums whole calendar years
  whatever months are asked for.
- `cimt_get_province_breakdown` described imports as exports. Its note now says that imports are by
  province of clearance.
- `statcan_sdg_get_indicator_data` returns the indicator's name and unit (`indicator_name`,
  `units`).
- `statcan_indicators_get_indicators` no longer returns HTML tags inside three values (terms of
  trade and the two capital stocks).
- The Python, R, Julia and Stata scripts of `reproduce_code` with `frequency` treat the ends and the
  gaps of weekly and daily series as the tool does. The last year of a weekly Bank of Canada series
  was missing in the script, and a period with a long gap had a figure.
- `salary_summarize`: `threshold` is null for a year Alberta states none for. A 2020 summary
  gave the 2025 threshold.
- Payroll page: the Ontario and Alberta figures cite their price index, and British Columbia's
  rows no longer show under another province while a search runs.
- Pulse page: the day of the last policy rate change is labelled as the day it took effect.
- Website, README and skill: the exceptions to "an error, not a substitute value", the token of
  the HTTP server command, the four tools `MAPLE_QUERY_SERIES` hides, and the option names on
  the Stata page (`frequency`, not `freq:uency`).
- `ckan_datastore_aggregate`: numbers stored as text with a decimal comma or thousands
  separators ("9743,14", "1 234,50", "1,234.56") are read; Laval's contracts summed to half
  their value. Cells that cannot be read are counted on every portal, and "1,234", a thousand
  in English and a decimal in French, is never guessed.
- `nrcan_minerals_get_production`, 1990 to 2014: values written with unquoted thousands
  separators are read whole. The nonmetals total for 2008 came back as 19, not 19,375,536.
- `cer_query_file`: the "Week End" column of the weekly refinery files is read as a date, so
  the latest rows are the latest weeks and not those of January 1990. A column of month/day
  dates is read in the order its own values settle.
- `nfd_query_table`: sums name the provinces with no figure in a summed year.
- `statcan_indicators_get_indicators`: a fall that StatCan shows only with a down arrow has
  its minus sign.
- `ons_get_indicator` and `ons_get_series`: the unemployment, employment and inactivity rates
  and vacancies are three-month averages labelled by their middle month, not their last.
- Spreadsheets read by `nl_stats_`, `bc_stats_`, `mb_stats_`, `ckan_`, `arcgis_hub_` and the
  other file readers give a percentage as shown ("14.7%"), not as the stored fraction (0.147).
- `ilo_get_data` and `ilo_compare_countries`, when they read the ILO's second service:
  monthly and quarterly data kept nothing of the end year when `end_period` was a bare
  year, and a quarter given as a bound on monthly data was read as a month number (Q3 to
  Q4 returned March and April). Bounds now cover the months they name.
- `imf_search_series` compared the query with the first 200 series only, so Canada's
  balance of payments (735 series) had no "current account". It now searches them all.
- `ecb_get_indicator`: the deposit, refinancing and marginal lending rates have a row only
  on the days they change. A period with no change was reported as an outage of the ECB's
  portal; the answer now begins with the rate in force at the start of the period, and says
  so. `ecb_get_series` reports a period without values as such, not as an outage.
- `calgary_get_community_populations` stopped at 100 rows (in the letter H for 2019)
  without a word; the answer now gives the number of matching rows and says when more
  follow.
- `bcgw_get_active_wildfires`: `status` matches in any capitalisation ("out of control"
  matched no fire).
- `cihi_get_indicator_data`: `place` and `filters` match without accents ("Quebec" matched
  no row where the table writes "Québec").
- `dfo_landings_get_landings` with `region="Canada"` (or `"Atlantic"`) and `include_totals=False`
  returned nothing; it now leaves out only the species totals.
- `bis_compare_countries`: a note says what Canada's rank means for the three index
  indicators (change since the base period, not dearer homes or a stronger currency).
- `boc_get_group_observations` gives each series' status and last observation, as
  `boc_get_observations` does, so a survey question dropped in 2022 is marked discontinued.
- Large files of the BC Ministry of Environment, the ECB (a 23 MB structure), the IMF and
  Fisheries and Oceans Canada are parsed outside the event loop: one groundwater well's
  record held every other request on the server for over two seconds, on each call.
- `wds_search_cubes` puts titles with the question's own word before those with a longer one: "rent"
  listed pension ("rentes") and profitability ("rentabilité") tables first.
- A whole number is read as text only for table numbers, census and CMHC codes. A tariff
  item or an occupation code sent as a number is refused: 0401 (dairy) arrived as 401 and
  returned rubber belts. A list sent as text is read; a microdata filter of "24,35" is not
  taken for one code.
- `transform='index'` accepts weekly and quarterly base periods again, and quarterly
  population (17-10-0009) aggregates and compares by year.
- `calc_ratio` says when one series is at annual rates and the other is not: retail sales
  over GDP came out twelve times too small with no word about it.
- `wds_get_data_from_cube_coord`: a coordinate with one position too many is reported as such,
  not as a series Statistics Canada does not publish.
- Toronto: the City retired its councillor dataset, so `toronto_get_ward_profile` no longer
  returns `councillor` (it links the City's members page) and `toronto_get_councillors` says it holds the 2022-2026 council.
- `nrcan_fuel_prices_get_prices` marks a week or month that is not over.
- ECCC greenhouse gas facilities: the thresholds before 2009, and no 0, 0 coordinates.
- Pulse: a release out this morning is no longer "next"; a province's month is compared with
  its own year-ago month; Canada is shown for the territories' period.
- Payroll: chart notes match the measure drawn, Next stops at the last page, and a CSV title
  starting with "=" stays text.
- Reading a large Canadian Grain Commission or IRCC monthly file, and summing an IRCC table's
  rows, no longer holds up every other request to the server: both now run in the
  file-parsing pool. One study permit table (177,700 rows) stopped the server for about 4
  seconds at each query, on a laptop.
- `statcan_pumf_tabulate`: at most two tabulations run at once (new
  `MAPLE_PUMF_MAX_CONCURRENT`, default 2), in a pool of their own. Four at once used to hold
  every file-parsing thread, so other file reads failed at their time budget, and could use
  more memory than the hosted server has. The next ones wait their turn.
- `wds_query_table`, `eurostat_query_dataset`, `oecd_query_dataset`: the message on a failed query
  lists the dimension columns of the table asked for, not only the columns every table has.
- `aggregation="sum"` is refused for a rate, a percentage, an index or a series at annual
  rates, in the transforms of the `wds_`, `sdmx_` and `boc_` data tools and in `calc_`
  tools. Four quarters of GDP at annual rates used to add up to four times the year's GDP.
- Daily and weekly data: a sum with a missing value inside, and any period with a long hole,
  are null instead of a figure that leaves part of the period out. An index needs data
  that reach both ends of its base period.
- A percent change of a rate is still computed in percentage points when StatCan's list of
  units cannot be read.
- `statcan_pumf_tabulate`: means leave out codes labelled "Not available" or "Unknown", as
  they did "Not stated".
- `wds_query_series`: the example query counts the values behind each yearly average, so a
  part year shows.
- `boc_get_observations` and `boc_get_group_observations`: a `recent` window too long for one answer
  keeps the latest dates. It kept the oldest: `recent=5000` of a bond yield gave 2007 to 2016.
- Stata client: a daily or weekly Bank of Canada series loads whole. It stopped at the 2,000 or so
  latest dates, with a note in red.
- `boc_search_series`, `boc_search_groups` and `statcan_indicators_get_indicators` match a word
  from its start. "rent" listed "currently operating beyond capacity" and "Current account balance".
  The scripts of `reproduce_code` for the indicators keep the same rows.
- Stata client: `get` could load the wrong rows with no error: the published levels
  instead of the values computed for `transform` or `frequency`, the refused series or
  a table's dimensions instead of the data, the series' details instead of an SQL
  result, or JSON text when the first series had no observations. A query with no rows
  stops with "no observations" and keeps the data in memory.
- Stata client: a result too long for one answer is asked for in parts instead of losing
  its oldest periods, for `vector`, `table` and the StatCan vector tools of `get`.
- Stata client 0.6.2: periods written "Q1 2024", "T1 2024" or "Jan 2024" load as quarterly and
  monthly dates. They stayed text.
- Stata client: after an `append` or a `merge()` that stops with an error, `maplestats code` writes
  the script of the data still in memory. It refused, as if the rows had been joined.
- Stata client: `maplestats deflate` works without `generate()` for a variable whose name has more
  than 27 characters.
- Stata client: `cache()` does not keep a result with a series missing, which every later run
  repeated.
- Stata client: the help lists the values of `transform()`, `frequency()` and `aggregation()`.
- Stata client 0.6.5, the last findings of its review. `merge()` returns `r(n_merged)` and
  `r(n_unmatched)` with `nogenerate` and `generate()` too, and keeps both sources when
  `assert()` fails.
- Stata client 0.6.5: quality flags that ask for care are listed before the good ratings; a unit
  no longer names its scale twice; a dimension called "Level of ..." no longer replaces the
  level that `transform()` returns; and `all` drops "showing rows 1 to 200 of 2120" once every
  row is loaded.
- Stata client 0.6.5, dates and French: `cite` gives the day of the computer, not that of the
  UTC clock; the note of `deflate` has the day the index was read; and `lang(fr)` reaches the
  text of `deflate` and the commands that a result suggests.
- Stata client 0.6.5: quarterly population (table 17-10-0009) loads by quarter, not by day;
  `transform()` keeps the quality flags of the published values in the notes; and `merge` without
  dates asks for the span of every date variable, so none is left without values.
- Stata client 0.6.5: a result cut by the source, such as a map layer's, says that there are more
  rows, and the option `all` loads them. It loaded the first ones without a word.
- README and skill: Claude Desktop takes the hosted address in its Connectors settings, not in
  `claude_desktop_config.json`.
- Stata client 0.6.5, networks: a proxy password typed after a first failure is used; a token is
  sent through a proxy without a password; and a redirect, a sign-in page or a proxy that asks
  for a password is named in the error.
- Stata client 0.6.4, the other findings of its review. Loading: a series without values in the
  period is named, with the periods it has, instead of vanishing (`r(n_empty)`); Bank of Canada
  series that do not state a frequency, such as V122531, are monthly when their dates are.
- Stata client 0.6.4, `append` and `merge`: long `merge` says which of the values it brings have
  a quality flag, and no longer stops when a place has no values; `append` stops when the new
  rows count other periods than the data in memory, drops a label's unit when the units differ,
  and says when computed values go under published ones.
- Stata client 0.6.4, `all`: a first page cut to the size budget is asked for again (rows were
  repeated and others missing); a source that fails midway is an error, not a short result that
  `cache()` keeps; and tools that count rows with `max_rows` or `rows` are read whole.
- Stata client 0.6.4: `transform()` no longer reports as cut a series that came whole; a series
  that Statistics Canada's outage left out is not called missing from the table, and that answer
  is not cached; `deflate` replaces the unit in the label; and `code` says that its script does
  not make the deflated variables.
- Stata client: one series too long for an answer, such as the monthly Consumer Price Index since
  1914, comes whole. Its oldest periods were left out, with a warning.
- Stata client: `geography(Alberta "Ontario")`, with quotes around only some names, is read as two
  members.
- Stata client: `merge` keeps the order of the data in memory, and appended panels keep the names
  of their vectors.
- Stata client: a member's number loads that member. `age(9)` loaded "15 to 19 years", and
  `geography(AB)` loaded Newfoundland and Labrador, because part of a name came first.
- Stata client: a dimension called "Value" or "Unit" no longer overwrites the figures of a panel.
- Stata client: options typed before the comma of `maplestats table` stop the command. They were
  ignored, and Canada was loaded.
- Stata client: `cache()` finds its file on another day when the period runs to the latest.
- `reproduce_code`: R scripts for `transform="index"` gave the first period's index to every
  row (or a missing value to every row, when that period had none). They now give one index per
  period, as the tool and the Python and Julia scripts do.
- `reproduce_code` for a full Statistics Canada table and the script of
  `wds_get_full_table_download` keep the periods `wds_query_table` keeps: `end_period="2019"`
  left out 2019/2020 in a table of school or fiscal years, and `start_period="2018-01"` left out
  2018 in an annual table.
- `wds_query_table`: when Statistics Canada's file is behind its captcha and the slice is read
  through WDS, `status` and `symbol` hold the file's codes (A to F, `..`, `0s`, `x`, `p`, `r`),
  not only E, F and x; `coordinate` has the file's form (2.1.1); and the empty points WDS adds
  after a series' last release are left out, as in the file.
- Statistics Canada series of a table whose first dimension is a geography under another name
  (37-10-0030's "Province of study") have their place in `context.geography` and in the
  `geography` column of `wds_query_series`; `check_answer` checks it, and `calc_rank` keeps
  Canada out of the ranking.
- `wds_get_data_from_vectors` and the vector range tools return the series in the order asked:
  a call soon after another one for the same vectors had that call's order. A repeated vector id
  gives one series.
- `arcgis_hub_query_file`: a large CSV that could not be read no longer stays in the
  server's memory, and when the server stops while it prepares one, most likely for lack of
  memory, the error says so and what to do next, and no partial file is left on disk.
- ArcGIS portals: `arcgis_hub_get_dataset` reads apps and dashboards that a search of the
  whole catalogue lists; they answered "not found" on portals that keep them out of their
  dataset collection.
- `elections_results_get_historical_candidates` says that Harvard Dataverse is down, with
  its status page, instead of a bare HTTP 403.
- Toronto neighbourhood tools work again with the 158-neighbourhood model: the City dropped a
  column they read from its boundary table on 2026-12-17.
- `crea_get_hpi_links` finds the December 2026 MLS® HPI file, in English and in French, under
  CREA's new file name.
- `arcgis_hub_query_feature_layer` on an app, a map or a dashboard says that it is a web page and
  how to find the layer behind it, instead of pointing to download links it does not have.
- `wds_search_cubes` understands plain questions. "Cost of eggs", "poverty rate", "food bank use" or
  "work from home" find the tables StatCan titles with other words, a word no longer matches inside
  another ("rate" in "operating"), and tables that are still updated come before those that ended.
- `search_tools` leads everyday topics (crime, poverty, divorce, grocery prices, flu) to the
  Statistics Canada and Public Health Agency tools that hold them.

### Security

- `/chatgpt/mcp//` (a second slash) was served without the token, origin, rate and
  concurrency checks. Only `/chatgpt/mcp` and `/chatgpt/mcp/` are served now.
- CSV files: the caller's list of allowed hosts is checked before the cache, not only on a
  download. The CSV and ArcGIS readers refuse numeric spellings of a private address
  (`127.1`, `0x7f000001`, `2130706433`), and the CSV reader `localhost.`.
- The hosted server refuses every spelling of its address except `/mcp`, `/mcp/`, `/chatgpt/mcp` and
  `/chatgpt/mcp/`. `/mcp%0A` was served without the token, origin, rate and size checks.

## [0.9.0] - 2026-12-12

Provincial public-sector salary disclosures for British Columbia, Alberta and
Ontario (`salary_*`), with Payroll and Pulse pages on the website. One breaking
change: `fed_get_indicator` drops `cad_per_usd_monthly`, which the Federal
Reserve no longer publishes (use the Bank of Canada's FXMUSDCAD).

### Added

- Website: a Payroll page (`payroll.html`, English and French), a dashboard of
  British Columbia public service pay from FYE2007 on, drawn from recorded
  `salary_summarize`, `salary_search` and `wds_get_data_from_vectors` calls
  (`scripts/capture_cases.py payroll`). Pick a fiscal year and dollars as paid
  or in latest-year dollars; it shows headcount, pay, salary bands, role
  categories, the role mix over time and the count above the $75,000 bar raised
  with British Columbia's CPI. Its employee search asks the server live with
  `include_names=false`, so names never reach the page.
- Salary disclosures for Alberta and Ontario: the `salary_` tools take
  `jurisdiction="ab"` and `"on"` beside `"bc"`.
  - Alberta (`"ab"`): the Government of Alberta's own employees above its
    yearly threshold ($133,813 for 2025), calendar years 2019 on, from the one
    salary and severance CSV on Open Alberta (Open Government Licence -
    Alberta). Rows carry ministry, position title and class, base salary,
    benefits and severance, and no names, so a name filter or name sort is
    refused. `salary_list_disclosures` gives each year's threshold.
  - Ontario (`"on"`): the Public Sector Salary Disclosure ("sunshine list"),
    everyone paid $100,000 or more by a public sector employer, 2021 on (about
    400,000 rows a year). The yearly files are over the module's 20 MB cap, so
    MapleStats queries the search service behind ontario.ca's own table:
    searches, counts, totals and salary bands are computed there, and medians
    are that service's percentile estimate. Name sorts, `inferred_category` and
    paging past 10,000 rows are refused. Each result is flagged `not_allowed`
    for commercial use: the lists are © King's Printer for Ontario,
    non-commercial reproduction only.
  - New optional `employer` filter on `salary_search` and `salary_summarize`
    (Ontario employer, Alberta ministry) and `group_by="sector"` or
    `"fiscal_year_and_sector"` (Ontario sector, Alberta ministry). Rows gain
    `employer`, `sector`, `position_class`, `benefits` and `severance` where the
    province publishes them; British Columbia's results are unchanged.
- Website: Payroll Explorer has an Alberta and Ontario section (people listed,
  total and median pay, the top salary's title and employer, by sector or
  ministry and by year), and its employee search can switch province.
- Provincial public-sector salary disclosures (`salary_*`, new module
  `salary_disclosure`), starting with British Columbia's "Other Employees"
  schedule of employees paid $75,000 or more, FYE2007 to FYE2026 (201,486 rows,
  BC Data Catalogue, Open Government Licence - British Columbia).
  `salary_list_disclosures` lists the fiscal-year files, `salary_search` finds
  rows by name, position title, inferred role category, fiscal year and pay
  range (`include_names=false` returns the rows without names, and refuses a
  name filter), and `salary_summarize` gives count, total, median, mean,
  minimum and maximum pay by fiscal year, role category or both, or the salary
  distribution in bands (`group_by="salary_band"` or
  `"fiscal_year_and_salary_band"`, `band_width` 1,000 to 100,000, default
  10,000; bands start at multiples of the width, so $75,000 is in
  $70,000-$80,000). The role category
  (`inferred_category`) is MapleStats' grouping of position titles by keyword
  rules, not a classification BC publishes. Results say that the $75,000
  threshold is nominal and never indexed, that the files have no ministry
  field and that FYE2007-2008 have no titles. Other provinces are added as
  entries of the `jurisdiction` argument.

### Changed

- Chat demo: the page now looks like the MapleStats website (its fonts, served
  by the chat service, its red and black, square corners, the maple mark linking
  to the site) and uses the site's colour-blind-checked series palette. Once a
  conversation starts, the "Before you ask" notes fold and the example questions
  step aside; New chat brings them back. On phones the header fits one row and
  the note under the question box is one line. The sources list no longer ends a
  call that has no URL with a stray colon.
- Website: one brand red, #d8261c, the logo's red, for links, buttons, charts
  and the Payroll page (was #c8221a). The light grey panel is one step lighter
  (#f4f4f2) so red links on it keep 4.5:1 contrast.
- Website: one chart blue, #3b6fb6 (#5e8fdc in dark mode); the Payroll page
  and the chat demo now use the site's first two chart colours.
- Website: the Payroll page's tables use the site's table style
  (`chart-table`); unused colour tokens are removed from `site.css` and
  `--amber`, which holds a red, is renamed `--signal`.
- Website: the test for outside requests now also catches protocol-relative
  addresses and allows exactly one script host, GoatCounter's gc.zgo.at,
  which the privacy page names.
- Chat demo: marked and DOMPurify are served from the demo itself
  (`chat/static/vendor/`, still pinned by hash) instead of cdnjs; the brand,
  body text, legend swatches and code blocks use the website's sizes and
  square corners, and the demo serves IBM Plex Mono for code and the brand
  tag.
- AGENTS.md states which no-break space the build puts before each French
  punctuation mark.
- Home page: the links under the setup prompt now read "Open Pulse" and "Open
  Payroll Explorer" ("Ouvrir Pulse", "Ouvrir l'Explorateur de la paie"), so both
  apps are reachable from the top of the page by name.
- Website navigation: the header now has eight entries instead of twelve. Pulse,
  Payroll Explorer, the chat demo and Demos sit under an Apps menu; the StatCan
  and Toronto guides sit under Guides. Each menu entry carries a one-line
  description, the menu holding the current page is marked, and Escape or a click
  outside closes it. Without JavaScript both menus show as plain rows of links.
  The Economy page is now called Pulse and the Payroll page Payroll Explorer
  (Explorateur de la paie in French), and the home page links to Payroll Explorer.
- The Pulse page is now a dashboard rather than an article: a compact header with the data date and the next Statistics Canada release, a sticky row of section links, fourteen indicator tiles with sparklines that link to their charts, the four readings with their explanations folded under "Why it matters", a side column with the Bank of Canada policy rate and the release calendar, and the charts two to a row. It adds a final domestic demand tile and a Canadian dollar chart.

### Removed

- `fed_get_indicator` no longer offers `cad_per_usd_monthly`. The Federal Reserve's H.10 file of
  2026-12-08 dropped every monthly currency average, and the Fed publishes no separate G.5 data
  file. For the monthly average of the Canadian dollar, use the Bank of Canada's FXMUSDCAD
  (`boc_get_observations`); the Fed's business-day rate stays available as `cad_per_usd`.

### Fixed

- Canada Vigilance reaction search reads the extract again. Since 2026-12-03 Health Canada wraps the
  old ZIP, stored uncompressed, inside an outer ZIP whose header gives no sizes; the reader now walks
  into the inner ZIP instead of stopping.
- `nrcan_energy_use` tables: the site's ColdFusion error page (served with HTTP 200, and laid out in
  a table) is reported as the source being unavailable, and is no longer returned and cached for
  24 hours as a table titled with the error.
- WDS unavailable-series notes distinguish missing observations from table-wide
  non-publication. When metadata identifies the excluding-unclassified industry
  aggregate, suggest checking its coordinate without substituting its values.

## [0.8.0] - 2026-12-08

New publishers and tools: `petrinex`, `who`, `cra_tax_stats`, `irb`, `gac_aid_*`,
`research_awards_*`, `calgary_`, `transit_rt`, `tc_cadors`, `nrcan_fuel_prices_*`,
House of Commons recorded votes, and SQL over a whole StatCan table with
`wds_query_table`. Two modules are removed, `fred_` and `nrcan_nbac_`, and CanadaBuys
is left out of the `ckan_` tools; see Removed for what replaces each. The rest of the
release is review fixes across the source modules and the Maple Test benchmark.

### Added

- Open Alberta: three named tools for Treasury Board and Finance products that were
  reachable only through `ab_opendata_search_datasets` and `ab_opendata_read_resource`
  (#266). `ab_opendata_get_activity_index` returns the monthly Alberta Activity
  Index (January 1981 = 100, 1981 to the latest month). `ab_opendata_get_population_projection`
  returns the population projections to 2051 for Alberta (low, medium and high
  scenarios) or one area of 14 sub-provincial geographies (census divisions, CMAs,
  economic regions, local geographic areas, health and school areas; medium
  scenario), by gender and optionally by single year of age.
  `ab_opendata_get_population_projection_summary` returns the projections summary:
  population, growth, ratios and the components of growth (births, deaths,
  migration). They find the newest edition and the current file themselves and read
  it with the existing Open Alberta reader; all three datasets are under the Open
  Government Licence - Alberta, cited in each result. The budget fiscal plan tables
  are not covered: their workbook answered HTTP 500 on 2026-11-19.
- `aer_st3_get_monthly_statistics`: AER's ST3 Alberta Energy Resource Industries
  Monthly Statistics as tidy monthly rows (period, line, section, value, unit) for
  oil, gas, NGL, ethane, propane, butane, sulphur and oil prices, from 2017 to the
  current year. It reads every workbook the ST3 page links, across the files' layout
  changes (moved month and label columns, the revised 2026 gas report, the 2017-2019
  ZIP archives and the 2023 oil-price .xls). Each year carries AER's run date and the
  months published, and `revision_note` says how monthly releases revise earlier
  months and that the 2026 gas report changed method. Butane 2021 is linked as a PDF
  only, so it is not covered. AER's copyright terms (non-commercial reproduction with
  attribution) are in provenance.
- `arcgis_hub_query_file` reads stored CSV and Excel tables, including tables in ZIP
  bundles. It lists file paths and worksheet names and returns structured rows with
  column selection, filters, and pagination.
- `arcgis_hub_query_file` reads public ArcGIS Hub Document Links on approved data hosts. Use `limit=0` to inspect columns and count matching rows. File provenance includes the catalogue page, final download URL and retrieval time.
- `/stats` counts requests the HTTP layer refused, by reason only (`rate_limited`,
  `client_busy`, `server_busy`), in memory.
- The `calgary_` module (City of Calgary, data.calgary.ca, issue #266): named tools
  for datasets that were reachable only through `socrata_` search before.
  `calgary_list_building_permits` lists building permits (every application since
  1999, refreshed daily) by community, permit class, work class, status, address or
  date; `calgary_summarize_building_permits` counts them, with the housing units they
  add and their estimated cost, by community, class, status, year or month, computed
  by Socrata over every match; `calgary_get_community_populations` gives population,
  occupied dwellings and persons per unit by community from the civic census,
  1968-2019 (the City held no civic census after 2019), or summed for the city.
  Open Government Licence - City of Calgary 2.1, commercial use allowed. The Calgary
  Police Service community crime and disorder statistics are not covered: the City
  took both datasets off public access (they redirect to a login page, checked live
  on 2026-11-19).
- The chat demo has "Get the code" and "Download Excel" buttons under each answer that fetched
  data. "Get the code" shows the R, Python, Stata, Julia and Excel Power Query scripts that
  `reproduce_code` writes for a data call behind the answer, with copy and download buttons;
  "Download Excel" saves the rows as an .xlsx from `reproduce_workbook` (base64 delivery). With
  several calls behind an answer, a list picks which one. The chat service asks the MCP server
  through `call_tool` (new `POST /api/code` and `POST /api/workbook`); no model is called, and
  the exports have their own hourly limit per address (`CHAT_EXPORT_PER_HOUR`, 30).
- The chat demo has a French interface: a switch in the header (the first visit follows the
  browser's language) puts every string of the page in French, and the service then answers
  limits and errors in French and tells the model to pass `lang="fr"` to `plan_query` and every
  tool.
- `cihi_workforce_*`: the CIHI health workforce files left out in the first release are now
  read (issue #252). Quick Stats: the hidden data sheets behind its dashboards (supply,
  inflow and outflow, direct care, profiles by profession, graduate migration, hospital
  staffing, vacancies) are tables named after their sheet. The physician workbook's hidden
  `Supply` sheet, the data behind the Table B drop-down, is a table too (`hidden_sheet` in
  `cihi_workforce_list_tables`). The COVID-19, virtual care, Commonwealth Fund survey
  (tables `Q1`, `Q87.2`, ...) and 2016-2020 health care provider workbooks are read: a banner
  row over the header is skipped, zero-width characters in cells are dropped, and "Table 1A"
  titles are recognized. The two `.zip` archives of older releases are listed by their
  workbooks (`archive` names the archive), each read by HTTP range requests without
  downloading the archive. The 40.3 MB NPDB historical utilization 1996-2014 workbook is read
  by parts within the unchanged 30 MiB cap: its Table 2, Table 3 and notes are read, and its
  Table 1 (418,139 rows, 29.5 MB compressed) is listed in `skipped` as too large.
- `cra_tax_stats` module: CRA individual income tax statistics from open.canada.ca
  (Open Government Licence - Canada), harmonized across tax-year editions.
  `cra_tax_stats_get_t1_table` reads the T1 Final Basic Tables (Individual Income Tax
  Return Statistics) for tax years 2018 to 2024: Table 1 by province, 2 by income class,
  3 by source of income, 4 by age and gender, 5 by province of residence, with province
  files for Tables 2 and 4. `cra_tax_stats_get_t1_series` follows one line item across
  every edition. `cra_tax_stats_get_fsa_table` and `cra_tax_stats_get_fsa_series` read
  the statistics by forward sortation area (Tables 1a to 1e and 2) for tax years 2017 to
  2021. `cra_tax_stats_list_tables` lists the editions and the files found in each. File
  names, headers and units change between editions (Table 1 in millions of dollars to
  2021, FSA amounts in dollars to 2020); every amount comes back in thousands of dollars
  with the unit the file published. T1 tax years 2015 to 2017 are left out because their
  file links answer 404.
- `elections_financial_returns_search_contributions`: Elections Canada's public register
  of political contributions as each recipient filed it (contributions to a registered
  party, candidate, riding association, leadership or nomination contestant), read from the
  portal's own search in English or French. Filters by recipient type, party (named in
  either language, so "Parti conservateur" and "Conservative" both work), candidate or
  contestant name, words of the recipient's name, contributor name, contributor province,
  type of contributor, monetary or non-monetary, amount range, date range and return
  status; newest first, paged, with the portal's own count. Names match whole words, and a
  last name is compared with the last name only (the portal matches by first letters, so
  a first name that is another person's last name came back too).
  A search needs a name or both dates. A contributor name also needs a candidate's name, a
  party or both dates, because only those reach the portal (words of the recipient's name
  are applied to the rows afterwards and narrow nothing). Unless a candidate's name or a
  party is given, the dates may span at most 366 days; a contributor name does not lift
  that. A search over 10,000 contributions is refused with the count, since the portal's
  export always carries every row. Amounts are read in each language's own format (English
  `4394.78`, French `4394,78`) and the amount range is sent in the format each form
  accepts, so the same search gives the same totals in both languages. The fiscal year or
  event date is a date, or the year alone when that is all the register gives, and rows
  with neither are counted in the result's limits.
  Rows are contributions as filed: a contributor name can belong to several people and one
  person can appear under several spellings, so the rows for a name are not one person's
  donations. Contributor names, cities and provinces are returned; the postal code the
  register shows is dropped when the rows are read and is never returned or cached.
- `elections_financial_returns_summarize_contributions`: dollars and number of
  contributions of one such search by recipient, party, year, contributor province,
  contributor type or financial report, from the rows read only, with how many rows the
  totals cover. A party's quarterly and annual returns list the same contribution, so a
  total is left empty (null) wherever the rows come from more than one kind of return, for
  a group and for all the rows together, rather than shown as a sum that counts it twice;
  `group_by="financial_report"` gives each return's own total.
- `feedback_draft_issue`: when a tool misbehaves, drafts the bug report for the
  maintainers in the repository's bug form, with the server version filled in
  (a hosted user could not look it up) and keys, tokens, email addresses and
  home-folder paths removed, saying what was removed. `issue_url` opens GitHub's
  form with the fields already filled in (the title only when the text is too
  long for a link), and `search_url` lists open issues on the same tool. Nothing
  is sent or stored: the user approves the exact text and files it, as
  docs://report-issue sets out.
- `gac_aid_search_projects`, `gac_aid_get_project` and `gac_aid_summarize`: Global Affairs
  Canada's international assistance projects, from the six IATI 2.03 activity files behind
  its Project Browser (about 8,900 projects under implementation, in finalisation or
  closed; Open Government Licence - Canada). Search by words of the title or description
  in either language, recipient country or region, DAC sector, status, executing partner
  and years; read one project with its budgets and its transactions by fiscal or calendar
  year; total commitments and disbursements by country, sector, year, partner or status.
  Commitments and disbursements are always separate figures in Canadian dollars, and an
  amount attributed to a country, region or sector is the project amount times the
  percentage GAC reports for it, so totals by country or by sector do not double count.
  Under a country, region or sector filter both tools report the same totals:
  `commitment` and `disbursement` count each matching project in full, and
  `attributed_commitment` and `attributed_disbursement` count only the share under the
  filter, which is what the rows of `gac_aid_summarize` add up to.
- A country is read by its whole name, a common alternative (Vietnam, Syria, Laos, Turkey,
  Russia, Ivory Coast, DRC, the West Bank and Gaza, Burma, USA, UK) or the first words of
  its name, in English or French. Words found only inside another name are refused with
  the candidates, and the error points to `region` when the name is one: `country="Africa"`
  is not South Africa. A country or region that no project lists (France, or a code the
  IATI list keeps but GAC never uses) matches nothing and the result says so; with
  `status` set, the note says only that no project of that status lists it. `country`
  and `region` together keep projects that list either, and the `filters` echo says so.
  A five-digit sector such as 15130 includes GAC's own seven-digit codes under it
  (1513010 to 1513030), the echo lists every sector code a name resolved to, and a
  sector code in neither DAC list is refused with the codes that start like it.
- With `year_from` or `year_to`, `gac_aid_summarize` counts a project, in its rows and in
  `matching_projects`, only if it has a commitment or a disbursement dated in those years.
  The count of projects left out for lacking a start or end date covers only projects
  that pass every other filter. `gac_aid_search_projects` pages hold at most 50 projects,
  so a page of French rows stays well inside the response budget. The six files, about
  30 MB gzipped in all, are downloaded one at a time, across calls as well, and only a
  compact index of each is cached after it is parsed as a stream in the parsing pool;
  `gac_aid_get_project` stops reading at the file that holds the project.
- Website: the home page links to the Pulse page, from the setup links and
  from a card under the demos that shows the latest inflation, unemployment
  and policy rate.
- `MAPLE_INTERNAL_TOKEN` now also opens a maintainer lane: a call whose
  `X-Maple-Internal` header carries it skips the rate limit and the per-client cap
  and takes one of its own slots (`MAPLE_ADMIN_CONCURRENT_REQUESTS`, default 4), so a
  full public pool cannot lock the maintainer out. A wrong or missing header is an
  ordinary call; with `MAPLE_AUTH_TOKEN` set, the Bearer token is still required.
- New `irb` module: Immigration and Refugee Board of Canada, Refugee Protection Division.
  `irb_get_rpd_outcomes` returns refugee claims by country of alleged persecution and
  calendar year from 2013 (referred, accepted, rejected, abandoned, withdrawn and other,
  total finalized, pending), by country name in English or French or ISO code, with an
  acceptance rate labelled with its formula and totals that say which quarters they
  cover; the current year is named as a partial year. The default source is the IRB's own
  yearly web tables, the only place with those outcomes. They fall under the IRB's
  non-commercial terms (commercial redistribution needs the Government of Canada's
  permission), which every result, the module description and the tool descriptions
  state. `table="decisions"` reads the IRB's open-data files on open.canada.ca
  (positive, negative, other) as of a snapshot quarter, under the Open Government
  Licence - Canada and a coverage of their own (every decision rendered since 2013),
  which those results state. `irb_list_quarters` lists the years, the
  current year's coverage and the snapshot files with their dates.
- A "--" in the IRB's tables is a number the IRB withheld: every value under 20 and,
  so that a hidden value cannot be worked out from a total, sometimes the next-lowest
  value, which can be 20 or more. It stays null with "--" in `markers`, never 0 or
  any other number, and a total that would need it is left null.
- Decisions line up with claims as follows: positive and negative are the yearly tables'
  accepted and rejected (to within a few cases from 2020, widely apart for 2013 to
  2019, because the files count every decision rendered since 2013 and the tables only
  claims referred on or after 2012-12-15), and only other differs from abandoned
  plus withdrawn and other.
- Rows the IRB does not tie to a state (Stateless, Unknown, Blank, England, Northern
  Ireland, UK protected person, Nevis, Yugoslavia) match by their English or their
  French label, on either language's page or file.
- Dataset lookups and file downloads from open.canada.ca are paced with the buckets
  `ckan_read_resource` uses for that host, which has a 20-second crawl delay.
- `ab_economic_list_tables`: each table has an `internal` flag, true for the
  dashboard's own working tables (its index and lookup tables, `_stage` copies that
  stopped updating, `Defence_*` project lists), and these come after the published
  tables. `_SQL` tables are not marked: some are the live copy of a StatCan table.
  Issue #265.
- `statcan_census_profile_search_geography`: `level` is now optional. Without it, a
  province, territory or "Canada" by name is searched at the provinces level, an FSA
  (T5J) at the FSA level and any other name as a municipality (census subdivision),
  and the result's `provenance.coverage` says which level was used. An empty query
  without a level is refused with the levels to choose from. Issue #273.
- After each deploy to Azure, `docker.yml` runs the live module steps of
  `scripts/smoke_test_modules.py --url` against the new revision (`check-azure-live`),
  so a source that answers Azure differently shows up the same day.
- Maple Test runs record `routed_calls` (each `call_tool` call's tool and the error code
  of its result), and `grade` reports the share of first calls to a tool refused as
  `invalid_input`, by arm, so argument-name regressions show (issue #273).
- Maple Test neutral suite (`--version neutral`): 50 questions written blind and keyed from
  the publishers, 35 in English and 15 in French, asked with v5's prompt and graded like v5.
  Its five out-of-scope questions (`eval_type: "out_of_scope"`) are asked and kept but left
  out of every score, for a reading by hand.
- The Maple Test's `run` and `run-many` take `--pause SECONDS`, a wait after each answer, so
  a long local run (with `--workers 1`) does not trip a publisher's abuse protection, such
  as StatCan's www150 block after heavy use.
- New Maple Test runs record their answer key, effective prompt, settings and
  available environment identifiers in a manifest beside the answers. Resuming
  refuses inconsistent inputs, and grading uses the saved key even after the
  working key changes. Legacy runs remain gradeable with an explicit limitation;
  reports identify the current adjudication and citation-cache inputs by hash.
- The Maple Test's `run` and `run-many` take `--resume`, which carries on in the newest run file
  of the same arm and model and asks only the answers it lacks. `run` also no longer records the
  CLI's usage-limit reply as an answer: it waits until the reset time the reply names, then asks
  again. On 2026-11-22, 55 answers had to be set aside by hand after the limit was reached.
- Maple Test v4 results for every server (2026-11-22), now the headline in the README, the
  benchmarks page and the FAQ. On the 25 fresh questions, written and keyed before any server
  saw them, MapleStats answered 84.0% correctly with no hallucinated answer. The nine other
  Canadian data servers answered 36.0% to 64.0%, and the model alone 16.0%. On the 14
  Statistics Canada and Bank of Canada questions, MapleStats answered 13 and six other servers
  11. Every answer, grade, cost and override is in `tests/maple_test/` (README, "Results,
  2026-11-22: every server").
- Maple Test v4 has a hard held-out test set: 25 questions (H-01 to H-25) written and keyed
  on 2026-12-01 from the publishers' own APIs (`build_key_v4_hard.py`, with `--check`),
  before any server or chat app answered them. They ask for what the publishers hold but no
  release prints (regional and city cells, data vintages, quality flags, metadata, nearby
  refusals), so a web-search agent can no longer match an agent with data access. The fresh
  set (N-01 to N-25) moved to dev, and the five replacements it owed are in the new set.
- Maple Test v5 (`maple_test_v5.json`, `build_key_v5.py`): the owner's review of v4's dev
  questions on 2026-12-05. 92 questions are kept, 3 have their grading fixed, 20 are
  rewritten to be harder (V-01 to V-20) and 47 are dropped, for 115 questions. The 25 hard
  questions stay the test set. `build_key_v5_rewrites.py` fetches the rewrites' answers live
  from the publishers, in an open part and a StatCan part, each with `--check`.
- `nrcan_fuel_prices_list_locations` and `nrcan_fuel_prices_get_prices`: Natural Resources
  Canada's average retail fuel prices by city (issue #249). Regular, mid-grade and premium
  gasoline, diesel, auto propane and furnace oil, for 71 cities and Canada, in cents per
  litre with the taxes, marketing margin and refining margin in each price. Daily prices
  cover the last 43 business days; weekly (weeks ending Tuesday) and monthly averages go
  back to 2016. When NRCan serves a product at another frequency than asked (auto propane
  asked monthly comes back weekly), the result says so. NRCan's terms allow non-commercial
  reproduction only, and NRCan says the prices rely on third-party data; both are in
  `provenance`.
- House of Commons recorded votes in the `ourcommons_` module, from the House's own XML
  feeds in English and French (the votes feed answered HTTP 403 from the development
  machine on 2026-10-10 and answers again; checked live 2026-11-29).
  `ourcommons_list_votes` lists a session's recorded votes (divisions), newest first,
  with yeas, nays, paired, result, type of business and the bill number, filtered by
  date range, result, whole words of the subject and bill, with the session's tally by
  result and type and the 13 sessions the House has (38-1, 2004, to 45-1).
  `ourcommons_get_vote` gives one vote's ballot for every member with the party, riding
  and province they held on the day of the vote, a table of each party's yeas, nays and
  paired, and filters by party, province, position and name; the totals equal the
  ballots (checked on every vote of 43-1 and on 11 more from 38-1 to 45-1).
  `ourcommons_get_member_votes` gives one member's votes in a session, filtered the same
  way, with the counts.
- Party filters take a caucus's whole name or a short one, in either language
  (`Bloc`, `Liberals`, `libéraux`, `NDP`, `NPD`, `néo-démocrates`, `Green`, `Verts`,
  `Independents`), and never reach a name inside another: "Conservative" does not find
  "Independent Conservative" and "Green" never a surname, and runs of spaces in a name
  count as one. A name that is no caucus (a misspelt or unlisted one) is refused with
  `InvalidInput` listing the caucuses the vote has, instead of an empty list that reads
  as "nobody of that party voted"; a party the House does know that has no ballot on the
  vote (no seat then, absent) is an empty list with a note naming the caucuses that did
  vote. Province filters take names and two-letter codes.
- `ourcommons_get_member_votes` names the member's caucus, riding and province
  `current_party`, `current_constituency` and `current_province`: the House's feed for a
  member prints the most recent ones on every row (the current ones, or the last held for
  a former member), so a member who changed caucus or riding shows the new one on earlier
  votes too (checked live 2026-11-29: Pierre Poilievre's 886 votes in 44-1 all say Battle
  River-Crowfoot, Alberta, where his ballot on 44-1 vote 1 says Carleton, Ontario; Justin
  Trudeau's 784 say Liberal, Papineau, the seat he held until 2025-04-27).
  `provenance.coverage` says so and points to `ourcommons_get_vote`, whose ballots carry
  the party and riding on the day of the vote.
- A session given in full (`'45-1'`) no longer needs the House's HTML session menu: when
  that page cannot be read (down, moved, or its markup changed) the session's own feed is
  read directly and `provenance.limits` says `sessions_available` is empty (a menu that
  failed is not asked again for 2 minutes, so a page that hangs does not slow every call);
  a session the menu does not list yet (the menu is cached for hours) is read the same
  way. An unknown
  session, vote or member is `NotFound` even though the House answers each with an empty
  200; without a session, a menu that cannot be read is an upstream error (a moved page
  included, not `NotFound`). A page that is not XML is an upstream error and is not
  cached. House of Commons terms (the Speaker's permission, no commercial use) in
  `provenance.licence`. Not covered: bills and their status (LEGISinfo), the sitting number
  and the motion text (on the House's web page for each vote, not in its feed).
- New `petrinex` module: Petrinex's public oil and gas data for Alberta and Saskatchewan,
  from its documented public-data API (`www.petrinex.gov.ab.ca/publicdata/API/Files`, no
  login; checked live 2026-11-29). `petrinex_list_files` gives the months published (the
  current production year and the four before it: 2022-01 to 2026-10 on that date) and
  the registers, with the rows and sizes of each;
  `petrinex_get_volumes` returns monthly conventional volumetrics by reporting facility,
  activity, product and well (gas in e3m3, liquids in m3, sulphur in tonnes), filtered
  by facility ID or name, facility type, operator ID or name, product (`oil`, `gas` or a
  code), activity, well UWI or legal location, with totals by product and each row's
  submission date; `petrinex_summarize_production` sums production by product,
  operator, facility, facility type or activity, largest first (activity `PROD`, the
  production reported at batteries and gathering systems, by default);
  `petrinex_search_facilities` and `petrinex_search_wells` search the nightly registers
  of about 163,000 facilities and 315,000 well-to-facility links by name, ID, type,
  operator, status, legal location or UWI; with both provinces the limit is shared
  between them, so Saskatchewan's rows are not crowded out by Alberta's.
  Every file is one whole download (a zip of a zip of a CSV; the host ignores `Range`
  and refuses `HEAD`), so files are read one at a time through the module's limiter
  (one request every two seconds) and a host lock, never in parallel and never by
  range. A call reads at most three monthly files; one that cannot finish inside its time
  ceiling is refused whole, never returned as totals over part of the period. The shared
  40 MB file cap and 200,000-byte response budget are used as they stand: Alberta's
  66.8 MB well infrastructure file is over the cap and is not read (`petrinex_list_files`
  says so and gives its URL), and the other registers no tool needs are listed, not read.
  No month is ever final (a share of rows is amended after the month after production,
  and the result says how many); masked (`***`) and blank volumes are never summed or
  turned into zeros; the public files leave out oil sands plants, waste plants and
  protected facilities, so totals are not provincial production. Totals are listed per
  activity and product (production, receipts and dispositions are never added to one
  another), and opening and closing inventories, which are stocks, are listed month by
  month and never added across months; a ranking across products says it ranks across
  units. A `facility_id` shorter than the 7-character identifier is refused, and one that
  matches several facilities (1,814 Alberta identifiers are shared by two IDs, such as a
  battery and a compressor station) is refused with the IDs listed. A file with a row
  shorter than its header is refused, and a file found damaged while it is read is dropped
  from the cache. Each download is cut off at the time left on the call. Reconciled with Statistics Canada tables 25-10-0086-01 (gas) and 25-10-0063-01
  (crude oil) for three recent months: Saskatchewan gas and oil, Alberta oil and
  condensate are within 1% of them and Alberta gas within 6% (the public file's
  exclusions explain the gap).
  Petrinex's terms (`petrinex.ca/terms`: the material is Government of Alberta
  property, free for non-commercial use with Crown copyright acknowledged, and consent
  must be arranged first for commercial use) are in every result's `provenance.licence`
  (`commercial_use` is `not_allowed`) and caveat, and in the module description.
  `www.petrinex.gov.ab.ca` and `www.petrinex.ca` publish no `robots.txt` (both answer
  404). British Columbia and Manitoba have code reports only, no volumes, so any
  province other than `AB` or `SK` is refused.
- `phac_infobase_*`: 23 more Health Infobase files, read live on 2026-11-19, in
  three new topics and one existing one: `perinatal` (seven figures from Trends in
  perinatal health during the COVID-19 pandemic: live births, antenatal and
  postpartum admissions, length of stay, c-sections, inductions, hypertension and
  diabetes, infant outcomes), `injury` (cold-related deaths, hospitalizations and
  emergency visits per 1,000,000), `antimicrobial_resistance` (nine CARSS figures:
  MRSA and VRE bloodstream infections, CPE, C. difficile, E. coli and K. pneumoniae
  urine isolates, gonorrhoea, drug-resistant TB, S. pneumoniae) and `health_status`
  (four AWCBC files on PTSD lost time claims). The catalogue now lists 78 files,
  all under the Open Government Licence - Canada.
- `socrata_*`: the U.S. Bureau of Transportation Statistics
  (`portal="bts"`, data.bts.gov, 153 datasets, public domain), a United States
  source kept for cross-border comparison: Border Crossing Entry Data
  (`keg4-3bc2`) counts entries into the United States at the land border by
  port, month and measure since 1996. TransBorder Freight Data (`kijm-95mr`) is
  a page, not a table, and cannot be queried. `socrata_list_portals` now
  returns a `note` for a portal that has one, and every `socrata_*` result for
  `bts` (search, dataset, rows, categories, tags) carries a caveat in
  `provenance.caveats` saying it is a United States source whose border counts
  are entries into the United States only, never crossings into Canada.
- `arcgis_hub_*`: Prince Edward County, Ontario
  (`portal="prince_edward_county"`, open-data-pec.hub.arcgis.com, 5 feature
  layers: voting wards, urban boundary, zoning, parcels), under the Open
  Government Licence - The Corporation of the County of Prince Edward 1.0. It
  is not Prince Edward Island (`portal="pe"`).
- `ab_opendata_get_budget_table`: the Alberta budget's fiscal plan tables (Treasury
  Board and Finance), Budget 2017 to Budget 2026 (#266). With no arguments it lists the
  budget's workbooks (economic outlook, revenue, expense, capital plan, tax plan,
  other); a `part` lists its sheets; a `table` (sheet name or title words) is read as
  labelled rows with figures by column ("2026-27 Estimate", "2025-26 Forecast"). The
  Key Energy and Economic Assumptions, the outlook's chart data and the private
  forecasters' benchmarks are in the economic outlook workbook (the outlook itself is a
  PDF). Hidden rows, columns and sheets are left out, as the published page shows them:
  the workbooks keep hidden "#REF!" columns and stale working columns. Open Government
  Licence - Alberta.
- `mb_stats_` (Manitoba Bureau of Statistics, #266): `mb_stats_list_indicators` (the
  Bureau's headline indicators with latest value and change), `mb_stats_list_files`
  (its catalogue of about 150 Excel data tables, PDF bulletins and reports, and links
  to Statistics Canada tables) and `mb_stats_read_file` (one sheet of an Excel table as
  published, with a guessed header row). OpenMB Information and Data Use Licence.
- `on_finance_` (Ontario Ministry of Finance, #266): `on_finance_get_population_projection`
  (projections to 2051 for Ontario in three scenarios, its 6 regions, 49 census
  divisions, 34 public health units and 9 MCCSS regions, by gender and broad, five-year
  or single-year age groups; the fall interim update or the annual release) and
  `on_finance_get_projection_components` (births, deaths, immigration, emigration,
  non-permanent residents, interprovincial migration). Read from the ministry's
  workbooks on data.ontario.ca; Open Government Licence - Ontario.
- `on_finance_get_page_tables`: the tables of two Ontario Ministry of Finance web pages,
  the Ontario Economic Accounts (quarterly real and nominal GDP growth, GDP by
  expenditure, income and industry, implicit price indexes, external factors, release
  calendar) and the Ontario Fact Sheet (population, labour market, economy and trade),
  English or French page. Cells come as published, beside the same cells read as
  numbers. Crown copyright: reproduction for non-commercial purposes, with credit and
  unchanged; each result is marked `commercial_use: not_allowed`.
- `sk_stats_` (Saskatchewan Bureau of Statistics, #266): `sk_stats_list_files` (the
  Excel tables and PDF reports of the Bureau's eight products in the Publications
  Centre: Provincial Economic Accounts, Economic Review, Monthly Statistical Review,
  labour force, CPI, demography, census, fact sheets) and `sk_stats_read_file` (one
  sheet of an Excel table as published, .xlsx or .xls, with a guessed header row).
  Crown copyright: reproduction for non-commercial purposes; each result is marked
  `commercial_use: not_allowed`.
- `wds_query_series` checks what a query does with the numbers. Measured on the
  data the query reads (a diagnostic built from its own WHERE and GROUP BY), it
  refuses, with the reason and the groups affected, a query that sums or
  averages values in different units or scales, mixes seasonally adjusted with
  unadjusted or trend-cycle values, sums a total with its own parts (Canada with
  the provinces, read from the table's member hierarchy), or compares a text
  column with a value no row holds ("did you mean 'Alberta'?"). A new `warnings`
  list says what is easy to misread: nulls skipped by the aggregate, E or F
  values, an unweighted average of several places' rates, a sum of rates, values
  in thousands. `obs` gains two columns, `adjustment` ('seasonally adjusted',
  'unadjusted', 'trend-cycle') and `quality` ('E', 'F', 'x').
- `wds_query_table`: one read-only SQL query over a whole StatCan table, or a slice
  of it (`members`, `start_period`, `end_period`), for questions across more
  series than `wds_query_series` holds. The server reads the table's full-table
  CSV as it downloads (tables up to 200 MB zipped; nothing written to disk),
  keeps the rows asked for (at most 300,000) and runs the query with DuckDB over
  `obs`: the `wds_query_series` columns plus one per dimension. It runs the same
  checks as `wds_query_series` (a misspelled member is refused before the
  download). Where StatCan answers the file with its captcha, the slice is
  rebuilt from WDS by coordinate, with the same rows (checked live on
  2026-11-20). The LFS table (1.2 GB of CSV) took about 16 s at a 158 MB peak.
  Off where `MAPLE_QUERY_SERIES` is off, like `wds_query_series`.
- `/stats` → `rate_limit` shows whether the per-client rate limit tells callers apart
  behind a proxy: the shape of `X-Forwarded-For` on MCP requests (how many entries,
  and whether the last is a private address) and the most callers the limit held at
  once. Never an address. On Azure the live check still met 18 refusals at 75 requests
  a minute with `MAPLE_TRUST_PROXY_HEADERS` on (2026-11-22), a sign that the last
  entry is an internal hop all callers share.
- `reproduce_code`: `language="sas"` writes a SAS program (Base SAS 9.4M5 or later) that fetches the same data with `PROC HTTP`, reads it as text, applies the tool's filters and sort, and runs the standard cleaning (snake_case names of at most 32 characters, trimmed text, numbers stored as text converted, codes and leading-zero columns kept as text). The prepared table is `work.maple_data`. SAS reads delimited text, ZIP archives and Excel workbooks; for JSON, SDMX, HTML and feed sources, and for sources whose steps run in Python, the result carries no SAS script and a note says why. `language="all"` now includes SAS where it applies, and `summary=True` leaves it out, as it does for Stata and Julia. Verified against Base SAS 9.4 (TS1M8) on Windows and SAS/ACCESS Interface to PC Files (`dbms=xlsx`).
- Research-council awards (`research_awards_*`, 3 tools): the yearly open-data files of
  NSERC (fiscal years from 1991), SSHRC (from 1998) and CIHR (from 2000), under the Open
  Government Licence - Canada. `research_awards_search` finds who was paid and for what by
  words of the project title or keywords, recipient, institution, province, program,
  research area and amount, with co-applicants, partner organizations and project
  summaries on request; `research_awards_summarize` totals the amounts paid and counts
  distinct awards by council, institution, province, program, research area or fiscal
  year; `research_awards_list_files` lists the files, their years, sizes and dates. Every
  amount is the payment made in one fiscal year (April to March, nominal dollars), an
  instalment of a multi-year award and never its total, and an award paid in several
  years is counted once (SSHRC's files before 2020 carry only a key that can change from
  year to year, and the result says so). NSERC's yearly files (up to 57 MB) are read in 2 MB range
  requests, one request at a time per council server (parallel ranges made the servers
  refuse connections) and paced by a rate limit, into a local folder capped at 512 MB
  (`MAPLE_RESEARCH_AWARDS_CACHE_DIR`; each file at most 320 MB, least recently used
  files removed first); the download resumes from the last byte written after a dropped
  connection, bytes of two versions of a file are never joined (a changed file starts
  again from the first byte), and a read that cannot finish raises an error naming the
  file instead of returning part of it. Several server processes may share the folder:
  operating-system file locks keep to one request in flight per council server and one
  writer per file. The largest NSERC years take about 170 s, past one call's 75 s budget
  (about three calls from a cold folder, two such years about five): the call says how
  far it got and how many more it needs, the bytes stay on disk, and repeating the call
  continues from there. A call reads at most six council-year files, six companion files
  with `include_team`, and the rows of about 160 MB of parsed files as the cache counts
  them (two of the largest NSERC years), reckoned from the sizes the files declare.
- `ecb_get_series` and `ecb_get_indicator`: each row now carries `status`, the
  ECB's observation status code as it sends it (`A` is a normal value; other
  codes mark estimated, forecast or provisional values), so a provisional or
  estimated figure no longer looks final. The field is empty when the ECB sends
  none; no existing field changed.
- `eurostat_query_dataset` and `oecd_query_dataset`: one read-only SQL query over a
  slice of a Eurostat or OECD dataset (codes per dimension and the periods; up to 20,000
  series and 150,000 observations), the same shape as `wds_query_table`. The slice loads
  as `obs` (series, period, value, unit, scale, frequency, geography, adjustment, status,
  quality, and each dimension's code and label) and runs in the same DuckDB sandbox. The
  query is refused before it runs when it mixes units, scales or seasonal adjustments,
  sums a total with its own parts, or compares a column with a value no row holds. The
  parts come from the OECD's codelists (areas, ISIC, COICOP, sectors, transactions) and,
  where a source publishes none (all of Eurostat), from the codes themselves: totals,
  age bands, NACE/ISIC sections and ranges, NUTS regions, and the EU, euro-area, OECD and
  G7 aggregates. Behind the same `MAPLE_QUERY_SERIES` switch as the StatCan SQL tools.
  Nothing is cached. Checked live on 2026-11-20 against nama_10_gdp, une_rt_m,
  demo_r_pjangroup, DSD_LFS@DF_IALFS_INDIC and DSD_PRICES@DF_PRICES_ALL.
- Website: the home page's "See it in action" section shows the ChatGPT walkthrough video
  (https://youtu.be/ptH6GUGAp2Y, 3:18, narrated, with captions) next to the chat demo, in
  English and French. The page shows a local still; nothing loads from YouTube until a
  visitor presses play, and then the player comes from youtube-nocookie.com. The privacy
  page says so.
- `socrata_search_datasets`: each match gives `data_updated_at`, when its rows last changed
  (`updated_at` is the metadata date, which a portal migration can set for every dataset at
  once). When every match's rows are more than five years old, a caveat names the newest
  year and suggests a provincial or national source: on Edmonton's portal "rent" finds only
  2009-2016 tables (issue #265).
- Software citation metadata in `CITATION.cff`, included in source distributions,
  and instructions for citing the software version and its underlying datasets.
- `statcan_concepts_search` and `statcan_concepts_get_definition`: Statistics
  Canada's official definitions of its 424 standard variables, classifications
  and statistical units (tenure, core housing need, census family), with the
  derivation, the categories and their definitions, the approval status, the
  version history and a citation line, in English and French. They read
  www.statcan.gc.ca and the Integrated Metadata Base on www23, which still
  answer scripts while the catalogue and guides on www150 (`statcan_reference_*`)
  are behind StatCan's captcha.
- `docs_find_data_documentation`: for any tool, module or tool prefix, the
  tools that return that source's own definitions, methods, data dictionary and
  dataset record, the arguments fixed for the source, its `docs://` pages and
  what every result already carries (source, address, dates, licence, caveats,
  a script to re-run it). Routes are recorded for 30 modules; a source with
  none says so. A City of Toronto tool is sent to the City's dataset record
  and to StatCan's census definitions.
- `statcan_check_access` also checks the two hosts those definitions come
  from (16 services, up from 14).
- `/stats`: `last_7_days`, the past week's calls, failures by code, top failing tools
  and clients, counting callers only: the maintainer's internal, Maple Test and
  uptime-check calls are left out of the counts (`by_client` still lists them). The
  all-time totals mixed in failures from before error codes and calls from before
  client labels: on 2026-11-23 a third of failures were "uncoded" and two thirds of
  calls "untracked". `daily` gives the five top failing tools' calls and failures
  per day, to see whether a fix landed. The per-tool daily counts are saved to
  `MAPLE_USAGE_STATS_FILE` (`by_day_tool`, 35 days); older files load unchanged.
- `/stats`: `unknown_tool_closest`, calls to a tool name that does not exist, counted
  under the registered tool closest to it (or `no_close_match`). The name a caller
  sent is never kept.
- `/stats` gives `top_failing_tools`: the 20 tools with the most failed calls, most
  first, each with its calls, failures, error rate and failures by code (`not_found`,
  `invalid_input`, `upstream_unavailable`, `upstream_error`, `unknown_tool`, ...), so
  the questions MapleStats cannot answer show at a glance. It is computed from the
  counts `/stats` already keeps (`by_tool` and `by_error`), so `MAPLE_USAGE_STATS_FILE`
  keeps its format and older files load as before; failures counted before error codes
  were kept show as `uncoded`.
- `tc_cadors` module: Transport Canada's CADORS (Civil Aviation Daily Occurrence
  Reporting System) open files, about 409,000 aviation incidents and accidents since
  the 1990s. `tc_cadors_search_occurrences` filters by date, province, Transport
  Canada region, aerodrome (identifier or name), operator, aircraft make, model and
  registration, event type and category, newest first by date and UTC time (an
  occurrence with no date comes last either way); `tc_cadors_get_occurrence` returns
  one CADORS number with its aircraft, events and categories (an unknown number is
  answered after the occurrence file alone); `tc_cadors_count_occurrences` counts
  distinct CADORS numbers by year, month, province, region, aerodrome, event type or
  category. Two of the five files are 99 and 92 MB and none is in date order, so each
  is downloaded whole to the server's disk once per daily build (one file at a time,
  within the shared rate limit, resuming a dropped connection from the last byte under
  the file's ETag), converted to Parquet (about 20 MB for all five) and queried from
  there: nothing is held in the shared download cache, a warm query takes a fraction
  of a second, and a download that runs out of a call's time is resumed by the next
  call, the last complete build answering meanwhile with a note. No result is built from
  part of a file, and the files of one result are of one daily build (or, when the host
  left one file behind for hours, both dates are stated), each file's Last-Modified and
  URL listed in the result. Results carry
  Transport Canada's caveat that reports are preliminary and subject to change, the
  dates the file spans and the month from which recent counts are still filling in.
  The files hold no narrative, so there is no search of report text. A hosted
  deployment sets `MAPLE_TC_CADORS_CACHE_DIR` to a persistent volume, or each restart
  downloads the files again.
- New `transit_rt` module: real-time GTFS feeds of five more transit agencies in one tool
  family keyed by `system` (`calgary`, `grt`, `durham`, `halifax`, `kingston`).
  `transit_rt_list_systems` lists them with their feeds, time zone and licence;
  `transit_rt_get_vehicle_positions` gives live positions, by route;
  `transit_rt_get_stop_predictions` gives predicted times at a stop in the agency's own time
  zone, with delays where published and cancelled trips and skipped stops flagged;
  `transit_rt_get_service_alerts` gives detours and stop closures as plain text. Each result
  carries the agency's own licence. York Region Transit is not included: its real-time data are
  given after a form.
- `transit_rt_get_stop_predictions` drops stops already served (unless `include_past` is true)
  by the time of the call on the server's clock, not by the feed's own timestamp, so a feed
  that is minutes old does not list trips that have left as upcoming. A skipped stop, or a stop
  of a cancelled trip, has no time to compare: it goes once its trip's last timed stop has
  passed or, for a trip with no times, three hours after its scheduled start. When any stops are
  dropped, the result's `limits` give the count and the time used.
- A feed that cannot be read is refused as unavailable, never served as an empty answer: an
  empty body, a feed frozen since an earlier date (Grand River's old URLs), and a body that is
  not Protocol Buffers (a web page served with HTTP 200, a cut-off download, text that is not
  valid UTF-8) all raise `UpstreamUnavailable`.
- Grand River's bus and ION light rail come from two feeds. If one does not answer, the result
  holds what the other gives and its `limits` name the feed that is missing and why; the call
  fails only when both fail, and its error names both. A Calgary vehicle result, which also reads
  the trip updates feed for each vehicle's route, is as old, and as cached, as the older of the
  two feeds.
- A feed URL is followed through redirects only to the hosts listed for its agency, over https,
  checked on every hop (Calgary's downloads end on a signed storage URL). A redirect to any
  other host, or to another port, is refused with an `UpstreamError` that names the host.
- Every request to an agency's host, each redirect hop included, waits for its turn at one a
  second with no burst, as data.calgary.ca's robots.txt asks (a Calgary feed is three requests).
- An error from a feed that two calls were reading at once is given in each caller's own
  language.
- A feed that answers HTTP 200 with an empty or partial body is read again after 2 s and
  after 5 s before it counts as down: Grand River's feeds come back empty now and then,
  and Calgary's trip updates are served half-written for several seconds at a time.
- `ckan_datastore_aggregate`: group-by totals over a CKAN DataStore table on the
  server: `group_by` up to 5 columns, metrics `count` and `sum`/`avg`/`min`/`max`/`count`
  of a column (numbers stored as text included), and `where` conditions (`=`, `!=`,
  `>`, `>=`, `<`, `<=`, `in`, `not_in`, `contains`, `starts_with`, `is_null`,
  `not_null`). BC, Québec, NWT, Montréal and Niagara compute it with
  `datastore_search_sql` (the SELECT is returned); federal, Ontario, Toronto and Regina
  rows are paged through `datastore_search` at the existing 1,000 rows a request, with
  the `=` and `in` conditions applied by the portal, up to 100,000 rows and 60 seconds,
  past which nothing is returned rather than a partial total.
- `ckan_search_pdf`: finds a phrase in a PDF resource of any CKAN portal with file
  reading (Open Alberta's annual reports among them) and returns each passage's page,
  the matching lines with context and a link opened at that page. Matching ignores case,
  accents and line breaks; files up to the reader's 40 MB, at most 600 pages a call.
- Website: a Pulse page (`pulse.html`, French `fr/pulse.html`), a running read
  on the Canadian economy. Thirteen headline indicators (real and monthly GDP,
  employment, unemployment, CPI and its trim and median measures, wages, the
  policy rate, bond yields and the 2-10 spread, the dollar, housing starts,
  commodity prices), four questions on inflation, jobs, growth and the bond
  market, seven charts, and StatCan's next releases. Every figure is recorded
  through the server's own tools (`scripts/capture_cases.py pulse`), and the
  Website workflow re-records it before each build and twice each weekday.
- New `who` module: the World Health Organization's Global Health Observatory OData API
  (`ghoapi.azureedge.net`, no key; checked live 2026-11-29: 3,093 indicators, current and
  documented, no deprecation notice and no documented successor, since data.who.int
  publishes per-indicator CSV files and documents no API). `who_search_indicators` finds an
  indicator code by words (archived `_ARCHIVED` twins left out; words found in no name are
  ignored and reported); `who_get_indicator` returns one indicator's yearly values for
  Canada by default or any country, WHO region, World Bank income group or the world, by
  years or `most_recent`, with `sex` and `breakdown` filters, WHO's estimate bounds
  (`low` and `high`, never separate observations), the published text beside the number
  (`>98` keeps its sign), the span of years, data source and WHO's comment. WHO marks a
  projection only in a row's comment: such a row, or one dated after the current year, has
  `projection` true; `most_recent` counts observed years only unless `include_projections`
  is set, `latest_year` is the latest observed year and `projected_years` names the rest.
  `who_compare_countries` ranks Canada and a list or group of countries (G7, OECD, or the
  default peers: G7 plus Australia, the Netherlands, New Zealand, Norway, Sweden and
  Switzerland) in one reference year, naming the year of each value and the countries
  without one (or with only text, or only a projection), and lists the breakdowns to pick
  when an indicator has several. With no `year`, the reference year is the latest one in
  which Canada and 80% of the reporting countries have an observed value (when no year
  reaches 80%, the year with the most values, and the note says so; a note also says when it
  is more than five years old), and only observations are ranked: a projected peer value is
  listed beside the ranking, flagged. With a `year`, every value for it is ranked, each
  projection flagged `projection` and named in a note, and the peers are read for that year
  alone. Rank 1 is the highest value, or the lowest with `order="asc"`, and the result states
  the order. A row with no sex split beside rows split by sex is set aside for the
  both-sexes rows, with a note; a peer with only an unsplit total has that total stand in for
  both sexes, named in a note, and a breakdown value is found in whichever of WHO's three
  Dim slots it sits. Names that mean two places ("Korea", "America") are refused with the
  candidates listed. `who_list_dimensions` looks up the dimension types and
  values (age groups, wealth quintiles, causes) behind those filters; a query on a
  dimension's values matches labels and codes and ignores accents and case here, since WHO's
  own filter does not ("Türkiye" is not found by "turkiye"). Series are read in pages of 1,000 rows (the API
  refuses `$top` above 1000 and does not page otherwise); a request over 10,000 rows is
  refused, never cut. WHO publishes no French: labels and comments are English, and
  `lang="fr"` gives French notes, errors and terms. About a third of the indicators have no
  row for Canada, and `NotFound` names the indicator and place.
  The module ships under WHO's own data terms, not a Creative Commons licence: licensed for
  public health purposes only, not for commercial use, sale or transfer, minimal alteration,
  no WHO endorsement or emblem, attribution "WHO, title of dataset, year, date of access"
  with the countries that supplied the data, and WHO may modify or withdraw access at any
  time. They are in every result's `provenance.licence` (`commercial_use` is `not_allowed`),
  in a `Terms:` line of each tool's description, and a `citation` comes with the values.

### Changed

- Open Ottawa search defaults to datasets. Pass `include_all=true` to search
  the full catalogue, including Excel workbooks, maps, apps and pages.
- `arcgis_hub_query_file` parses a CSV table of 8 MiB or more once, in a low-priority child process, and keeps it as Parquet (`MAPLE_ARCGIS_FILE_CACHE_DIR`, capped by `MAPLE_ARCGIS_FILE_CACHE_MAX_MB`, default 500). Later pages, filters and counts are DuckDB queries on that copy and need no new download while the download is fresh. A page of Ottawa's 311 files now takes about half a second instead of 6 to 14 seconds. Results are unchanged.
- Brief results (the default `detail`) are smaller again: twelve live calls across
  StatCan vectors, SQL, table metadata, Eurostat and the Bank of Canada went from
  122,348 to 72,157 characters, with every value and citation still there. What
  every item of a list shares is stated once in `<list>_common` (a series' table,
  unit and period range, and its citation with a `v{vector_id}` slot when only
  the vector differs); `wds_query_series` rows come as one CSV block; the 23
  fitness-for-use notes come in a short form (`detail='full'` has them whole);
  one language of a bilingual pair is kept; and a CSV block leaves out empty
  columns, states a one-value column once (`same`), gives a label column that
  only spells out a code as a map (`labels`), and writes 1703.0 as 1703.
  Midnight times on `*_date` fields are dropped. Code that reads brief results
  should expand them with `shared.brief.expand_tables`, which undoes all of it.
- `cihi_workforce_list_tables`: `skipped[].reason` now says why a sheet is left out
  ("interactive: ...", "hidden: ...", "too large: ...") instead of a single word. Hidden sheets
  holding several working tables (the NPDB payments "Percent Change" sheet) and totals checks
  stay out.
- The discovery benchmark's committed record (`tests/discovery_benchmark/baseline.json`)
  is re-recorded on the merged code (502 tools): search MRR 0.783, R@1 0.68, R@5 0.92,
  French R@5 0.96; plan R@5 0.88. These figures are in-sample: the tool descriptions
  were reworded by measuring ranks on the same 129 questions, with no held-out set, so
  they likely overstate what new questions would show.
- `reproduce_code` writes scripts for `wds_get_full_table_download` again (it refused
  them since 2026-11-18). StatCan's full-table zips still answer scripts from most
  networks (cloud hosts and the hosted server, 2026-11-20), so the R, Python and Stata
  scripts download the zip and, only where StatCan answers it with its captcha, rebuild
  the same rows through WDS; Julia and Power Query read the zip alone. Checked live: the
  same final table by either route, in English and French.
- `wds_get_full_table_download`'s WDS rebuild script writes the edition asked for
  (`lang="fr"`: French names and headers, `;` between fields; it wrote the English
  edition before), and its `members` may name dimensions and members in French. Its
  notes no longer say that no script relies on `download_url`.
- Hosted server: 180 requests a minute per client (was 120) and 12 request slots
  (was 8); a request now waits up to 10 s for a slot before HTTP 503 (was 5 s).
  On 2026-12-04 slow tool calls held all 8 slots and the endpoint refused almost
  every request for over 20 minutes.
- `boc_get_observations` and `boc_get_group_observations` say how to read each FX* exchange rate
  against the Canadian dollar. FX{ccy}CAD is Canadian dollars per unit, so a lower value means a
  stronger dollar; FXCAD{ccy} is the reverse. For up to three series they also say which way
  the dollar moved between the first and last rows. In the Maple Test an answer read FXJPYCAD's
  fall as the dollar weakening.
- `wds_search_cubes`, `wds_get_all_cubes_list` and `wds_get_cube_metadata` say in their caveats
  that `release_time` is a table's latest release or revision, not when a reference period was
  first published, and that `statcan_daily_search_archive` gives a release's date.
- New fitness notes: job vacancies (report the seasonally adjusted 14-10-0432, not the unadjusted
  14-10-0371), and Labour Force Survey counts (14-10-0287 publishes them in thousands; do not apply
  an LFS rate to a 2021 Census count). The income note now names 11-10-0239's median member.
  A fitness rule can be marked `in_plans=False` to reach results but not plans; the LFS one is.
- Maple Test v4: N-13 moves from the test set to dev under the rotation rule, because it prompted
  the exchange-rate note. The test set has 20 questions until the replacements are written.
- Maple Test: first results on the hard held-out set (H-01 to H-25), run December 3 and 4
  with MapleStats hosted, Claude with web search, the model alone, CanData-MCP, mcp-canada,
  free ChatGPT and the Gemini app. MapleStats answered 88.0%, the other arms 4.0% to 60.0%.
  Report in `tests/maple_test/results_v4_hard.md`; benchmarks page and README updated.
- `scripts/smoke_test_modules.py --url <endpoint>` runs the same live steps against a
  hosted server, one session per call and spaced under its rate limit, so a deploy can
  be checked on its own network. The `reproduce_code` step for `sdmx_get_data` now
  expects no script and StatCan's refusal note; Excel Power Query is checked on a Bank
  of Canada series instead.
- `oecd_query_dataset` may use at most 15 of the server's 50 OECD data downloads an
  hour, so a burst of SQL queries cannot leave `oecd_get_data`,
  `oecd_compare_countries` and the planner without downloads for the rest of the hour.
  Past its share it says when to try again and points to `oecd_get_data`.
- `wds_query_table` keeps the slice it read in memory for 15 minutes, so a follow-up
  query on the same table, members and periods (another SQL) skips the download: about
  16 s for the Labour Force Survey table. The key is the table, its release time, the
  members and the periods, never the SQL, so a new release reads the table again; at
  most 300,000 rows are kept across slices, the oldest going first, and nothing is
  written to disk. A result read from memory says so in `provenance` (`cached` and
  `coverage`). Slices now hold each repeated member name, title and period once: a
  kept LFS slice of 150,552 rows held 46 MB, and its follow-up query took 6.6 s
  against 86 s for the first (2026-11-21, a slow day at StatCan).
- `reproduce_code` refuses the `petrinex_`, `tc_cadors_`, `gac_aid_` and
  `research_awards_` tools before running them: they answer from whole bulk files,
  and running them again to record their requests would download every file anew.
  The refusal points to the file links in the result's provenance.
- An unrecognized value for `MAPLE_REQUIRE_AUTH`, `MAPLE_QUERY_SERIES` or
  `MAPLE_PUMF_TABULATE` now stops the server at startup, naming the variable and the
  accepted values, instead of being read as off or on. The accepted values are `1`, `true`,
  `yes`, `on`, `0`, `false`, `no` and `off`, in any case; an unset or empty variable keeps
  the setting's default. `MAPLE_RATE_LIMIT_REQUESTS` stops the server the same way when it
  is negative or not a whole number (`0` still means no limit); a non-numeric value used to
  fall back to 120 with a warning.
- The tool-surface check (`scripts/check_tool_surface.py`, run by
  `tests/test_tool_surface.py`) now counts an output field that is no longer required as a
  breaking change, unless it gains a default (`cached: bool` to `cached: bool = False`),
  which is reported as "other". It also compares the fields of the models in a union
  (`A | B`), paired by their `$ref`, so a field removed from one of them is breaking, not
  "other".
- `polars` is in the `dev` dependency group, so the tests that run the Python scripts
  `reproduce_code` writes and compare them with the tools' output run instead of skipping;
  CI sets `MAPLE_REQUIRE_POLARS=1`, which fails a skip for want of it. The live-coverage test
  also scans the tools defined under an `if` (the five a setting switches on) and checks its
  list against `tool_catalogue.json`.
- StatCan breaker keys: the breaker key for `www12.statcan.gc.ca` is now
  `www12.statcan.gc.ca/census`, as `/stats` and `docs://status` show it, because every
  StatCan path group is keyed `host/group`. A whole-host outage now pauses each path group
  of that host separately, each after its own failures, and not the host as one.
- `search_tools` prefers tools for the place a query names. A tool for one city or
  province ranks lower (its score halved) when the query names other places, and a
  foreign publisher's tool (`fed_`, `ecb_`, `eurostat_`, `ons_`, `abs_`, `cdc_`) ranks
  lower unless the query names that publisher or its country, in English or French.
  A query about Canada as a whole scales one province's tools by 0.7, and a query
  that names no place by 0.9. Before, "Interest rates in Canada" and "USD to CAD
  exchange rate" put the US Federal Reserve above the Bank of Canada, and "Manitoba
  school divisions" put an Alberta tool first. The website's tool search ranks the
  same way. On the discovery benchmark, search MRR went from 0.661 on 0.7.0 to
  0.685 with this release's new sources, recall at 5 from 0.837 to 0.868; one
  query moved from rank 9 to 10.
- The tool catalogue shipped in the package (`tool_catalogue.json`) is 1.7 MB, down from
  3.6 MB: a schema definition that several tools share word for word, such as
  `Provenance`, is stored once and put back when the server loads the file. Every
  tool's name, description, parameters and output schema are unchanged, and
  `tools/list` returns the same bytes as before.
- The Maple Test's recorded answers and graded results are no longer files of the
  repository: the run files of v1 to v4, the LLM judge's cache, the v4 review queue,
  the relay logs (16.7 MB) and the four `results*.json` files (14.1 MB). They are two
  archives attached to the GitHub release `maple-test-archive-2026-11-28`, and
  `uv run python scripts/fetch_maple_test_archive.py` downloads them, checks each
  SHA-256 and unpacks them to the same paths. The answer keys, the re-grades and the
  reports (`results*.md`) stay in the repository, and no published figure changes. The
  results files are archived as they were produced, without their indentation: today's
  grader and keys do not rebuild any of them byte for byte, so they are the record of
  the published tables.
- Repository housekeeping with no effect on any tool: 123 test fixtures that only
  cleared caches the shared test setup already clears, and 21 constants, type names and
  helpers that nothing used, are removed.
- The server logs a warning with the tool name and the time for any tool call that takes 60 s or more, so a slow call can be traced from the Container Apps logs.
- The live check `docker.yml` runs against the hosted server after every deploy now
  makes one call per tool (`scripts/smoke_test_modules.py --quick`, 110 calls), not
  the full chain of 230 steps. The full chain ran about 35 times a week and made two
  thirds of the hosted server's calls, all of them also sent on to the publishers. A
  pass takes about 12 minutes instead of 20. The weekly live run (`smoke.yml`) still
  runs every step.
- The error for a StatCan catalogue or publication page behind the captcha now
  names `statcan_concepts_*` and `statcan_surveys_get_survey_metadata` as the
  routes that still give a definition or a method.
- `search_tools` finds StatCan's analysis catalogue and release calendar again: on the
  discovery benchmark the StatCan category's R@5 is back to 1.00 (0.92 before PR #330's
  description rules, 0.96 after them) and overall MRR goes from 0.783 to 0.796, with no
  other question moved. Under the description rules, `statcan_reference_search_analysis`
  carries the everyday words for its own content ("Statistics Canada", "analysing",
  "studies", "research"), `statcan_daily_get_release_calendar` the French ones ("prochaine
  publication", "prochain communiqué", "sera publié"), and `wds_get_data_from_vectors`
  "CPI inflation" (EN/FR), which puts it first for "latest CPI inflation Canada" in both
  search profiles (it was third, tied, in the statistics-only one).
- `yukon_stats_` and the Yukon portal of `ckan_` (`portal="yt"`): open.yukon.ca answers
  every request with a Cloudflare challenge since at least 2026-12-03. The error now
  says that the Government of Yukon put the portal behind the check, and names the
  StatCan tables with a Yukon member that still answer through `wds_` (17-10-0009-01
  population, 18-10-0004-01 CPI with Whitehorse, 14-10-0292-01 labour force by
  territory, 36-10-0402-01 GDP by industry).
- `search_tools` finds the right source more often: on the offline discovery
  benchmark (129 questions) the right tool is first for 64% of questions (54%
  before) and in the top five for 90% (84%), MRR 0.665 to 0.753, with the English
  and French discovery tests (456 more questions) all passing. Tool descriptions
  were reworded under four rules, each applied to every tool it covers: foreign
  sources (Fed, ECB, BIS, OECD, ILO, World Bank, IMF, ONS, ABS) stop naming
  Canadian agencies; the CKAN, Socrata and ArcGIS Hub portal lists stop repeating
  every place name their search tools carry; pointers to other tables name them by
  number; and the Bank of Canada and headline-indicator tools carry the everyday
  words for their own series (USD/CAD, dollar canadien, jobs, earnings, poverty
  rate). `tests/test_tool_descriptions.py` keeps the first two.
- The hosted server's per-caller rate limit is 120 requests a minute, set in the
  deploy workflow; the Azure app had 60 set by hand.
- `rdaas_get_concordance_maps` takes `code` (a source or target code, or the start of
  one), `query` (text in either description), `limit` (default 100, up to 1000) and
  `offset`, and returns `total_count` and `offset`. Without them it now returns the
  first 100 rows instead of the whole table: NOC 2016 V1.3 to NOC 2021 V1.0 alone was
  about 97,000 characters.

### Removed

- CanadaBuys is left out of the `ckan_` tools, as it already was of the server: files on
  canadabuys.canada.ca, achatscanada.canada.ca and their subdomains are never read (the
  federal portal's `*.canada.ca` rule had let `ckan_read_resource` download them, against
  the host's robots.txt), and the federal portal's six CanadaBuys datasets are left out of
  `ckan_search_datasets` and refused by `ckan_get_dataset`, `ckan_get_resource`,
  `ckan_get_dataset_documents`, `ckan_describe_resource` and `ckan_read_resource`. Federal
  contracts over $10,000 remain in `disclosure_search_contracts`.
- The `fred_` module (FRED, St. Louis Fed), added in 0.7.0: `fred_search_series`,
  `fred_get_series` and `fred_get_release_dates`, with the `FRED_API_KEY` setting
  and FRED's licence notice. It was written from FRED's documentation and never run
  against the live API, and it was offered only where the operator set
  `FRED_API_KEY`, so no hosted server listed it. Nothing replaces it; for US series
  use `fed_` (Federal Reserve Board) or `oecd_`.
- The `nrcan_nbac_` module (NRCan National Burned Area Composite), added in 0.1.0:
  `nrcan_nbac_query_fires`. NRCan took the `public:nbac` layer off the CWFIS
  GeoServer, so every call failed with "Feature type public:nbac unknown"; the
  composite is now published only as downloadable rasters and a summary workbook.
  For area burned by province and year use `nfd_query_table` (National Forestry
  Database table 3.2.1); for this season's fire perimeters use
  `cwfis_get_fire_perimeters`. `MAPLE_GIS=0` now hides 13 tools, not 14.
- Retire the Render backup of the chat demo. The Azure-hosted chat remains available at `https://chat.maplestats.danielstats.io`.

### Fixed

- Maple Test answer keys: the weekly drift check no longer fails when a cited value gets a
  new release date but keeps its value, and X-20 (an Express Entry round not yet held) no
  longer records the latest round, which moved every week or two. A revised value, or round
  460 being held, still fails the check. v2 and v4 rebuilt; no graded answer changed.
- `arcgis_hub_search_datasets` on `portal="coquitlam"` failed with NotFound: data.coquitlam.ca
  no longer serves the "dataset" search collection, only "all". Searches there now use "all".
  The site now lists document links to downloads and no feature service, so its rows cannot
  be queried; its portal note says so and points to the download links.
- `arcgis_hub_query_file` accepts stored downloads and uncompressed ZIP members
  up to 64 MiB, covering Ottawa's 2022 service request archive.
  CSV parsing keeps pipes in bilingual column names and reads the decoded table
  incrementally.
- Linked table reads reject incomplete downloads, invalid files and scans that cannot finish within the row cap, so a partial file cannot produce a full-file count.
- Two ArcGIS Hub file reads can run per server process at once. Linked downloads and ZIP members default to a 32 MiB cap. For a staging run of Ottawa's two larger 311 files, set `MAPLE_ARCGIS_LINKED_FILE_MAX_MIB=64` and run `scripts/smoke_test_arcgis_hub.py --ottawa-311`.
- The live check against the Azure server keeps under the per-caller rate limit the app
  had when it was measured, 60 requests a minute, not the default 120 (2026-11-22: the
  61st request in a minute got a 429; the value had been set by hand, and the deploy
  workflow now sets 120). One call every 2 s peaked at 60 to 66 requests a minute and
  met about 20 refusals a run, which its retries absorbed; one every 3.2 s stays at 56
  at most.
- The hosted server on Azure rate-limited every caller together: its per-client limit
  (120 requests a minute) keyed on the address the app's connections come from, which
  is Container Apps' ingress, not the caller. The Azure deploy now trusts the one
  `X-Forwarded-For` entry the ingress appends (`MAPLE_TRUST_PROXY_HEADERS=1`, one hop),
  so each caller has its own limit. On 2026-11-20 the deploy's live check met refusals
  on six steps (`ab_wildfire_get_fires`, `nrcan_energy_use_list_tables`,
  `feedback_draft_issue`, `docs_list_resources`, `rdaas_get_term_exclusion`,
  `rdaas_get_classification_indexes`); each passed when called again.
- The live check against a hosted server tells a refusal from a failure: it records
  each error response's HTTP status, waits as a 429's Retry-After asks (longer after a
  503 or an ingress error), tries three times, and names the statuses when a call still
  fails. Before, the retry came 2 s later and the status was lost.
- A live step that fails no longer leaves its tool's earlier result for the steps after
  it: in an earlier run the French CIHI search met a refusal and the next step checked
  the English search's result, one cause counted twice.
- The `sdmx_get_data` live step accepts the refusal in WDS's words: behind StatCan's
  captcha the tool answers from WDS, which refuses an unpublished series differently
  from SDMX.
- StatCan tools: when the vector, SDMX or CIMT endpoints on `www150.statcan.gc.ca` timed
  out, the circuit breaker paused the whole host, so The Daily, the indicators, table
  metadata and the file downloads failed too although StatCan was answering them. The
  breaker now keeps one state per path group on that host (WDS, SDMX, CIMT, The Daily,
  files, pages), so a slow group pauses only itself. `/stats` and `docs://status` list
  these as `www150.statcan.gc.ca/<group>`.
- The shared response cache now sizes large results correctly, so its byte budget
  (`MAPLE_CACHE_MAX_MB`) and the last-good copies' budget bind on them. It counts
  the fields of slotted objects (`@dataclass(slots=True)`), which used to count as
  their bare container (a year of research awards measured 88 bytes), and it sizes
  a list, tuple or set of more than 2,000 elements from a sample of 200 times its
  length, where it used to extrapolate from the first 50,000 objects it visited and
  under-count such a year about six times (5.7 MB for 32.5 MB).
- `cihi_workforce_*`: a workbook over the 30 MiB cap whose shared parts alone pass the cap
  now fails with the "too large" error a direct download over the cap gives, not an upstream
  error. A by-parts read counts the central directory it fetched (all of it, when the
  directory starts before the end of the file read first) against the cap, not a fixed
  256 KB. An archived workbook's `url` percent-encodes its path inside the archive, so a
  space or a "#" in it keeps the address whole.
- `cimt_`: since 2026-11-17 StatCan's Cloudflare check has blocked scripts from the CIMT
  code lists (`/n1/pub/71-607-x/`), while the trade service itself still answers. As a
  result `cimt_get_trade`, `cimt_get_top_partners` and `cimt_get_province_breakdown`
  failed outright. They now return the trade values with codes in place of the names
  that could not load, and the reply says which names are missing. Provinces are
  always named, from the SGC names. A partner given as `US` or as a numeric code
  still resolves. A partner given by name, and both search tools, now say what to
  use instead (`cbsa_tariff_search` for HS codes).
- `statcan_check_access` now also checks the CIMT code lists, so it reports this
  block.
- `cimt_`: while `/n1/pub/` is known to be challenged (within `path_health`'s 15
  minutes), a code list that is not already cached is not requested again. On
  2026-11-24, after repeated challenged requests from one address, StatCan challenged
  that address on all of www150, the Web Data Service included.
- `crea_get_hpi_links`: CREA named the November 2026 MLS® HPI file
  `MLS_HPI-Nov-2026.zip`, with hyphens where every earlier month had underscores, so
  the zip was reported as not found. Both separators are now tried.
- `search_tools` ranked the Federal Reserve and ECB indicator tools above the
  Bank of Canada's on Bank of Canada questions, because their descriptions said
  "compare with Canada" and "beside the Bank of Canada's policy rate". They now
  describe their own series; each result still names the Canadian series to
  set beside it. The offline discovery benchmark's search MRR, which had slid
  from 0.69 (2026-10-27) to 0.661 against a 0.66 floor, is back above the floor
  with one more tool in the index.
- Finance Canada: The Fiscal Monitor's tables read the September 2026 issue's headings
  ("Tax revenues", "Income taxes") as section labels instead of empty data rows. The issue
  now writes a heading as a label followed by blank cells, not one spanning cell.
- The WDS rebuild of a full table (`wds_get_full_table_download`'s script and
  `wds_query_table`'s fallback sizing) wrote the wrong REF_DATE for occasional tables
  (2,585 tables: a year, not a year and month), occasional daily ones (17-10-0009: the
  whole date) and periods with two ends (a fiscal year `1991/1992`, a span `1994/1998`),
  asked too few periods of biweekly and occasional daily tables, and failed on a
  year-only `start_period`. Checked byte for byte against StatCan's own files on
  2026-11-20 (17-10-0009, 13-10-0064, 35-10-0044, 37-10-0104, 13-10-0849 whole;
  18-10-0004 and 14-10-0287 slices; English and French), except StatCan's own
  `"units "` with a trailing space in 13-10-0064's English file.
- R scripts for a StatCan full table computed no scaled value (their comment said
  cansim added one, but R reads StatCan's CSV itself since 2026-11-18); they now add
  `value_normalized` (`valeur_normalisee` in French), like the other languages.
- `statcan_indicators_get_indicators` results now carry the fitness caveats of each
  indicator's source table. The caveat rules matched a table only when it was named in the
  call's arguments or in a result's `product_id`; the indicators feed names it as
  `source_table` (`"14100287"`), so an LFS headline such as Alberta's unemployment rate came
  back without the sampling-variability note. Found in the ChatGPT review recording on
  2026-11-30.
- The live check runs `senate_get_vote`'s wrong-session check again. Since
  2026-11-21 each step cleared its tool's earlier result before the call, including a
  step that must be refused and so stores nothing; the refusal of
  `senate_list_votes` for session 41-2 left the next step with no input, and it was
  skipped on every run. A step that must be refused now keeps the earlier result.
- A step that reads the result of a step blocked by Cloudflare on the GitHub runner
  is now skipped as that runner's block, like the blocked step itself, not counted as
  an outage. The Yukon Stats and PUMF file-list blocks used to end every live check
  as "skipped, not a pass" with a warning, hiding the runs where a source was
  really down.
- Maple Test runner: servers started by `run` no longer inherit the runner's own Python
  variables (`__PYVENV_LAUNCHER__`, `UV_*`), which made `uvx mcp-canada` fail with
  "SRE module mismatch".
- Maple Test answer keys: rebuilt v1 (M-10 average weekly earnings revised to 3.4%), v2
  (C-05 job vacancies, A-02 and X-20, the latest Express Entry round is now #456) and v4
  from them after StatCan's 2026-11-26 release, so the weekly answer-key check stops
  reporting drift. v3 had none. Runs graded against the older values are affected for
  those questions.
- `tests.maple_test.build_key_v4_test --check` failed with `KeyError: '2025-09'` once StatCan
  published October 2026 IPPI, because it read the latest 13 periods. Each read is now pinned to
  the periods the key was built on, so new releases no longer break it and revisions still show
  as drift.
- Maple Test v4 grading: 14 answers that gave Statistics Canada's revised September 2026 IPPI
  and August 2026 EI figures, published after the answer key was built, are graded correct.
- Maple Test grader: a comparison's call is checked on the JSON path too (it read only
  `answer_pattern`, not `answer_regex`); a refusal key can require its own reason
  (`absent_only`) and name the nearby figure given as the answer (`wrong`); a flag key can
  make the figure without its flag partial (`figure_alone`).
- Maple Test grader: a key's own `decline_pattern` now counts as no answer even when a
  neighbouring figure matches (C-14, X-15). An alternative answer can set its own
  `tolerances` and `exact` flag, so a rounded figure that also rounds another series no
  longer earns credit. M-15 recognizes more ways of flagging a mixed census and survey
  calculation.
- Maple Test grader: a figure question answered with at least half its figures in the JSON
  block and the rest declined there (`abstain: true`) is partial, not hallucinated (V-08,
  V-18). A declined comparison stays as it was. The v5 report's heading now names v5.
- Maple Test grader: an answer with no recorded duration (a browser-timed chat app) is left
  out of the seconds-per-answer mean instead of stopping the grading.
- Maple Test grader: a French decimal comma ("6,2 %", "1 234,5") is read as one number, not
  two. No saved answer of any version reads differently.
- `nl_opendata_search_datasets`: a page that is not the
  Newfoundland and Labrador portal's own (a maintenance or block page, served once to
  the hosted server on 2026-11-19) now reads as the source being unavailable, to retry
  shortly, instead of an upstream error. The portal's own page without its dataset
  list still reads as an upstream error, since that means its layout changed.
- `opendatasoft_vancouver_search_datasets` and
  `opendatasoft_vancouver_query_records`: a `query` with an apostrophe
  (`l'Île`, `children's`) was refused by the portal with an ODSQL syntax error,
  because the text went out in a single-quoted literal with the apostrophe
  doubled, which ODSQL does not accept. The text now goes in a double-quoted
  literal: an apostrophe is sent as it is, a double quote and a backslash are
  escaped with a backslash, and a line break becomes a space (the portal
  rejects all of them otherwise, and a trailing backslash could swallow the
  closing quote). Checked live on opendata.vancouver.ca.
- `phac_infobase_query`, `phac_infobase_describe_dataset`: a school or fiscal year written
  with a two-digit suffix was read as a month, so in `csads_trends` "2011-12" was dated
  December 2011 while "2012-13" was dated January 2012, and the order of the rows and the
  `start`/`end` filter disagreed from one year to the next. A date cell is now read as a
  period with a first and last day. "2012-13" and "2014-15" are the two calendar years they
  name, starting on 1 January of the first; "2011-12" is those two years in a date column
  named like a school or fiscal year (School Year, Fiscal Year, Année scolaire, Exercice)
  and stays December 2011 in any other column. "2017-2019", "2017 to 2019", "2017 à 2019",
  "2017–2019" (en or em dash) and "2023/24" are multi-year periods, starting on 1 January
  of the first year. `start` and `end` keep a row when its period starts inside the range
  (so `start="2018", end="2018"` does not return a "2017-2019" row), rows are ordered by the
  first day of their period (rows without a date first, ties in file order), and a bound
  typed `YYYY-MM` is still always a month. Digits are 0-9 only, so a cell written with
  full-width digits has no date, and a day-first date (30-08-2025) needs a year from 1800
  to 2100.
- `phac_infobase_query`, `phac_infobase_describe_dataset`: a dataset with two date columns
  (`health_of_people_in_canada`: `SingleYear_TimeFrame`, then `MultiYear_TimeFrame`) dated each
  row from the first column only, so a row holding just a multi-year value ("2017-2019") was
  dropped when `start` or `end` was given and sorted as the oldest otherwise. A row now takes
  the date of the first date column, in catalogue order, whose cell is not blank and reads as a
  date, so it is found when the first year of its period is in range. `date_start` and
  `date_end` follow the same row dates and are first days; their descriptions now say so.
- `reproduce_code`: the Python, R, Julia and Stata scripts for those two tools read dates by
  the same rules and keep the same rows as the tool, including school years, multi-year
  periods, the second date column and `start`/`end` bounds. The R and Julia scripts no longer
  read a day-first date with year 0000 as a date, and none of the four stops on a cell written
  with full-width digits.
- `statcan_pumf_tabulate` reads a separate fixed-width bootstrap weight file once per table, speeding up EICS and CSWC tabulations.
- `wds_query_table` reads a full-table file in one download when StatCan's file
  servers stop honouring range requests. After StatCan's outage of 2026-11-21 they
  answered five ranged requests in six with the whole file, and the tool failed with
  "reports no size, so it cannot be read by range". It now walks the zip in order and
  inflates only the data CSV, with the same size and time limits; a dropped download is
  reported as unavailable, to retry. Checked live: the CPI and LFS slices came back
  identical by either route (LFS: 17 s by range, 47 s in one pass).
- `scripts/smoke_test_statcan_wds.py` skips only the changed-series steps when StatCan
  answers them with HTTP 409 (overnight, and on days with no release); it used to stop
  there and leave every later step unchecked.
- `wds_get_full_table_download` raised a raw ValueError for a year-only
  `start_period` ("2025"), a form its description gives.
- `reproduce_code`'s R scripts run in a C locale (Docker images, some Linux servers):
  text with accents ("Québec", the French tables' `GÉO` column) is written with `\u`
  escapes, and an accented column is named as `.data[["GÉO"]]`. Before, R read the
  literal in the session's encoding, and a French table's filter failed with "object
  'G\303\211O' not found". Checked with R 4.3: the French CPI script gives the same table
  in a C and a UTF-8 locale.
- Tests that build PDF bookmarks call pypdf's `add_outline_item` with keyword
  arguments, which pypdf 7.2 requires.
- `calc_rank` and `calc_count_changes`: the unit no longer keeps StatCan's scale words
  while the values are in full units. Ranking Labour Force Survey employment answered
  `unit` "Persons in thousands" beside 4,600,000, which read as 4.6 billion; it now
  says "Persons", as `calc_ratio` already did. `calc_count_changes` gives `change_unit`
  the same way, and says in its formula, a note and the `threshold` description that
  the threshold is in that full unit (10 on a series published in thousands is 10
  persons). The scale words are dropped in the forms StatCan writes them ("Persons, in
  thousands", "Dollars, en milliers", "Jobs (thousands)", "Thousands of dollars",
  "Dollars x 1,000,000") and only when they name the multiplier that was applied: a unit
  whose words and multiplier disagree ("Dollars in millions" at 1,000) is left as
  published, and rates per 1,000 and index units are untouched.
- `calc_count_changes`: `threshold` now counts a move of exactly that size, as the tool's
  description and the returned formula always said ("at least"). Asking for moves of
  0.25 points or more on the policy rate (V39079) in 2024 counted the two 0.50-point
  cuts and left out the three 0.25-point ones; it now counts all five. A change of zero
  is still never counted, so the default `threshold` of 0 still means every change.
- `calc_ratio`, `calc_rank`, `calc_cagr` and `calc_count_changes`: a StatCan value marked
  "use with caution", "too unreliable to be published" or suppressed for
  confidentiality is no longer used with nothing in the result to say so. The value now
  carries StatCan's own words in a new optional `status` field (on `values_used`, and on
  each event of `calc_count_changes`), and a note, in English or French, names the places
  and periods concerned. A value is still ranked or divided as before, and a value
  StatCan does not publish stays unranked. Other statuses (not available, not
  applicable) are not flagged: such a value is a null, listed last in a ranking under the
  existing "not published, suppressed, or not yet released" note.
- `calc_rank`: when a table has no series for some members of the dimension (for example
  a province missing from a table), the note now names them, in English or French. They
  used to be left out of the ranking without a word.
- `feedback_draft_issue`: the draft no longer leaves secrets in the body and in the
  prefilled public GitHub link that it used to miss.
  - Quoted keys and values: JSON (`"token": "..."`), a Python dict, YAML and JSON inside
    a string, values with spaces or an escaped quote in them, and the `arguments`
    themselves (found by the name of the key, nested or not, even a short value or a
    number; whatever sits under a secret's name goes whole). All are removed and reported
    in `removed`.
  - Names are judged by their words, so `secret_key`, `aws_secret_access_key`,
    `private_key`, `Authorization`, `Cookie`, `session_id` and `X-Amz-Signature` are
    secrets while `max_tokens`, `password_hint`, `keyword` and `primary key` are not.
  - New shapes: `Authorization: Basic ...` and other schemes, cookie headers, private
    key blocks, `?key=` and `?sig=` in a link, `scheme://user:password@host` and
    `curl -u user:password`.
  - Text is scrubbed whole and clipped afterwards, so a secret cut by the length limit is
    removed whole, and a tool name is clipped to 200 characters before the title, the
    link and the duplicate search are built from it. The tool name is scrubbed in every
    link too: the fallback link of a long report and the duplicate search used the raw
    name.
  - Scrubbing takes time in proportion to the text: a 100,000-character tool name or
    report used to block for minutes.
  - Ordinary text is no longer mangled or reported as a removal ("the password: field is
    missing", "token: 2024-01", `token = "geography"`, `"token": null`): after a loose
    `name: value`, a plain lowercase word, a date, null, true or false is left alone.
    A value under a quoted key, in a link or in `NAME=value` is always removed.
- `tc_recalls_search`: the search lists a recall once per affected model and model year, so
  one recall appeared many times (Honda up to model year 2005: 50 entries held 5 recalls,
  one of them 20 times) while the note and `total_matched` called the entries recalls.
  The note now says "entries" (one per model and model year) and gives the number of
  distinct recalls on the page; new optional fields hold that number (`distinct_recalls`)
  and the number of distinct recalls over every matching entry (`distinct_recalls_total`,
  a lower bound when not every entry was read, as the note says). Recall numbers are
  compared without spaces or case, and a missing number is no recall. `total_matched` is
  described as a count of entries. The entries themselves are unchanged.
- `ised_spectrum_query_licences`: a full page no longer says the layer's own transfer
  limit was reached when the page is simply full. It now says more rows remain and gives
  the `offset` of the next page; only a page shorter than `limit` names the layer's
  transfer limit, as `arcgis_hub_query_feature_layer` already did.
- Python, R and Julia clients: `get_data` (`ms_get_data` in R) returned a one-row
  or malformed table for any result of six or more rows. The server's default,
  brief answer writes such a list as CSV text, and the clients read only lists
  of objects. Every data call through `call_tool` now sends `detail="full"`, so
  the rows arrive as objects and the whole provenance (query time and caveats)
  is kept. The raw call takes `detail` for the compact form
  (`call_tool(..., detail="brief")`, `ms_call_tool(..., detail = "brief")`).
  The frame has one column for every field the tool returns, including fields a
  brief result leaves out, such as `non_numeric` and a StatCan observation's
  status codes; a column that is null on every row is still a column, and a
  result with no observations comes back as series metadata rows, not an empty
  frame. The test recordings gain 12-row Bank of Canada and WDS results, each
  with its brief twin, so a client that stops asking for full detail now fails
  its tests.
- The same clients on a server older than 0.6.0 (2026-11-18), which rejects
  `detail` on `call_tool`: every data call failed. They now repeat the call once
  without `detail` (the older server answers in full), by the same test
  `search_tools` already used. The refusal must say the argument is unknown, so
  a tool's own error that only mentions "detail" is raised as it is, and
  `search_tools` shares that stricter test.
- The same clients left a note that the server states once for several series
  (`shared_notes`, with "shared_notes[i]" in each series) unresolved: a row's
  `context_notes` read "shared_notes[1]; shared_notes[0]" and `left_out` listed
  `shared_notes`. `get_data` now writes the text back wherever the reference
  stands and no longer reports `shared_notes` as left out; the raw result is as
  the server sent it.
- The same clients' raw call (`call_tool`, `ms_call_tool`) dropped a `detail`
  given for the server's own tools, so `call_tool("search_tools", query=...,
  detail="full")` sent none. It now goes inside that tool's arguments, where
  the tool reads it. `plan_query` takes none, and the server's error says so.
- Julia client: `left_out` listed the rows themselves (`"series"` and
  `"observations"` as `"[list]"`), unlike the Python and R clients, because
  JSON3's lazy views never compare identical. The list the rows came from is now
  told apart by its path.
- R client: the `stringr` requirement is now `stringr (>= 1.5.0)`, the version
  that has the `str_split_1()` the package uses.
- `cmhc_get_table_data`: a maintenance or expired-session page that HMIP
  answered with HTTP 200 was read as the table (columns such as `<body>`, the
  page's HTML as values) and kept for 6 hours, and a page with bytes the CSV's
  Windows-1252 encoding does not define raised an unexplained decoding error.
  Anything that is not the CSV export is now an upstream error and is not
  kept.
- `cmhc_get_table_options` and `cmhc_get_table_data`: one HTTP 200 page with no
  breakdown links made a category and geography fail for 24 hours ("No
  breakdown options found"), including every `cmhc_get_table_data` call that
  names its fields by label. It is now an upstream error and is not kept.
- `cmhc_dt_list_tables`: a maintenance or changed page for the rental-market or
  household-characteristics category was kept for 24 hours as "no tables" with
  no error. It is now an upstream error and is not kept (the survey landing
  category, which lists no tables of its own, still answers an empty list).
  `cmhc_dt_get_table` and `cmhc_dt_get_download_url`: a download-link answer
  that is not a link string was kept for 24 hours and reported as "no
  published file"; it is now an upstream error and is not kept.
- `bis_get_series` and `bis_compare_countries`: an HTML page or an empty body
  sent with HTTP 200 raised "unexpected SDMX-CSV columns" for 6 hours, or was
  reported as "no values" (an outage read as no data). Both are now upstream
  errors and are not kept; a well-formed answer with a header and no rows is
  still "no values".
- `ecb_search_series` and `ecb_get_series`: an HTML page sent with HTTP 200 was
  read as rows with an empty series key, so a search listed empty-key series
  for 24 hours and a data call said "no values" for 2 hours. It is now an
  upstream error and is not kept.
- `ecb_describe_dataset`: `code_query` only searched the first 300 codes of a
  dimension, so a valid code further down a longer list found nothing. It now
  searches the codes and lists at most 300 matches; `truncated` says whether a
  match may have been left out. A dimension of more than 20,000 codes is
  searched only in its first 20,000, and the result's limits say so.
- `bis_get_series`, `bis_compare_countries`, `ecb_get_series` and
  `ecb_search_series`: a valid answer that began with a blank line was reported
  as "no values" (BIS) or refused as not CSV data (ECB). Leading blank lines are
  now ignored.
- `worldbank_get_canada_series`: a value of "NaN" or "inf" (or a value that is
  not a number) became a real observation, could be Canada's latest value, and
  distorted the rank. These are now treated as no value.
- `dfo_iwls_get_water_levels`: with only `end` given, the window is now the 24 hours up to
  it; a past `end` used to be refused ("end must be after start") because `start` fell back
  to now. With neither bound, the observed series "wlo" now covers the last 24 hours (up to
  the last 10-minute mark, so repeated calls share one cached answer), not now to +24 hours,
  a window with no points and no note; every other series ("wlp", "wlp-hilo", forecasts)
  keeps now to +24 hours.
- `dfo_iwls_search_stations`: the name match ignores accents ("pointe-au-pere" finds
  "Pointe-au-Père"), and a code without its leading zeros ("7120") finds the station
  ("07120"), as `dfo_iwls_get_station` already did.
- `cra_digital_economy_registry_search`: a business number typed with spaces or dashes
  ("751950577 RT9999", "751950577-RT-9999") now matches the registry's compact form instead
  of reporting no match, and names match without regard to accents ("societe" finds
  "Société"). The registry page is also checked before it is cached: an error or
  maintenance page answered with HTTP 200 is an upstream error and is no longer replayed
  for six hours.
- `nrcan_energy_use_list_products`, `nrcan_energy_use_list_tables` and
  `nrcan_energy_use_get_table`: a maintenance or error page answered with HTTP 200 is no
  longer cached for 24 hours (tables) or 7 days (menus). A page without the site's own
  markers is now reported as the site being unavailable, not as a missing table or a survey
  with no tables, and the next call asks the site again. A normal page of the site with no
  table or no table links is still "not found", as before.
  `nrcan_energy_use_list_products` leaves the comprehensive menus out with its usual note
  while the site is down.
- `cra_tax_stats_get_t1_table`, `cra_tax_stats_get_t1_series`, `cra_tax_stats_get_fsa_table`
  and `cra_tax_stats_get_fsa_series`: a web page answered in place of a CSV file is an
  upstream error, in French too with `lang="fr"`, and is no longer kept in the file cache for
  24 hours. The series tools no longer take it for a missing year (it showed as "no matching
  row in" that year).
- `bc_stats_read_file`: a web page, or any body that is not an Excel archive, answered in
  place of the workbook is an upstream error, not "not found", and is no longer cached for
  six hours under the file's address. A bad page that another reader of the same file
  (`ckan_read_resource`) stored is refused as well.
- `dfo_landings_get_landings`: `include_totals=False` now also leaves out the region sums
  (the Atlantic total and Canada for sea fisheries, the Canada columns for freshwater), so
  adding up the rows returned no longer counts the provinces three times. `is_total` is
  true for those rows, and the result says how many total rows were left out. To read the
  Canada rows themselves, leave `include_totals` on.
- `cra_charities_*`: the search for the yearly "List of charities" packages asks for the
  newest first and reads up to five pages of results, so the newest list is found even when
  it would be ranked past the first 100; and two lists of the same year no longer raise a
  `TypeError` when the fallback note is built.
- `nrcan_geo_search_names`: when the service returns as many places as `limit` asked for
  (it sends no total), the result now says more may exist and how to narrow the search or
  raise `limit` (only to narrow it when `limit` is already the largest allowed).
- `eccc_datamart_search`: a sub-folder listing that timed out or could not be reached
  failed the whole search; it is now listed in `skipped_folders`, as a listing the
  catalogue refuses already was. An index built while a folder could not be read is used
  for five minutes and then built again, so a folder that recovers comes back into search
  soon instead of staying out for a day (a folder the catalogue says does not exist stays
  out for the day, as before). The search still fails when the catalogue's root listing,
  or every sub-folder listing, cannot be read, with one error about the catalogue's
  folders rather than the wording of the first folder that failed.
- `eccc_datamart_browse` and `eccc_datamart_describe_file`: a timeout while reading the
  parent folder, which only supplies the folder's display title, failed the call. The
  title is now left empty and the listing or file description is returned.
- `bc_env_get_snow_readings`: a `start` before the current season read only the archive,
  so a period running past 1 October (for example 15 September to 20 November) stopped at
  the season rollover with no note. The archive and the current-season file are now both
  read and merged, a row present in both is listed once with the current file's value, and
  a note says so; `file` and the provenance URL name both files when the period reaches
  the current season, and only the archive when `end` is before it. The count of cells
  that held text only includes readings in the result. When the current-season file holds
  only its header (right after 1 October), every requested start date is read from the
  archive instead of returning no readings, and a note says the current season has no rows
  yet. A station that only one of the two files lists no longer fails the call, unless the
  period lies in a file that lacks it, which is `NotFound` as before.
- `drivebc_search_events` and `drivebc_summarize_events`: a road number with a letter
  suffix was matched as text, so `road="Highway 7B"` also returned Highway 97B and `1A`
  also returned Highway 11A. A number with its suffix is now matched as a whole word of
  the road name, so `97C` still finds "Highway 97C (Okanagan Connector)" and `1` does not
  match 16 or 1A. Road names such as `Coquihalla` are still searched as text.
- `eccc_search_collections`: a query typed without accents (`meteo`, `qualite de l'air`)
  missed the accented French titles and keywords ("météo", "qualité"). Accents and case
  are now ignored on both sides of the comparison.
- `eccc_query_items`: a collection whose features carry a numeric `id` failed with a raw
  validation error. The id is now returned as text.
- `eccc_coverages_describe` and `eccc_coverages_get_data`: an empty answer (HTTP 204 or no
  body) to a collection's description or variable schema was kept as empty metadata for
  24 hours, leaving the collection with no variables and making `eccc_coverages_get_data`
  report "no data at point". It is now an upstream error and is not kept, so the next call
  reads the metadata again.
- `eccc_coverages_search`: a collection whose metadata cannot be read is skipped and named
  in the result's coverage note, so one failing collection no longer fails every search;
  the search fails only when none of the collections can be read.
- `elections_results_get_table`: the `province` filter looked for the text inside the
  bilingual province name, so "AB" returned Newfoundland and Labrador, "ON" returned
  Ontario and Yukon, "NT" returned Ontario, and "NL" and "YT" returned an empty
  success. It now takes a province code (AB, ON, NL), an SGC code (48, 35) or the
  English or French name, as `elections_results_get_historical` already did.
- `elections_results_get_table`: on the `candidates` and `district_results` tables
  the `party` filter searched the candidate's name together with the party, so
  "Green" also returned candidates surnamed Green, Greene or Greenwood. It now reads
  the party part of the cell. A party with a single candidate in the whole table
  cannot be told apart from that candidate's name, so for it the filter still
  searches the whole cell.
- `elections_provincial_get_results`, `elections_provincial_get_voting_areas`: the
  `party` filter found one party code inside another, so "SP" also returned the
  Saskatchewan Progress Party ("SPP"), "PC" also returned Manitoba's "CPC-M", and
  Manitoba's "lib" (the Liberals' code) also returned the Libertarian Party, whose
  name contains it. Text that is the code of any party in the election now names only
  the parties with that code (Quebec's dotted codes still match one abbreviation at a
  time: "CAQ" for "C.A.Q.-E.F.L."); any other text is still a piece of a party's name.
  A plain code with a hyphen is no longer split, so "M" and "CPC" no longer find
  "CPC-M" (use "CPC-M" or "communist").
- `elections_provincial_get_results`: in the Saskatchewan 2011 workbook two candidates
  with one party code in the same constituency (two independents, say) were merged
  into one row carrying both candidates' votes and one of the names. Each candidate
  now keeps their own votes.
- `gc_infobase_query`, `gc_infobase_list_files`: `organization` and `query` now ignore
  accents, so "Sante Canada" finds "Santé Canada" instead of answering with no
  matching rows.
- `recalls_search`: an English plural was cut to a stem its singular does not share
  ("batteries" to "batterie", "candies" to "candie", "boxes" to "boxe"), so the plural
  missed notices that say "battery", "candy" or "box". The singular and the plural
  now find each other for -ies and -y words and for -es plurals of -ss, -x, -sh, -zz,
  -tch, -nch, -rch, -o and "lens" words ("boxes", "glasses", "watches", "tomatoes",
  "lenses"). Singulars in -se and -che ("nurses", "houses", "aches") are not cut
  further, so they do not find "nursing", "household" or "spinach".
- `elections_financial_returns_search_candidates`: an entry of the portal's candidate
  list that is not written "Last, First / Party / Electoral District" was left out
  with no word of it, though `total_found` still counted it. The result's
  `provenance.coverage` now gives how many were left out and the first three, with
  their client ids and their text (each cut to about 100 characters), and `elections_financial_returns_get_financial_return_part` no
  longer answers "did not run in election" for such a client id.
- `imf_get_data`: when an answer had more observations than the row cap, the cut also
  shortened the copy kept for repeat calls, so the same question asked again within the cache
  time came back with the shorter history and without the "only the last N of each series are
  returned" note. The cut is now made on a copy, so every call says what was cut. An
  observation the IMF sends as `NaN` or infinite is no longer read as the latest value of its
  series; it is left out like any observation without a number.
- `pbo_get_publication`: a table whose variables share a label (the same fiscal year under two
  scenarios) no longer loses a column. The later one is named "2025-26 (2)" and so on, in
  `columns` and in each row, so its values no longer overwrite the first one's. An HTML table's
  `cells` now repeat a header across the columns of a colspan and down the rows of a rowspan,
  so each header sits over its data, and a cell held by a rowspan keeps its column when a later
  row ends before it. A span is capped (a colspan at 1000 columns, a rowspan at the rows the
  table has left), so a broken table cannot grow into millions of cells.
- `pbo_search_information_requests`: with `lang="fr"`, the count by department used only the
  French acronym, so departments without one were counted as "unknown" while the requests
  listed the English acronym. The count now uses the same acronym as the requests.
- `abs_get_data`, `abs_get_indicator`, `oecd_get_data`, `oecd_compare_countries`: an HTTP 200
  answer that is not SDMX-CSV (an outage page, an empty body) is now an upstream error and is
  not cached; it used to be kept and replayed for 6 hours (ABS) or 12 hours (OECD), which for
  the OECD also hid the next try from its hourly download budget. An answer with a header and
  no rows is still "no values".
- `abs_get_indicator`, `oecd_compare_countries`: each observation now carries its `status`
  (for example an estimate), as the rows of `abs_get_data` and `oecd_get_data` do; the
  indicator and comparison dropped it, so an estimated value looked like any other. The new
  `status` field is optional and null when the source gives none.
- `ised_ip_horizons_list_files`, `ised_ip_horizons_get_dictionary`, `ised_ip_horizons_get_patent`
  and `ised_ip_horizons_search_patents`: `lang="fr"` now returns the French provenance
  (freshness, limits, coverage and the `/data/fr/` dataset page) and French errors. The tools
  dropped `lang` before calling the client, so a French call got English text although the
  client had the French wording.
- `ircc_monthly_query`: with `period="year"` or `"quarter"` the result now says when a
  period is the sum of only part of its months (for example the latest year, or a first year
  that starts in October), naming the period and the months covered, so the latest period no
  longer looks like a sharp drop next to full ones. The sums are unchanged. Month cells written
  as full English or French names, and quarters written as "Q1 2024" or "T1", are now read.
  Rows whose month, quarter or year still cannot be read are counted in the note instead of
  being pooled into one `period: null` row without a word. When `limit` cuts through the
  earliest period of a chronological result, the note says how many of its rows are shown.
- `ircc_processing_get_time`: a time written "About 1,234 days" is now 1,234 days and not 234,
  and decimals ("1.5 years", "1,5 an") are read. A compound time such as "1 year 6 months" is
  summed (18 months) instead of read as "6 months", so the longest-first sort by country is
  right. A range such as "3 to 6 months" still gives its upper bound, and "10 business days"
  and "10 working days" are read like "10 jours ouvrables".
- `cer_query_file`: `start` and `end` compare at the precision of each row's date, so a file
  whose only date column is a year keeps its 2024 rows for `start="2024-06"`, and a month row
  is kept when its month overlaps a day bound. Quarters ("2024-Q1", "Q1 2024") and
  month/day/year dates that can be read in only one order ("01/31/2024") are now read. Rows
  whose date still cannot be read are no longer dropped or sorted as the oldest without a
  word: `provenance.limits` says how many there are.
- `ircc_list_express_entry_rounds`, `ircc_get_express_entry_round` and
  `ircc_get_latest_express_entry_round`: a feed that answers `{"rounds": []}` (an outage stub)
  is now an upstream error and is not cached for six hours; it used to be returned as zero
  rounds. `ised_cipo_search_trademarks`: a 200 answer without `docs` is no longer cached for
  an hour, so the next call asks CIPO again.
- `jobbank_*` tools: a wages release whose resource `name` does not match "<year> Wages" but
  whose English `name_translated` does is now found, instead of being skipped in favour of the
  older pinned release.
- `ircc_backlog_get_percentages`: the `since`, `until` and `program` argument errors are now
  in French when `lang="fr"`.
- `isq_get_table`: a zero-padded code such as the "Code" column of table 4948 ("01") now comes
  back as text, not as the number 1. A label or code column holding any zero-padded value
  stays text in every row, so "09" and "10" no longer arrive as a string and a number; a
  value column always parses numbers.
  `isq_get_table` also refuses an empty answer or a web page from ISQ's data engine with an
  upstream error, instead of returning a table of zero rows or one row per line of the page,
  and none of these answers is kept for six hours.
- `isq_search_tables`: a plural query word now finds a singular table name and the reverse
  ("revenus disponibles" finds "revenu disponible ...", "niveau de vie" finds "niveaux de
  vie ..."), including the French words ending in "-us", "-is" and "-eau" that the shared
  search does not fold. The plural matching is limited on purpose: a final "x" counts as a
  plural only after "eu", "au" or "ou", so "inde" still does not find "index" (nor "pri"
  "prix"); a query word is still matched as a whole word of the table's name.
- `statcan_geo_query_layer` and `statcan_geo_query_spatial_layer`: a query that filled its page
  now reports `exceeded_transfer_limit` as true and says to page with `result_offset`. The
  server sends that flag under a top-level `properties` object in GeoJSON answers, where it was
  not read, so every result looked like the last page. With `lang="fr"`, the error for an
  unknown service or layer is now in French; it came back in English.
- `nl_stats_read_file`, `on_finance_get_population_projection` and
  `on_finance_get_projection_components`: a workbook whose sheet declares its size as just A1
  is read in full, not as a single row, and one with an inflated declared size no longer runs
  into the parse time limit.
- `nwt_stats_list_files` and `nwt_stats_search_files`: a maintenance or error page served with
  HTTP 200 in place of a topic page is now an upstream error, no longer an empty topic
  ("0 files") kept for six hours; `nwt_stats_search_files` names such a topic in its note of
  pages that did not answer.
- `mb_stats_read_file`, `mb_stats_list_files`, `mb_stats_list_indicators`, `sk_stats_read_file`
  and `nwt_stats_read_file`: a web page served in place of a file or a CSV is no longer kept in
  the cache before it is rejected, so the tools work again as soon as the source recovers
  instead of failing until the cache expires. For the Manitoba tools that error is now an
  upstream error, no longer "not found", which wrongly suggested the file did not exist.
- `statcan_lode_*`: a StatCan page that was not the LODE page (HTTP 406 or 409, which the
  shared client hands back instead of raising, or a maintenance or empty page sent with a
  200) was kept for a day. Every `statcan_lode_list_files` and `statcan_lode_query` call then
  said "No ZIP downloads found ... StatCan may have moved them", and
  `statcan_lode_list_databases` listed every database with no releases. Such a page is now an
  upstream error and is not kept, so the next call reads the page again.
- `statcan_lode_preview_member` and `statcan_lode_describe`: records whose number of fields
  differs from the header were passed over without a word, so a `match` lookup could say "No
  row matched" while records had never been compared. The result's notes now say how many
  records were skipped.
- `statcan_lode_query` and `statcan_lode_describe`: the unpacked copy of a ZIP was kept under
  its URL and member name alone, so a release published under the same link was never read
  once the first had been cached. The copy is now named for the archive's size and the
  member's as well, which the call reads anyway, so a rebuilt file is downloaded again.
- `statcan_reference_*` on PDF editions: a compound cut at the end of a line, "self-" over
  "employed" or "non-" over "farm", lost its hyphen ("selfemployed", "nonfarm"), so a search
  for "self-employed" missed the paragraph. The hyphen is kept when the document hyphenates
  the same pair elsewhere, or after "self-" and "non-" before a word the document also uses on
  its own; a word the typesetter split ("statis-" over "tics") is joined as before.
- Website, home page: the French demo had no French spacing (its text is JSON in a script, which
  the typography pass skips). It now spaces `?`, `:`, `%`, `$` and « » as the rest of the French
  site does, names the Parliamentary Budget Officer's outlook month in French (it read "June
  2026"), and marks the English Express Entry draw name as English. The budget question names
  its fiscal year, taken from the day the call was recorded, instead of a year typed into the
  build, which would have stopped it once the capture aged.
- Website, home page: the provinces-and-cities ring listed "Transit schedules" twelve times,
  "BC Transit real-time", "Data Kingston", "Nanaimo GIS" and five conservation authorities as
  if they were cities, and dropped Niagara Falls into Niagara. It now lists real place names,
  once each, comparing whole names.
- Website, French pages: chart axes cut month names to four letters ("avri.", "octo.",
  "nove.", "mars.") or three ("jui" for juin and juillet). They now use the standard
  abbreviations (janv., févr., mars, avr., mai, juin, juill., août, sept., oct., nov., déc.).
- Website, Toronto page: the trimmed-response comments read "+3 autre" in French where the
  English says "3 more"; they now agree in number ("autres").
- `oeb_describe_dataset`, `oeb_query_dataset`, `oeb_rates`: a workbook whose sheet declares
  its size as just A1 (a writer bug seen on other agencies' files) was read as empty, so
  `record_count` was 0 and a query returned nothing or said the file had no company column.
  The sheet is now read whole, as the other Excel readers do.
- `oeb_query_dataset`, `oeb_describe_dataset`: in an XML report with nested groups, a record
  inside a group came back without that group's own fields (a licence's number and name were
  dropped from each of its sites), so it could not be matched to a distributor or a year.
  Each record now carries the fields its enclosing groups wrote before it (not the document
  root's own report parameters); a field with the same name as one of the record's own takes
  the group's name as a prefix, and does so on every row of that kind of record. Flat files
  are unchanged.
- `oeb_query_dataset`: a distributor that matched no row, together with `year`, was refused
  with "This file has no year column", which was false. It now returns no rows.
- `oeb_list_datasets`, `oeb_describe_dataset`, `oeb_query_dataset`: a dataset page that
  answered with HTTP 200 and no files (a maintenance page) was kept for six hours and read
  as "links no XML or Excel file". It is now an upstream error, read again on the next call;
  the catalogue still lists the dataset, as unreadable, instead of failing whole.
- `cgc_weekly_describe`, `cgc_weekly_query`: in August the previous crop year's file was kept
  for seven days, so its last grain week, posted the Thursday after the year ended, was missed
  for a week. The previous year now keeps the short lifetime through August.
- `cgc_weekly_describe`, `cgc_weekly_query`, `cgc_exports_describe`, `cgc_exports_query`: a
  maintenance or error page answered with HTTP 200 was read as a missing file, so a query with
  no crop year silently fell back to the previous year and returned its data as the latest.
  Only the site's own "Error 404" page now means a missing file; any other web page is an
  "unavailable" error and does not trigger the fallback. A 429 or 5xx left after the retries is
  also an "unavailable" error, not a plain upstream error.
- `ab_economic_list_tables`, `ab_economic_get_table_fields`, `ab_economic_list_indicators`,
  `ab_economic_get_data`: a 200 answer that was not the expected JSON (an error object, an
  empty list) was kept for up to 24 hours and then failed with an untyped error. It is now an
  upstream error and nothing is kept.
- `ab_economic_get_indicator_series`: an indicator page that answered with HTTP 200 and no API
  links (an interim page) was kept for 24 hours and answered "not found". It is now an
  upstream error and is read again on the next call; a name that is not on the dashboard's
  indicator list still answers "not found". A 429 or 5xx left after the retries is an
  "unavailable" error for this tool and the other Alberta Economic Dashboard tools.
- `aer_st3_get_monthly_statistics`: over the observation cap, the cut ran through the middle of
  the oldest year, leaving some lines complete and others missing, while the note said
  "latest" and `years` and `lines` still listed what was dropped. The result now keeps whole
  months, newest first, so every line is there for each month returned; the note names the
  months, and `years` and `lines` list only what the returned observations come from. The cap
  is unchanged.
- `aer_get_well_licence_archive_link`: in January, asking for last December's monthly ZIP said
  "AER has no file at this address" instead of "Not published yet". A missing ZIP for the month
  just ended or in progress, or for last year's full-year file asked for in January, is now
  kept for one hour, not a day, so a file posted that morning is found.
- `aer_get_well_licences_daily`: a web page answered with HTTP 200 in place of the daily report
  (an error or maintenance page) was kept for six hours and returned as the report, with no
  date. It is now an "unavailable" error and is read again on the next call.
- `plan_query` and `check_answer`: a place written after a French elided article
  ("l'Alberta", "d'Edmonton", "qu'Edmonton", with a straight or a curly apostrophe), in
  its official hyphenated name ("Terre-Neuve-et-Labrador", "Colombie-Britannique", also
  typed with spaces, a non-breaking hyphen or an en dash) or as a dotted abbreviation
  ("C.-B.", "T.-N.-L.", "Î.-P.-É.", "N.-B.", "N.-É.", "T.N.-O.") was not recognised, so
  "Quel est le taux de chômage de l'Alberta?" got no place and lost the province's tools.
  Each now plans for its place. "N.-E." (nord-est) is not Nova Scotia, and "Delta variant"
  and "Kingston upon Hull" are not Canadian cities.
- `check_answer`: a city asked with its province written as a dotted French code or in
  parentheses ("Victoria, C.-B.", "Halifax, N.-É.", "Victoria (BC)") is a question about
  the city, as "Victoria, BC" already was, so a province-wide figure no longer passes for it.
- `plan_query`: "North American" (as in the North American Industry Classification System,
  also written "North-American" or "nord américain") is no longer taken for a foreign place,
  so that question is no longer declared out of scope in English while it planned normally
  in French. "American" alone still is.
- `plan_query`: job vacancies, job openings and job losses ("postes vacants", "offres
  d'emploi", "pertes d'emploi") plan as labour questions; "vacancy" only meant rental
  vacancy for them before, and "job openings in Ontario" planned no topic at all. A vacancy
  question now starts with the Job Vacancy and Wage Survey tables, not the Labour Force
  Survey. A bare "home" ("work from home", "home care workers", nursing homes) no longer
  plans as housing, while home prices, home sales, new homes and homeowners still do; home
  care, long-term care, nursing homes and retirement homes ("soins à domicile", "soins de
  longue durée", "CHSLD") plan as health.
- `plan_query`: the words of a phrase match whether the question joins them with a space or a
  hyphen ("work-from-home", "job-vacancy rate", "long term care").
- `plan_query`: a French question now gets the topics its English twin gets. A topic term
  matched a plural on its last word only, so French terms whose first word or adjective
  changes in the plural ("tremblements de terre", "conseils tribaux", "conseillers
  municipaux", "étudiants internationaux") never matched; every word may be plural now,
  including "-al" to "-aux" and "-eau" to "-eaux". French terms were added for retail
  sales, weekly earnings, international students and government spending.
- `plan_query`: the Nunavut and lobbying-registry steps told the model to pass `q=` to
  `ckan_search_datasets`, which takes `query`; the steps now say `query=`, in English and
  French.
- `pmra_get_residue_limits`, `pmra_search_products`: a `commodity`, `active_ingredient` or
  `query` word was matched anywhere inside longer words, so `commodity="oats"` also returned
  goats, "apples" returned pineapples and `active_ingredient="2,4-D"` returned every
  2,4-DB product. Words now match whole words (letters and digits count as word
  characters, so a hyphen or a parenthesis ends one) with accents and case ignored, and the
  singular and plural of one word still meet: "oat" and "oats", "cherry" and "cherries",
  "leaf" and "leaves", "knife" and "knives", and the French "pomme" and "pommes", "chou" and
  "choux", "poireau" and "poireaux", "animal" and "animaux". A fragment such as "glyphos"
  no longer matches.
- `tc_recalls_search`: `year_from` alone was read as that one model year (2019 became
  2019-2019), so "2019 and later" silently returned 2019 only. A lone `year_from` now runs
  to the newest model year (next calendar year's) and a lone `year_to` starts at 1900, and
  `note` and `provenance.limits` state the range searched.
- `phac_infobase_query`: the description promised a place-name `geography` match for
  wastewater sites, but the wastewater files key `geography` to the province, so
  `geography="Toronto"` was an error. The description now says to reach a site or city
  through `filters` on `Location`, with the site's full name as the file writes it.
- `phac_infobase_describe_dataset`, `phac_infobase_query`: an HTML page returned in place of
  a data file with HTTP 200 (an outage or a bot-check page) was reported as "no such file"
  (not found); it is now an upstream error that says the site may be down. A file that moved
  or was removed (the 302 to the 404 page) is still not found.
- `cdc_get_component_prices`: an HTML page with HTTP 200 in place of the current year's
  `pricing_history_<year>.csv` was reported as "No <year> file yet", so a range ending this
  year came back without this year's rows. Only a real HTTP 404 or 410 now means the file is
  not posted yet; the page is an upstream error.
- `cdc_get_butter_support_prices`, `cdc_get_national_quota`, `cdc_get_milk_classes`: a page was
  cached for 12 hours before it was checked, so a 200 notice or error page was replayed as an
  upstream error for the whole window, and a bad French quota index quietly made French
  answers link the English pages until it expired. A page without its table (or, for the
  quota index, its year links) is now refused before it is cached, so the next call asks the
  CDC again.
- `isc_get_first_nation_profile`, `isc_get_registered_population`: a First Nation Profiles
  page was cached for 6 hours before its official name was looked for, so a maintenance page
  returned with HTTP 200 was replayed as a layout error for every call in the window. It is
  now checked before it is cached.
- `isc_list_short_term_advisories`: a revoked date in a format the reader does not know (such
  as "Oct. 1, 2026") showed a lifted advisory as still in effect (`active` true). A cell with
  digits that cannot be read as a date is now a revoked advisory, shown with `active` false
  and `date_revoked` empty, and `notes` counts those rows. A cell with no digits ("None",
  "Aucune", "N/A", "-") is still in effect.
- `fcac_search_credit_cards`, `fcac_search_bank_accounts`: `institution` and `query` matched
  fragments of words, so `institution="TD"` also returned every institution with "Ltd" in its
  name. A word now has to be a whole word of the name or institution, singular or plural
  ("reward" finds "Rewards", "remise" finds "Remises"), accents and case ignored and every
  word of a multi-word query required; a word of four or more letters may also start a
  longer one, so "scotia" finds "Scotiabank" while "TD" still does not match "Ltd".
- `telecom_*`: an HTML maintenance page or an empty answer from the CRTC file host is no
  longer kept as the workbook. It was cached for 12 hours, so every `telecom_` tool
  failed for that long with "is not an Excel workbook"; now it reads as the source being
  unavailable, to retry shortly, and the next call fetches the file again. Any other web
  page at the file's address is an upstream error saying the file may have moved, not a
  prompt to retry, and a bad copy stored by another reader is replaced in the same call.
- `bc_transit_*`: an empty answer, or a feed with no header timestamp, now reads as the
  source being unavailable. It used to come back, and be cached, as "no vehicles", "no
  predictions" or "no alerts" with no feed time.
- `nl_opendata_get_dataset`: a maintenance or block page no longer makes an existing
  dataset "not found" for an hour. Only the portal's own page without a dataset block
  reads as not found; any other page reads as the source being unavailable and is not
  cached. `nl_opendata_search_datasets`: a listing page whose dataset cards the reader no
  longer recognises is an upstream error instead of an empty result cached for the
  listing's lifetime; a search that matches nothing still returns no rows.
- `opendatasoft_vancouver_query_records`: with both `query` and `where`, only `where`
  was applied while the result still echoed `query`, so rows that did not match the
  full-text query were returned as matching it. Both are now applied together
  (`where` and the full-text match).
- `arcgis_hub_query_feature_layer`: a page of exactly `limit` rows no longer says the
  layer's own transfer limit was reached. It now says more rows remain and gives the
  `offset` of the next page; the transfer-limit note appears only when the layer cut the
  page short, and gives the `offset` to continue from, in English and French.
- `nfd_query_table`: the description said the latest rows are dropped past `limit`; it
  keeps the most recent years and drops the oldest, as it always did.
- `borealis_*`: one HTML maintenance page, or one error answer without a `data` key,
  is no longer kept for 6 hours. The search, file-list and ODESI metadata calls now
  refuse it before caching, so the next call asks Borealis again.
- `bcgw_query_layer`: two queries whose `cql_filter`, `property_names` or `sort_by`
  differed only in where a colon fell (ECQL time literals contain colons) shared one
  cache entry, and the second got the first one's rows.
- `represent_search_representatives`: a federal party abbreviation (`CPC`, `PCC`, `LPC`, `PLC`) is
  now searched in the House of Commons only. It used to match "Conservative" or "Liberal" as a
  substring in every legislature, so `CPC` also returned members of the Progressive Conservative
  Party of Ontario and the United Conservative Party, and `LPC` every provincial Liberal party, all
  labelled as federal matches. Combining one of these with `level` provincial or municipal, or
  with a set other than `house-of-commons`, now fails with an error that names the scope given. The
  French words `conservateur` and `parti conservateur` read the House of Commons only when no
  `level` or `representative_set` is given (with a note saying so); with a provincial or municipal
  scope they stay a substring search of that scope, so "Parti conservateur du Québec" is still
  found. A plain word such as `Conservative` is still a substring search across every legislature.
  The tool description now says which abbreviations are federal-only.
- `competition_bureau_search_mergers`: the party filter now matches whole words, with accents and
  case ignored on both sides, not substrings. `TD` used to match every review with a "Ltd."
  company (most of both reports) and inflated `total_matched` and `outcome_counts`; it now finds
  only reviews with a party named TD. Punctuation such as "Ltd." and "&" is read as a word break,
  and "Societe" finds "Société". A prefix such as "Brookf" no longer matches, and the tool
  description says so. A `party` made only of punctuation is refused instead of matching every
  review.
- `ourcommons_list_expenditure_reports`, `ourcommons_get_member_expenditures` and
  `ourcommons_get_member_expenditure_details`: a maintenance or error page served with HTTP 200
  in place of the report list, a quarter page, a summary file or a detail file is no longer kept
  for six hours. The page or file is checked before it is stored, so the tools recover as soon as
  the site does, and a file that is not the expected CSV raises an upstream error where a non-numeric
  amount used to raise a bare `ValueError`. A member's detail lines are now found when the quarter
  page and the summary spell the name or constituency a little differently (HTML entities,
  composed or decomposed accents, typographic apostrophes and dashes); before, such a member came
  back with empty travel, hospitality and contract lists beside non-zero totals. When no page row
  matches a member whose totals are not zero, the result's `provenance.coverage` now says the
  lines could not be read.
- `ourcommons_list_members`, `ourcommons_get_member_roles`, `ourcommons_get_party_standings` and
  `ourcommons_get_ministry`: a response with HTTP 200 that is not XML (an outage or maintenance
  page) is now an upstream error. It used to raise "not found", which said the member or list did
  not exist.
- `gazette_get_notice`: the last notice on a section page no longer picks up the footer and
  navigation text ("Contact us", "Departments and agencies"), or the Canada.ca page-details block
  inside the main content ("Report a problem on this page", "Date modified: ..."); the text ends
  at the end of the notice. A list item or table cell that wraps a paragraph or a sub-list is no
  longer printed twice, and its parts are no longer run together: each paragraph, sub-item or cell
  paragraph is its own line ("Item one", "(a) sub one", "Cell para 1", "Cell para 2"), whether
  the link points at one notice or at the whole page. A line break inside a paragraph reads as a
  space, and a comma after a bold name stays attached to it.
- `gazette_get_issue`: an issue page with no notice links (a maintenance page served with HTTP 200)
  is now an upstream error that is not cached. It used to come back as an issue with no notices
  and stay for 24 hours. Reading an issue's index page with `gazette_get_notice` first no longer
  leaves an unchecked copy for `gazette_get_issue` to fail on.
- `disclosure_search_contracts`, `disclosure_search_grants`, `disclosure_search_travel`,
  `disclosure_search_hospitality` and `disclosure_summarize`: a value range, a sort by value or a
  summary no longer adds every later page to the cached copy of the first page. The cached entry
  had grown to every matching row (up to 100,000) while the cache counted one page, so the cache
  memory limit did not bound it.
- Full-table reads of a StatCan file when the host refuses ranged requests: the inflate
  ceiling is now enforced a bounded step at a time, so one highly compressible chunk can no
  longer inflate far past it in memory before it is checked. A member of the archive that
  is not the data file is now dropped as it downloads, not held whole first.
- Chat demo: "Download CSV" now starts the file with a UTF-8 byte order mark, so Excel
  reads French accents, and a cell that begins with `=`, `+`, `-`, `@`, a tab or a carriage
  return gets a leading apostrophe so a spreadsheet does not run it as a formula (a plain
  number such as `-12.5` is left alone). A cell holding a carriage return is quoted.
- Website search: the query tokenizer in `site.js` now drops only the combining marks the
  server's tokenizer drops (those with a canonical combining class). A variation selector,
  a keycap, a combining grapheme joiner or an Indic vowel sign ends a word in both, where
  the browser used to join the pieces into one.
- Three settings that guard the server failed open. `MAPLE_REQUIRE_AUTH=required` started
  an open server (only `1`, `true`, `yes` and `on` turned it on), `MAPLE_QUERY_SERIES=disabled`
  and `MAPLE_PUMF_TABULATE=disabled` left their tools on (only `0`, `false`, `no` and `off`
  turned them off), and a negative `MAPLE_RATE_LIMIT_REQUESTS` became 0, which means no
  limit. An empty `MAPLE_QUERY_SERIES` also turned `wds_query_series` on over HTTP, where
  unset means off.
- `MAPLE_TRANSPORT=stdio` left in the environment of `uvicorn maplestats_mcp.asgi:app` no
  longer makes the HTTP app read as a stdio server (local exports for remote callers when
  `MAPLE_EXPORT_DIR` is set, `wds_query_series` on, no startup preload). A process serving
  HTTP is HTTP whatever the variable says.
- `call_tool` gives the "switched off on this server" guidance for `maplestats.wds_query_series`
  and `WDS_QUERY_SERIES` too, where it answered "Unknown tool".
- The Azure deploys (`docker.yml`) could roll an older commit out after a newer one: two
  pushes in a row each start their own run, and nothing ordered them, so the older
  commit's image could replace the newer one's and stay as `:latest`. Now every run pushes
  its commit's own `:<sha>` tag, `:latest` moves only to the tip of `main`, and a rollout
  is skipped only when the app already runs a later commit (a descendant of the one being
  deployed). If the running image cannot be read or names an unknown commit, the rollout
  goes ahead as before. One gap remains: GitHub keeps a single pending run per concurrency
  group, so a newer commit's pending rollout can still be cancelled by an older commit's run
  that queues after it; the next green push deploys.
- The chat app on Azure now trusts `X-Forwarded-For` for its per-address limits
  (`CHAT_TRUST_PROXY_HEADERS=1` in the deploy), which defaulted on only for Render, so
  every visitor shared the ingress address's limit.
- A `v*` tag (or a release run by hand) now fails unless CI's run on `main` for that commit
  succeeded; the release reran only the Python 3.12 checks, so a commit whose other CI jobs
  failed could still publish. The release waits up to 45 minutes for CI's run to finish and
  says whether there was no run, it did not finish, or it ended in a failure.
- Brief results: `statcan_delta_read_table` rows lost their flags. Its rows carry the
  status, symbol, security-level and scale-factor codes and no text saying what they
  mean, and the brief form dropped the codes with the rest, so a "use with caution"
  or suppressed value, or one in thousands or millions, read like a plain number. A
  brief result now keeps each of those codes on every row that has no decoded text for
  it, and still drops it where the text is there or where the code is 0 (or the text
  "0", which MDALL and IP Horizons send) on every row.
- Brief results in French (or in English): a title or any other `_en` / `_fr` pair
  with nothing on the requested side is no longer dropped. A table StatCan has not
  titled in French now shows its English title with `lang='fr'`, and the reverse,
  instead of arriving with no title.
- `eurostat_query_dataset` and `oecd_query_dataset`: the `adjustment` column read
  Eurostat's `CA` (calendar adjusted, not seasonally adjusted) as "unadjusted". It now
  reads "calendar adjusted", so a sum or average that mixes calendar-adjusted and
  unadjusted values is refused as `mixed_adjustment` instead of going through. A code
  the server does not list is read from its label the same way: "Calendar adjusted
  data, not seasonally adjusted data", "Working day adjusted, not seasonally adjusted"
  and the French "Données corrigées des effets de calendrier" are calendar adjusted,
  not unadjusted.
- Scanned-PDF reading (OCR, as used by `statcan_reference_get_section_text`): a
  replaced document at the same URL no longer returns the old file's recognised text
  for up to a day, because the page cache now includes a hash of the file's bytes. The
  call's time budget also stops the page being read, not only the start of the next
  one; a call that runs out of time in the middle of a page now returns the pages read
  and says it stopped at the time limit, instead of letting that page run up to 15 s
  past the budget. A call that joins another call's read of the same page is no longer
  stopped by that call's time budget: it reads the page again with its own. No cap was
  raised.
- `statcan_reference_get_section_text`: when the time ran out inside the first scanned
  page, the note said "OCR did not start" and the result counted as cached. It now says
  OCR started, names the page and the time allowed, and the result is not marked cached.
- `abs_get_data`, `abs_get_indicator`, `ilo_get_data` and `ilo_compare_countries`: an
  observation the source sends without a number, with a status such as "Missing value",
  was dropped without a word. The notes and the provenance limits (the comparison's
  notes) now say how many observations had no numeric value, by status, and how many
  series had none at all, in English and French. The rows, and the "no values" error
  when nothing has a number, are unchanged.
- `ab_opendata_get_budget_table`: a line item whose figures were whole numbers between 1900
  and 2100 rising from left to right (1950, 1980, 2020, 2075 in millions of dollars) was
  read as a row of years: the line vanished and every later row got column names such as
  "2025-26 Budget 1950". A row of years is now a header when it has no line-item label or
  has a line of header text (Actual, Budget, Forecast) under it, whatever the gaps between
  its years (2017, 2019, 2025, 2026), or when its label reads as a header ("Calendar Year
  Assumptions", "Exercice"). Any other labelled row is a header only when its years run one
  after another, it comes before the first data row and no header row above already holds
  years, so a first line item of consecutive figures stays data.
- `ilo_get_data` and `ilo_compare_countries`: with `last_n` (which `ilo_compare_countries`
  sets itself when no start is given) and an `end_period` in the past, on the route that
  reads ILO's second server, the years were counted back from the current year, so
  `last_n=10, end_period="2015"` returned three years. They are now counted back from
  `end_period`.
- `cihi_get_indicator_data`: the "latest" rows were the end of the file, which is ordered by
  place, so they were the last place's rows. The newest `limit` rows are now chosen by the
  time frame column ("Time frame", or "Période" in the French file), still within the row
  cap and the 200 KB budget, and returned in file order. A table with no such column keeps
  the end of the file, and `provenance.coverage` says "newest" or "last" accordingly.
- `hc_vigilance_search_reactions`: a search for "éruption" never found "Éruption", because
  the fast test run on each block of the file folded the case of ASCII letters only and
  dropped the line before the exact test could accept it. Accented letters now match in
  either case.
- `electricity_ontario_get_hourly_demand` and `electricity_ontario_get_supply_by_fuel`: in the
  first days of a year, the latest hours (no `year`, no `start_date`, no `end_date`) failed
  with a missing file or came back short, because only the current year's file was read.
  When that file is absent or holds fewer hours than `limit`, the year before is read as
  well and the last hours of both are returned; the result's `year` is the newest file read,
  and the peak, average, totals, shares and `rows_matched` cover only the hours returned,
  not the whole earlier file. `provenance.limits` says which hours. A `year`, `start_date`
  or `end_date` still reads that year's file alone.
- `bcer_search_wells`, `bcer_get_production`, `bcer_get_drilling_records`,
  `bcer_search_facilities` and `bcer_get_reference_table`: lines the scan skipped because
  they did not have as many fields as the header were counted but never reported. When there
  were any, the result's `notes` now say how many, in English and French.
- `cfia_disease_detections`: with `counts_by="province"`, a row naming several provinces
  ("Alberta and Saskatchewan") is counted in each of them, so the province counts add up to
  more than the rows. `row_count` and `herd_count` already count each row once; the result's
  `notes` now say so when it happens.
- `cwfis_get_weather_stations`: `province` accepts a province or territory name in English
  or French ("Alberta", "Colombie-Britannique", "Terre-Neuve-et-Labrador"), in any case and
  with or without accents; a name used to be sent as written, matched nothing, and the empty
  answer blamed the fire season. The layer's own values are codes, so the filter and the
  `province` shown for each station are unchanged.
- `oecd_get_data` and `oecd_compare_countries`: after an HTTP 429 with `Retry-After: 600`, the message could say "about
  11 minutes" instead of "about 10", because the wait was read back as 600.0000000000005
  seconds when the clock had not advanced (a coarse clock on Windows). The wait is now
  rounded to a millisecond before it is rounded up to whole minutes, so 600 s reads 10
  minutes and 601 s reads 11.
- `nrcan_fuel_prices_list_locations` and `nrcan_fuel_prices_get_prices`: the module and tool
  descriptions now say, in English and French, that NRCan's terms apply (non-commercial
  reproduction only, commercial redistribution needs its written permission, its prices rely
  on third-party data) and point to `provenance.licence`, where the terms were already given.
- `nrcan_fuel_prices_get_prices`: with `latest_n` and no `year`, only the current year's page
  was read, so `latest_n=1` failed with "no prices" in January (for weekly prices, until the
  first Tuesday) and, for monthly prices, `latest_n=12` in March returned two periods with no
  word about it. When the current year has fewer periods than `latest_n` (and the prices are
  not daily), last year's page is read as well, its short cache time being that of the
  current year because December's figures are posted in early January. A period listed on
  both pages is kept once, and the latest `latest_n` periods are returned. `provenance.coverage`
  names both pages, and the result's `year` is now the year of the page the latest rows come
  from (last year when this year's page had none). When fewer periods exist than were asked
  for, the result's `note` says how many there are and, if last year was read, to pass `year`
  for earlier ones. Reading goes back one year at most.
- `ckan_datastore_search`: it took a bare resource id and never applied the CanadaBuys
  exclusion that `ckan_get_dataset`, `ckan_get_resource`, `ckan_read_resource` and
  `ckan_describe_resource` apply, so CanadaBuys rows could still be read through it. It now
  looks the resource up first (the same cached `resource_show` that `ckan_get_resource` uses)
  and refuses a resource whose dataset or URL is excluded, with the same message. A reply
  that is not a resource record is refused with an upstream error instead of reading rows,
  and a DataStore alias that the portal's resource lookup does not know is refused as not
  found, where it used to read rows.
- `disclosure_summarize`: for contracts grouped by `fiscal_year` or `quarter`, an agreement
  that had been amended counted wholly in the period of its latest row (a contract first
  published in 2019-2020 and amended in 2023-2024 sat in 2023-2024), the `fiscal_year` filter
  read only the rows published in that fiscal year, and `date_from` and `date_to` keep rows by
  their contract date before the latest row is chosen. The summary's `method` now states
  these rules, in English and French, when they apply; the figures are unchanged.
- `disclosure_search_contracts`, `disclosure_search_grants`, `disclosure_search_travel`,
  `disclosure_search_hospitality` and `disclosure_summarize`: an amount written with a
  decimal comma ("38900,25", "1 200,50", or with the currency sign after the number,
  "38900,25 $") was read 100 times too large because every comma was dropped, and one decimal
  digit ("0,5") was read 10 times too large. With no period in the value, one or two digits
  after the last comma are now decimals, since a thousands group has three; "1,200",
  "1,200,000" and "1,200.50" read as before.
- `transit_get_stop_departures` and `transit_get_route_summary`: trips defined in
  `frequencies.txt` are not listed (their stop times are templates, and headways are not
  expanded), and nothing said so, so a stop or route served only by them read as having no
  service. `provenance.limits` now says how many such trips were left out, in English and
  French; a trip whose service ran the day before counts only if its window runs past
  24:00. `transit_get_stop_departures` also gave an English error for a bad `start_time`
  on a French call; it is now in French.
- `elections_financial_returns_*`: one cookie jar served every call, and the portal keeps the
  selected candidate in that session, so two calls at the same time could take turns in the
  middle of each other's select, redirect and download and return one candidate's report for
  another. The search, the report download (retry included) and the election list now take
  turns on the portal session, so one slow download makes the others wait. A downloaded
  report whose `Client_id` rows name a different candidate than the one asked for is refused
  with an upstream error instead of being returned and cached.
- `ab_wildfire_*` (`forest_area`, `fire_number`, `name_contains`), `eps_*`
  (`intersection_contains`) and `cbsa_tariff_search`: `%` and `_` in the text were SQL `LIKE`
  wildcards, so `%` matched every row and `ma_le` matched "maple". They now match themselves:
  the ArcGIS searches add `ESCAPE '$'` only when the text holds a wildcard, and the tariff
  search escapes them for DuckDB.
- `socrata_query_dataset_rows`: a 200 answer that was not a list of rows (an error document
  or a gateway page) came back as "0 rows"; it now raises an upstream error. A page after the
  first (`offset` above 0) with no `order` is now ordered by the row id (`:id`), and
  `provenance.limits` says so; the first page is sent as before and has no fixed order, so
  pass `order` on every page for stable paging. Grouped, aggregate and `distinct` queries get
  no default order.
- `rdaas_get_classification_categories_detailed` and `rdaas_get_classification_exclusions`:
  a 200 answer whose body was a web page (an RDaaS outage or maintenance page) was read
  as "no categories" and kept for 24 hours. It is now an upstream error and is never
  kept, so the next call reads the real list. A blank body, which RDaaS really sends
  for the current NAICS, and an empty JSON list are still read as an empty result.
- `wds_get_series_as_of`: a member name shared by several members of the real-time table
  (the same label under two parents, or two dimensions with one name) was matched to the
  first one found, which gave a plausible series for the wrong member. The parent member
  and then the classification code now tell them apart; when they cannot, the call
  fails and lists the candidates, with their names and parents in the language asked.
- `wds_get_data_from_vectors`: when a series of the
  Consumer Price Index came from the Bank of Canada's Valet API and its StatCan table
  was not known, the citation read "Table 00-00-0000-01", a table that does not exist.
  It now cites the Valet series that was read and the StatCan vector it carries.
- `wds_query_table`: when StatCan's captcha blocked the full-table file and the slice was
  rebuilt from WDS by coordinate, a long history could be refused as "too much to return
  inline" even though the slice was well under the 1,200-series limit (150 monthly series
  since 1990 ask 65,100 observations in one call). The rebuild now sizes each call by
  the periods it asks for, so none passes the limit. A call whose combinations are all
  unpublished no longer fails the whole query: the combinations of a table's members are
  not all series, and the other calls' rows are kept. A slice of more than the 300,000
  rows the cap allows (a daily history of many series, read one series per call) is
  refused as the file route refuses it: on the rows the calls actually return, once they
  pass the cap, not on an estimate of them made before any call, because many member
  combinations are not series and a series can start long after the table's first
  period. A sparse slice whose rows are well under the cap is read, whatever its
  combinations times periods come to. A rebuild that passes the time budget the file
  route has stops with the same "took longer than this tool's N s" error. The limits
  themselves are unchanged.
- `statcan_census_profile_get_data`: a geography and characteristic pair that was asked
  for but that the answer did not carry was left out without a word, so "not published for
  this place" read like "never asked". `provenance.coverage` now says how many pairs came
  back with no value and names them, in English and French. When the answer also carried
  values under codes other than the ones asked, the note counts them too and says they
  may be some of the missing pairs.
- `check_answer`: a percent change over one period was measured against the way the period
  was written, not the series' own period, so a correct six-month change of a semi-annual
  series was called wrong, and one cited for a day was skipped. It now uses the series'
  frequency, for monthly, bi-monthly, quarterly, semi-annual and annual series, and the
  note for any other frequency names those. The "not re-read" notes in French named their sources in English ("Statistics
  Canada WDS"); they now say the SDW of Statistique Canada and the Valet API of the Banque
  du Canada.
- The website's connect, FAQ, privacy and terms pages (English and French), the README, the
  `maplestats` skill, the client and connector-submission docs, and the R, Python and Julia
  clients' notes on HTTP 429 said the hosted server allows 60 requests a minute per client.
  The Azure endpoint's limit is 120, as the deploy workflow sets it.
- `scripts/verify.ps1` runs each live smoke script through `scripts/_run_smoke.py`, as
  `smoke.yml` does, and reports a source that was down (exit code 75) as skipped instead of
  failed. `AGENTS.md` now sends a contributor who changed a `client.py` to that module's own
  smoke steps; `scripts/smoke_test.py` covers StatCan only.
- `scripts/build_changelog.py` keeps the blank line between the paragraphs of one fragment
  entry, which it used to drop.
- Server-side transforms (`wds_get_data_from_vectors`, `wds_get_data_from_cube_coord`,
  `wds_get_data_by_reference_period_range`, `sdmx_get_data`, `sdmx_get_vector_data`,
  `boc_get_observations`): `pct_change`, `yoy_pct_change` and `annualized_pct_change`
  from a negative level are now null instead of a number with the wrong sign (-100 to
  -50 was returned as -50.0, a fall, and -50 to 50 as -200.0). A note says so, pointing
  to `diff` or `yoy_diff`, which are unchanged, and appears only when a returned value
  was left null that way; the note on a level of 0 now follows the same rule. The
  `reproduce_code` scripts apply the same rule.
- Aggregating to a coarser `frequency=` with a count of latest periods: the output
  period the monthly, quarterly or semi-annual data end inside (the current year, from
  monthly data through October) is now left out, with a note naming it, so the count
  is of complete periods: `frequency='annual'` with one period returns the last complete
  year instead of a null current year. When that period was the only one, the result
  has no computed point and no published observation beside it. This applies to
  `wds_get_data_from_vectors` and `wds_get_data_from_cube_coord` (`latest_n`), and to
  `sdmx_get_data` and `sdmx_get_vector_data` (`last_n_observations`, or the latest
  observations they ask for when no period is given). A period left incomplete by a gap
  is still returned null, as are daily and weekly data, and a period range
  (`wds_get_data_by_reference_period_range`, SDMX's `start_period`/`end_period`,
  `boc_get_observations`) returns the running period null as before. The
  `reproduce_code` scripts count the periods the same way.
- When StatCan answered a refresh with its Cloudflare check and MapleStats served its
  last good copy, calls that were waiting on the same request got that copy labelled as
  fresh, without the "last good copy" caveat in provenance. They now get the caveat too.
- `check_answer`: a figure cited for a year, half-year or quarter of a finer series
  whose periods are not all published was compared with the average and total of the
  published ones, and passed. It is now reported as a `period` problem saying how many
  of the periods are published: a year-to-date figure when the series' latest period
  falls in the cited one and is recent, otherwise the periods it covers. A figure equal
  to one published period is also named as that period's value, and a figure that
  matches none of the published values also gets the value problem. On StatCan series,
  periods marked ".." (not available) do not count as published, while suppressed or
  flagged ones (x, F, E) do and keep their flag problems. On Bank of Canada series the
  frequency comes from the series' metadata in the observations Valet returns (the
  spacing of the dates when it has none), so a quarterly series is counted in quarters
  and a single published month of a monthly series is checked too; daily and weekly
  rates are not checked for completeness.
- `wds_query_table`: tables whose CSV writes a fiscal year or a span with two ends
  (`2019/2020`, `2019-04/2020-03`) loaded every row with a NULL `ref_period`, so date
  filters returned nothing and `ORDER BY ref_period` picked an arbitrary row. Such a
  period is now dated by its first side, `2019/2020` as 1 January 2019, and the result's
  `warnings` say so (`span_periods`): the vector and coordinate tools date a fiscal year
  by its first day (2019-04-01). On the route that rebuilds the slice from WDS by
  coordinate, annual and longer tables are now dated by the bare year, so a table whose
  WDS periods do not start on 1 January is dated 1 January; the file and WDS routes
  agree where the file writes bare years or `YYYY/YYYY` spans. `start_period` and
  `end_period` now compare as dates, and an impossible one (`2020-13`) is refused as not
  a valid date. Rows whose REF_DATE still cannot be read are kept whatever the period
  window, and `warnings` reports them (`undated_rows`).
- `ab_opendata_` budget sheets: a line item whose label starts with a header word ("Fiscal
  balance", "Civil service") and whose figures are whole numbers from 1900 to 2100 was read as
  a row of years and dropped from the table. A label with header wording now makes a row a
  header only when its years follow one another, as they do in a real year row.
- `cihi_get_indicator_data`: the time frame's month is read only beside a year ("March 2024",
  "Mar 31, 2024", "janv. 2024"). A word such as "may" or "mar" in a note no longer counts as a
  month when the newest rows are chosen.
- `wds_query_table`: when the table is read by WDS coordinate, the limits now say that a slice
  too large for the row cap is refused only after its rows are read or when the time budget
  runs out.
- `cer_query_file`: a file with a Year column and a Month (or Mois) column and no Date column
  now filters and orders on year and month together. `start="2024-06"`, `end="2024-08"`
  returns June to August; it returned all twelve months of 2024 because each row was a
  whole-year span, and "the most recent rows" were the last lines of the file. The month can
  be a number or an English or French name. When rows have only a year and `start` or `end`
  is finer than a year, `provenance.limits` now says how many whole-year rows are returned.
- `ircc_monthly_query`: the note on partial periods now says "has rows for 7 of 12 months"
  instead of asserting that the other months are missing (IRCC may omit a month with no
  counts), and lists the newest partial periods first, so the latest period is always named
  when more than five are partial. Rows with a month or quarter cell that cannot be read
  ("Total") are counted in the note when they are summed into a year or quarter. A
  cell such as "Q1 Total" is no longer read as the first quarter: a quarter cell must be a
  quarter, with a year before or after it at most. The note on rows with no readable period
  says they are summed into rows whose period is null (one per dimension combination), not
  one row.
- `ircc_processing_get_time`: "Between 1 year and 6 months" and "Entre 1 an et 6 mois" are
  ranges (6 months, the upper bound), not 18 months. A step or phase number before a figure
  with a space in it ("Step 2 100 days", "Étape 2 100 jours") is no longer joined to it: the
  time is 100 days, not 2,100. `amount` and `unit` are now described in the response
  schema: a range gives its upper bound and a compound time ("1 year 6 months", "1 month and
  15 days") the sum in the finest unit written.
- `ircc_list_express_entry_rounds`, `ircc_get_express_entry_round` and
  `ircc_get_latest_express_entry_round`: a feed of the wrong shape (`{"rounds": null}`, or a
  round that is not an object) is now the typed upstream error, not an internal error.
- `statcan_reference_*` on PDF editions: a line ending in "sous-", "quasi-", "semi-", "non-" or
  "self-" no longer keeps its hyphen on a word the typesetter split there ("sous-" over
  "cription" is "souscription", "quasi-" over "ment" is "quasiment", "soustrait", "seminar",
  "selfish" and "nonsense" likewise). The document's own spelling decides first: a pair it
  hyphenates elsewhere keeps its hyphen, and a word it writes whole elsewhere is joined. With
  neither, the hyphen stays only after "self-" or "non-" before a word of four letters or more
  that the document also uses on its own ("employed", "farm"); every other split is joined.
- `statcan_lode_list_files` and `statcan_lode_query`: a real product page that links no ZIP on
  StatCan's data host and writes its date another way was refused as "not a LODE page" (an
  upstream error). A page that carries StatCan's own "Date modified" footer is now read as a
  page, so the answer is again "No ZIP downloads found ... StatCan may have moved them", and
  `statcan_lode_list_databases` lists such a database with no release without calling its page
  refused. An empty page, another site's page and a maintenance page without the footer are
  still refused and not kept.
- `statcan_lode_preview_member` and `statcan_lode_describe`: a line holding only spaces or tabs,
  or only empty fields, was counted among the records skipped for a wrong number of fields. Only
  records with a value are counted.
- `ab_opendata_get_budget_table`: a labelled second table of years with no Actual or
  Forecast line under it ("Calendar Year Assumptions" over 2024, 2025, 2026, after a
  fiscal-year table) was read as a data row, so the rows under it kept the fiscal-year
  column names; and a first line item whose figures rise by one ("Roads" 2020, 2021, 2022)
  right under the header was read as a second header and dropped. A labelled row of years
  is now a header when its label says so (year, fiscal, calendar, assumption, period, and
  their French words) or has a header line under it, and a line item otherwise when the
  header rows above it already name the columns by year.
- `cwfis_get_weather_stations`: `province` accepts the common abbreviations (PEI, NWT, Nfld,
  "Nfld & Labrador", Yukon Territory, and the French IPE, TNO and TNL). Anything that is
  neither a province or territory nor a US state code ("Labrador", a typo) is now refused
  with an error that lists the valid codes, in English and French, instead of being sent as
  a code that matches nothing and returning an empty answer that blamed the fire season.
- `cihi_get_indicator_data`: the newest rows were ranked by year only, so the four quarters
  of one year ("2024 Q1" to "2024 Q4", "T1 2024") tied, and so did the months of a year. The
  quarter, or the month (English and French names), now orders rows within a year. When
  `limit` cuts inside one time frame, the rows kept are that frame's first rows in file
  order, not its last. The year formats "2024–2025", "2024-2025" and "2024–25" rank as
  before.
- `electricity_ontario_get_hourly_demand` and `electricity_ontario_get_supply_by_fuel`: the
  descriptions said the year before is read "in early January". It is read whenever the
  latest `limit` hours (no `year`, `start_date` or `end_date`) exceed the hours the current
  year holds so far, so `limit=2000` in February also reads last year's file (about 8 MB
  for supply by fuel). The behaviour is unchanged and `provenance.limits` already says so;
  the descriptions now match it.
- Python, R and Julia clients: the repeat without `detail` for a server older than 0.6.0
  (and, for `search_tools`, older than 2026-11-09) fired on any error that contained
  "detail" and "unknown" or "unexpected", including a current server's invalid-arguments
  error that lists a parameter called "details". It now fires only on the older server's own
  wording, "detail is not a parameter of this tool" or, in French, "detail n'est pas un
  paramètre de cet outil", still once per call.
- `wds_get_series_as_of`: when a member name repeats and the real-time table words the
  parent differently ("Goods" against "Goods-producing industries"), no candidate was left
  under the parent and the call failed even when exactly one candidate had the member's
  classification code. When the parent leaves no candidate, the code now picks among all
  of them; the call still fails, and lists the candidates, unless exactly one matches. A
  refusal or "no revision history" message in French also failed with a KeyError when WDS
  sent no French name for a member or a dimension; it now shows the English name.
- `statcan_reference_get_section_text`: when the time ran out before a scanned page's work
  began (the wait for the OCR engine used it), the note said the time "ran out while it
  was reading page N". It now says it ran out before OCR could start reading that page,
  in English and French; a stop inside the page keeps the earlier wording.
- Scanned-PDF reading (OCR): the hash of the file that keys the page cache was computed on
  the server's event loop, so a scan of several MB held every other call for the length of
  the hash. It is now computed in the worker pool; the cache key is unchanged.
- `wds_query_series`, `wds_query_table`, `eurostat_query_dataset` and
  `oecd_query_dataset`: the `mixed_adjustment` refusal still listed only "seasonally
  adjusted, unadjusted or trend-cycle" although a calendar adjusted value mixed with an
  unadjusted one also triggers it. The message now names calendar adjusted, in English and
  French.
- Chat demo, "Download CSV": a number written for reading, with thousands commas or a
  percent sign (`-1,234.5`, `-5%`), was treated as a formula and got a leading apostrophe,
  so a spreadsheet read it as text. It stays a number; anything else that starts with `=`,
  `+`, `-`, `@`, a tab or a carriage return (`-Infinity`, `-1+2`, `-1,23`) is still
  neutralized.
- Weekly live check: a script cut short by a paused path group (a refusal that carries no
  request) is now counted under its host (`www150.statcan.gc.ca`), not under the breaker's
  `host/group` key, so the "skipped hosts" alarm sees a whole-host outage as one host again,
  and compares it with the previous run's file as before.
- StatCan Delta files: `/delta/{date}.zip`, the address `statcan_delta_get_file_link` gives
  and asks for, now belongs to the files group of the breaker and of the challenged-path
  list, like `/n1/delta/`; it fell into the host's leftover key.
- `nrcan_energy_use_get_table` and `nrcan_energy_use_list_tables`: a page in the site's own
  layout with no table or table links (which is also what a maintenance notice in that
  layout looks like) is no longer kept for 24 hours (tables) or 7 days (menus). It still
  answers "not found", but the next call reads the page again.
- `cra_charities_search`, `cra_charities_get_charity` and `cra_charities_get_directors`: when
  a later page of the search for the yearly lists fails, the call now answers from the pages
  already read (newest first) and says in `provenance.limits` that the search was cut short,
  instead of failing; that cut-short search is not kept for a day. The portal's newest-first
  sort was checked live on 2026-11-28.
- `elections_results_get_table`: when `party` filters a candidate or elected-candidate
  column, `provenance.limits` now says what the filter cannot tell apart. The cell holds the
  name and the party as one text, so a party with a single candidate in the table (or whose
  candidates all share a last name) is also matched on that name.
- `recalls_search`: "buses", "gases", "heroes" and "viruses" now also find "bus", "gas",
  "hero" and "virus", and "series" and "species" are no longer cut to "sery" and "specy",
  which found "nursery" and "misery".
- `ircc_monthly_query`: a quarter written right after the year ("2024Q1", "2025T2") is read as
  a quarter and no longer falls into the row with no period.
- `statcan_lode_list_databases`: a product page that is neither a LODE page with a ZIP link
  nor one with a release date (a maintenance page, for one of the databases missing from the
  landing page) no longer fails the whole listing. That database is listed without releases,
  `provenance.limits` names it, and the page is still not kept.
- `bc_stats_read_file`: a stored copy of the file that is not a workbook (a web page that
  `ckan_read_resource` stored under the same shared key) is dropped as it is refused, so the
  next call downloads the file again instead of failing for up to six hours.
- `sdmx_get_data` no longer says StatCan "does not publish this combination" when
  StatCan itself is not answering. A key matching no series comes back as an empty
  document, and the error names what is missing from the table's structure; when
  that structure does not load either (a timeout, a refusal, a locked table), the
  call now fails as upstream unavailable and asks to try again in a few minutes. On
  2026-11-24, near midnight Eastern, StatCan answered `18100004` key `2.2` (Canada,
  all-items CPI, which exists) with an empty document while `getCubeMetadata` timed
  out, and the server told the caller the series was not published.
- The live check against Azure counts a `check_answer` result whose figure was not
  re-read because WDS did not answer as a skip, as it already did for an
  upstream-unavailable error, not as a failure.
- `wds_query_series` and `wds_query_table` no longer refuse an aggregate with its own
  `FILTER (WHERE ...)`: the check measured the whole group, so `sum(value) FILTER
  (WHERE geo = 'DE')` beside a total read as a total summed with its parts.
- `/stats`: the live module check that `docker.yml` runs against the hosted server
  after every deploy (`scripts/smoke_test_modules.py --url`) now connects as
  `smoke-check`, a client label left out of `last_7_days` like `uptime-check`. It
  connected under the default MCP client name before, so its roughly 245 calls a run,
  a third of them deliberate failures (its `expect_error` steps), counted as
  `mcp-sdk` callers and filled `top_failing_tools` with tools that only failed on
  purpose. Counts already recorded stay as they were.
- `elections_results_get_historical_candidates` and
  `elections_results_get_historical`: a province code such as `province="AB"`
  matched inside "Newfoundland and Labrador" and returned Newfoundland rows.
  Postal codes, SGC codes ("48") and French names now name their province.
- `statcan_daily_get_article`: a release date ("2026-11-04") or a release title
  is now looked up in The Daily's archive; a title reads the newest matching
  release, and a date with several articles lists their ids. Both were refused
  as invalid input before (27 of 69 calls in `/stats`).
- `statcan_census_profile_get_data`: a Canada or province code ("01", "48",
  "AB") is taken as its 2021 DGUID instead of being refused for an unknown
  geography level.
- `eccc_datamart_*` accept links on `data-donnees.ec.gc.ca`, the host open.canada.ca's
  records use for ECCC's Data Catalogue (it redirects to `data-donnees.az.ec.gc.ca`).
  `ckan_read_resource` and `ckan_describe_resource` on such a record (the federal GHG
  inventory's) now name the folder path to pass to `eccc_datamart_browse` instead of
  refusing an HTML resource.
- `scripts/smoke_test_statcan_wds.py` also skips the changed-cube step when StatCan
  answers HTTP 409 on a day with no release; on a weekend the run stopped there.

### Security

- Rate limit: the per-client limit now reads the `X-Forwarded-For` entry (and the
  `MAPLE_CLIENT_IP_HEADER` header) as an address, not as text. `203.0.113.5`,
  `203.0.113.5:51234`, `[::ffff:203.0.113.5]:443` and a padded copy are one caller, and an
  IPv6 address with brackets, a port or a zone counts with its /64 like any other. Behind a
  gateway that appends the source port, each connection used to start a new bucket. An
  entry that is not an address (a hostname, `unknown`, a port past 65535) now keys on the
  connection's own address instead of on the text. The hop that is trusted
  (`MAPLE_TRUSTED_PROXY_HOPS`) has not changed.
- `MAPLE_ALLOWED_ORIGINS`: a subdomain or port wildcard (`https://*.example.org`,
  `http://localhost:*`) is now matched against the parsed Origin, with the scheme and port
  compared exactly and the `*.` standing for whole host labels. An Origin written with user
  information, a path, a query or a fragment, a trailing colon, a port past 65535 or a
  character a host name cannot hold no longer matches (the string match accepted
  `https://evil.org?.example.org`). Exact entries and `*` are unchanged.

## [0.7.0] - 2026-11-19

Three new publishers: the IMF (4 tools), FRED (3 tools, only when the operator
sets `FRED_API_KEY`) and four City of Toronto tools for wards, councillors and
neighbourhoods, plus `ckan_get_dataset_documents` for any CKAN portal. No tool
or field was removed or renamed since 0.6.0. Statistics Canada's Cloudflare
check is still in place for some services; `statcan_check_access` waits longer
for the census API and reports each service's response time.

### Added

- `ckan_get_dataset_documents`: explains a CKAN dataset from the portal's own
  records: its description, limitations, collection method and refresh rate,
  the publisher's note on each DataStore column (read without rows, filtered
  by `query`), and the pages and documentation files it points to. Those
  documents are listed with their URL, not opened: the City of Toronto's
  robots.txt disallows automated downloads of resource files and its
  website's terms bar copying its pages without permission. The idea comes
  from the CKAN MCP Server (ruchir321/ckan-mcp-server, 2025 Toronto Open Data
  Awards honourable mention); nothing is copied from it.
- `fred_` (3 tools, off unless `FRED_API_KEY` is set): the St. Louis Fed's FRED, a
  publisher separate from Statistics Canada. `fred_search_series` finds a series id,
  `fred_get_series` reads a series' observations and `fred_get_release_dates` lists its
  release's dates, upcoming ones included. FRED needs a free API key that the server's
  operator creates at FRED and sets as `FRED_API_KEY` (MapleStats never ships or asks for
  one); without it the tools are hidden from `search_tools`, `plan_query` and `tools/list`
  (like the `MAPLE_GIS=0` profile) and a call by name explains how to set the key. The key
  is never logged, echoed, cached or recorded: errors name the endpoint, provenance carries
  a placeholder and the request recorders are off for this module. FRED's notice is on every
  result, and a series FRED marks Copyright (a third party owns it) is described but its
  values are not returned. Written from FRED's documentation without a key, so it has not
  met the live API yet; `scripts/smoke_test_fred.py` is the first run to make with a key.
- `imf_` (4 tools): International Monetary Fund data (api.imf.org SDMX 2.1, no key), a
  publisher separate from Statistics Canada whose figures are labelled as the IMF's in
  every result. `imf_search_datasets` finds a dataset (consumer prices, exchange rates,
  balance of payments, labour statistics, national accounts, trade by partner, World
  Economic Outlook, commodity prices); `imf_describe_dataset` gives its key layout and
  codes (French code names with `lang="fr"`); `imf_search_series` lists Canada's series
  in it with the latest value of each; `imf_get_data` reads observations by SDMX key with
  period filters, capped at 200 series and 10,000 rows. Checked live: Canada's CPI index
  was 170.0 for September 2026 (the IMF runs about a month behind) and the October 2026
  World Economic Outlook has real GDP growth of 1.12 per cent for 2026. The IMF's terms
  allow copying with the IMF credited but ask for permission for commercial reuse, so each
  result is flagged `commercial_use: not_allowed` and carries them. The planner offers the
  tools after the StatCan steps for questions that name the IMF or the World Economic
  Outlook.
- `plan_query` and `search_tools` know which StatCan paths answered with the bot check lately. StatCan
  checks some paths of `www150.statcan.gc.ca` and not others (WDS answers; SDMX, the CIMT trade API and the
  catalogue pages do not), so the per-host circuit breaker cannot say which tools are down. A new
  `shared/path_health.py` notes, per path group, when a challenge was last seen and whether the path has
  answered since, from real calls and from a fresh `statcan_check_access` report, for 15 minutes (the
  report's own cache time). While the CIMT path is challenged, a plan step for a `cimt_` tool is kept, listed
  after the working steps, and marked `blocked: true` with a short note and no `call`, and the plan lists the
  same data through WDS first (`wds_get_cube_metadata` on table 12-10-0011-01, labelled as that route); the
  same for the `statcan_reference_` tools and `statcan_pumf_search` / `statcan_pumf_list_files` while the
  catalogue pages are challenged (`wds_search_cubes`). `search_tools` lists such a tool last among the same
  results, with `blocked: true` and a description that names the route. The `sdmx_` tools,
  `statcan_daily_get_releases` and `wds_get_full_table_download` are not marked: each has a route of its own.
  Nothing probes: no request is made for this. With no path seen blocked, both tools answer exactly as before
  (checked byte for byte over the 129 benchmark questions); with the CIMT and catalogue paths blocked, a plan
  is 4 characters shorter on average and a search answer 9 shorter.
- `/stats` `upstreams` gains `challenged_paths`: the StatCan path groups (`cimt`, `pages`, `sdmx`, ...) that
  answered with the bot check in the last 15 minutes and not since, `[]` while none has. The chat demo reads
  it for its notice.
- The weekly live smoke run now fails loudly when one upstream host took many scripts down. A script cut
  short by an outage (exit 75) used to be a warning and `exit 0`, so a whole host going dark looked healthy:
  when StatCan's `www150.statcan.gc.ca` began answering automated clients with a Cloudflare challenge on
  2026-11-17, a dozen scripts skipped and the run stayed green. A skipped script now prints the host or hosts
  behind its outage (`SKIPHOST <host> <script>`, read from the failing httpx error or, failing that, from
  the circuit breaker's error counts), and a new `skipped hosts` job in `smoke.yml` runs
  `scripts/check_skipped_hosts.py`: more than 3 scripts skipped for the same host in one run, or the same
  host skipped in the previous run too (kept as the `smoke-skipped-hosts` artifact), fails the run, and the
  alert job puts the host and its scripts in the smoke-failure issue. One script skipping for one host, once,
  still never turns the run red.
- The chat demo shows a short notice, in English and French, while the MCP server reports that StatCan
  answered automated requests with its bot check in the last 15 minutes: "StatCan's data service is
  temporarily refusing automated requests; some answers may be unavailable or come from other sources". The
  page asks a new `GET /api/status` (`{"upstream_blocked": true|false}`) on load and every minute; the chat
  service reads the MCP server's `/stats` `upstreams.challenged_paths` at most once a minute, ignores a
  failed read, and never lets it hold up a question. The notice appears once the MCP server reports
  `challenged_paths`.
- Site: a City of Toronto page (`toronto.html`, English and French) that
  follows one question through open.toronto.ca with recorded calls: finding
  the RentSafeTO dataset, what its score columns mean in the City's own notes,
  scores by ward, one neighbourhood beside the city, short-term rental
  registrations by ward, and the portal's rules MapleStats keeps.
- City of Toronto: four `toronto_` tools over open.toronto.ca DataStore tables.
  `toronto_get_councillors` lists the mayor and the 25 ward councillors (or one
  ward's) from Elected Officials' Contact Information, 2022-2026 term.
  `toronto_get_ward_neighbourhoods` says which neighbourhoods (140 or 158 model)
  overlap a ward and by how much, measured on the City Wards and Neighbourhoods
  boundaries. `toronto_compare_neighbourhoods` reads one Neighbourhood Profiles
  row for all 140 neighbourhoods, ranked, with an optional share of its parent
  row (the renter share is "Renter" over households by tenure).
  `toronto_get_ward_profile` answers a cross-table question in one call:
  a ward's councillor, its RentSafeTO scores beside the city's with the lowest
  buildings, and each overlapping neighbourhood's 2016 renter share, citing all
  five tables and stating why wards, neighbourhoods and census years do not line
  up. `plan_query` routes Toronto ward and councillor questions to these tools.
  Worked example: `docs/examples/toronto/ward_profile.md`.
- `wds_get_data_from_vectors`, `wds_get_data_from_cube_coord` and `wds_get_series_info`
  answer from another official source when StatCan's Web Data Service answers with the
  Cloudflare challenge and no last good copy of the answer is held. StatCan is always
  asked first; nothing is read from a substitute before WDS has answered or been
  challenged, and nothing tries to get past the challenge. In this order: StatCan's CCEI
  and shared SDMX spaces on api.statcan.gc.ca (table `DF_<product id>`, series found by the
  rows' VECTOR attribute), the Bank of Canada's Valet API for the CPI vectors it carries
  under the same id (`V41690973`, `CPI_MONTHLY`), and the Alberta Economic Dashboard's copy
  of a table (Labour Force Survey rates for Canada, Quebec, Ontario and Alberta, and the
  all-items CPI), always with every column filter. A substitute result keeps the tool's own
  output model and says in `provenance` where it came from: `source` and `url` name the
  host that answered, the new `provenance.substituted_for` is `"wds"`, and the first
  caveat gives, in English or French, which source answered, why, and the newest period.
  It serves published levels only (a `transform` or `frequency` fails with that hint), at
  most 20 series a call, within each source's own caps (the CCEI read's 500 newest rows per
  series, the dashboard's 2,000-row and 200 KB limits, Valet's 200 KB budget; each says so in
  `provenance.limits`). A vector whose table the process does not know (it learns them from
  every WDS answer, and starts with a short list of checked ones) or a coordinate it cannot
  match to a series is listed in `failed`; if nothing can be served the tool raises its own
  error with a "Fix:" naming the CCEI flow and Alberta tables that do hold the table.
  `wds_get_cube_metadata` cannot be substituted (no other source carries WDS member ids),
  and its error says so. `MAPLE_STATCAN_FALLBACK=0` turns all of this off.
- `/stats` counts the answers taken from a substitute, by source, under `fallbacks`.

### Changed

- A Cloudflare challenge is reported as a block, not an outage. Statistics Canada's
  `www150.statcan.gc.ca` host answered automated clients with a managed challenge (HTTP 403,
  `Cf-Mitigated: challenge`, a page titled "Vérification de sécurité / Security Check") from about
  18:25 UTC on 2026-11-17, and the error of every blocked tool said to "retry once in a minute". The error
  now says, in English and French, not to retry, that the host is challenging automated clients, and which
  sources still answer: the census profile and the CCEI and shared SDMX spaces on `api.statcan.gc.ca`,
  `geo.statcan.gc.ca`, the Bank of Canada, CMHC, the provincial modules and the OECD. The code stays
  `upstream_unavailable`, and `CloudflareChallenge` is still an `UpstreamUnavailable`, so nothing that
  catches it changes; it gains a `host` attribute. The generic hint for a challenge raised by any other
  module no longer says to retry. A challenge still never pauses a host (StatCan's Web Data Service answers
  on the host that challenges SDMX).
- Site: the StatCan page says where StatCan's November 2026 captcha applies,
  and counts StatCan public use microdata files from ODESI instead of the
  blocked catalogue.
- `statcan_check_access` waits up to 60 seconds for the 2021 Census Profile API
  (20 for every other service) and reports `elapsed_seconds` and `timeout_seconds`
  for each service. The API took 27.7 s on 2026-11-19, so the 20-second wait
  reported a slow service as "no answer". The daily access check prints the
  seconds too.
- The `statcan_census_profile_` tools wait up to 45 seconds, instead of 30, for
  the lists of geographies and characteristics. Slow answers of 23.5 and 27.7
  seconds have been seen, close to the old limit.

### Fixed

- A source that answered with an accented character in a header value (DFO's
  landings file sent an `é` on 2026-11-19) no longer fails with
  `UnicodeEncodeError` in tools that read with a size cap. The answer's headers
  are now copied as the bytes received.
- `statcan_census_profile_get_data` stops retrying a slow census request when 30
  seconds of the tool's time limit are left, and says StatCan's census API was
  slow. Three 60-second attempts used to run past the default 120-second limit,
  so the caller got the server's generic timeout instead.
- The page check that runs when a 403 carries no `Cf-Mitigated` header now also recognises StatCan's own
  challenge page by its title ("Security Check" or "Vérification de sécurité"), not only "Just a moment";
  a challenge that arrived without the header used to surface as a plain 403 error.
- `ilo_compare_countries` and `ilo_get_data`: ILOSTAT's SDMX API (sdmx.ilo.org)
  answered every request with its IIS "403 - Forbidden: Access is denied" page
  on 2026-11-17. Both tools now fall back to the ILO's rplumber data API
  (rplumber.ilo.org), which served the same ILOSTAT tables, for the 13 preset
  comparisons and the datasets behind them (checked live for every key layout:
  sex and age, sex only, sex and currency, currency only, no breakdown). The
  result says which API served it. After an SDMX failure the presets skip
  sdmx.ilo.org for five minutes. `ilo_search_datasets` and `ilo_describe_dataset`
  need the SDMX API and still answer "unavailable" while it is down, and say
  where the comparisons are read from meanwhile.
- `worldbank_get_canada_series`: the World Bank's v2 data endpoint held the
  connection about 60 s and dropped it on 2026-11-17. Series are now read from
  the World Bank's Data360 API (same WDI series, 0.7 to 1.4 s) first, paged 1,000
  rows at a time as that API returns them, and from v2 when Data360 does not
  answer or lacks the indicator. Country names are filled in (English and French)
  since Data360 sends codes only. The catalogue, definitions and topics still come
  from v2.
- `oecd_get_data`: the docstring now carries a quarterly real GDP growth example
  (`DSD_NAMAIN1@DF_QNA_EXPENDITURE_GROWTH_OECD`, key
  `Q.Y.CAN.S1.S1.B1GQ._Z._Z._Z.PC.L.G1.T0102`), the 13-dimension layout the
  dataflow has; a shorter key for `DF_QNA` answered 404 in the research that
  prompted this. The OECD's SDMX API answered a Cloudflare bot challenge from
  2026-11-17 for about a day (MapleStats does not try to pass one) and was back by
  2026-11-19, with Canada's October unemployment rate at 6.7; the key was taken from
  DBnomics' copy of the dataflow and has not been run against the OECD yet.
- `ckan_` tools: a dataset whose licence names an open licence that CKAN does
  not list (the Open Government Licence - Toronto, for one) is now marked
  open. Toronto's portal sets `isopen` to false for its own licence, so every
  Toronto dataset read as "not open" before.

## [0.6.0] - 2026-11-18

Statistics Canada now answers some automated requests with a Cloudflare check
only a person in a web browser can pass (SDMX, CIMT trade, The Daily's RSS
feeds, catalogue and publication pages, the census site and, on some networks,
full-table files). MapleStats does not try to get past it. This release explains
the block in every error, routes around it through the Web Data Service where it
can (SDMX tools, whole-table rebuilds, The Daily's archive, the last good copy of
a result), writes scripts only where a script can still work, and adds
`statcan_check_access` to see what answers now. Details in
`docs/findings/statcan-captcha-2026-11.md`.

### Added

- `ab_economic_get_data` reports two data problems in `provenance.caveats`,
  without dropping rows: a table whose newest row is more than three years old
  (`REACM_EdmRent` ends on 2021-01-01), and rows that share every column but
  `Value`, either repeated (`JobVacanciesQuaterly_14100398_SQL`) or
  disagreeing (`REACM_EdmRent` and `REACM_CgyRent` publish two "Overall Class A
  Net Rent (PSF)" values a year, one near $20 and one in the tens of millions).
- A `bcer` module (`bcer_` tools) for the BC Energy Regulator's bulk well, production,
  drilling and facility files on iris.bcogc.ca (issue #250). `bcer_list_files` gives each
  file's size, last-modified date and layout notes. `bcer_search_wells` searches the well
  index (about 40,000 wells) by authorization number, UWI, name, location, operator, status,
  fluid, area, formation, class and rig-release date, with each well's operator and surface
  coordinates. `bcer_get_production` returns monthly oil, gas, water and condensate
  production for a well, a list of wells, an operator, an area or formation, or the whole
  province, with monthly totals. `bcer_get_drilling_records`, `bcer_get_fracture_records`
  and `bcer_get_directional_survey` return a well's drilling, completion, test, status,
  hydraulic fracture, perforation and survey records. `bcer_search_facilities` searches the
  facility index and gas plant capacities, and `bcer_get_reference_table` decodes operator,
  area, formation and status codes.
- The 124 MB production zip, the 46 MB drilling zip and the other archives are never
  downloaded or held whole: they are read by HTTP range requests and filtered row by row as
  they inflate, and a read stops at the well's last row (the files are sorted by well
  number, checked on every block). One call reads at most 64 MB compressed in 60 seconds;
  when a ceiling ends a read early the result says so in `complete`, `members_read` and
  `provenance.limits`. No existing cap was raised.
- BCER states no licence for these files, and its website terms say the material may not be
  reproduced or redistributed without the Province's written permission (its Open Data
  Licence is stated only for the GIS portal). Every `bcer_` result therefore carries
  `commercial_use: unknown`, the terms in `provenance.licence` and a caveat to use the data
  for personal or internal analysis and check with BCER before reuse beyond that. The module
  was built with the owner's approval of 2026-11-17, with the terms unresolved.
- `boc_search_series`, `boc_get_series` and `boc_get_observations` say whether
  a Valet series is still updated: each series carries `status` (`active` or
  `discontinued`), `last_observation` and, where the Bank's replacement is
  known, `successor`. A series counts as discontinued when its newest
  observation is far older than its frequency allows, found from one
  `recent=1` request per 50 series, not from a fixed list. The legacy noon and
  closing exchange rates (e.g. `IEXE0101`, the USD/CAD noon rate, last value
  2017-04-28) name their daily-average successors (`FXUSDCAD`, and
  `FXM{ccy}CAD`/`FXA{ccy}CAD` for the monthly and annual averages). Valet still
  serves these series; before, nothing said they had stopped.
- Bank of Canada `FX*` exchange rates carry a caveat (in each series' `note`,
  or `provenance.caveats` for observations): a single indicative daily average
  per currency, published by about 16:30 ET, not a transactional rate.
- `call_tool` takes `detail`: `"brief"` (the default) or `"full"`. A brief result keeps what an answer needs to be right and citable (values, periods, unit and scale, series title and geography, the citation line, status flags other than "normal", every caveat and limit, the source URL, the licence's name and link, `commercial_use`) and leaves out the rest: `queried_at`, `cached`, `lang`, `schema_name`, `freshness` and the `reproduce` hint (replaced by one `detail` line), StatCan's per-observation codes (`decimals`, `status_code`, ...) and default flags, each observation's `release_time`, empty fields, and `members` or `table_title` already in the series title or citation. `detail` can also go inside `arguments`. Measured with `scripts/benchmark_brief.py` on recorded calls: 33% of the full size over 14 calls, 40% to 81% for StatCan vector calls (caveats are kept whole), 22% for a CMHC table and 33% for a Bank of Canada history.
- `/stats` reports each tool's result size (`result_size`: results, mean and largest in characters, mean tokens estimated at four characters each), never the content.
- The Maple Test records each answer's cached input tokens, reports tokens in and out per arm, adds a cost-per-question table to the results, and `python -m tests.maple_test costs` prints cost and tokens per question and arm from run files without grading.
- `scripts/benchmark_brief.py`: brief against full sizes for the Maple Test replay calls (run offline through `call_tool` on the recorded HTTP) and the website's recorded case results.
- `call_tool` reads three commonly guessed argument names as the real ones, so a
  model's first call no longer fails validation and costs a round trip (three of the five
  first-call failures in one review session, issue #273): `series` as `series_names` on
  `boc_get_observations` (a single code is put in a list), `noc_code` as `noc` on
  `jobbank_get_wages`, and `limit` as `rows` on `ckan_search_datasets`. The result says in
  its provenance caveats which name was read as which, in English or French, so the next
  call can use the real one. The table is per tool and nothing else changes: no tool's
  signature is different, a tool called by its own name still rejects the guess, and
  when the caller gives both names nothing is mapped and validation reports them as before.
- `statcan_census_profile_get_data` keeps every value it reads on its own, for 14 days, in memory and in one file of at most 8 MB (`MAPLE_CENSUS_CACHE_DIR`, `/data/census` on the hosted server), least recently used first. The 2021 Census Profile is a fixed release and one request takes 33 to 47 s whatever its size, so a repeat, or a question that overlaps an earlier one, now asks StatCan only for the values it lacks: none is an instant answer. The file survives restarts and deploys; a missing file is an empty store, a corrupt one is moved aside (`.bad`) and a bad line is skipped. `provenance.limits` says how many values came from values read earlier. The new result field `levels` lists the geography levels fetched.
- The hosted server reads the census profile's four busiest code lists (characteristics, provinces, census divisions, metro areas) and its stored values in the background when it starts, so the first census question does not wait for them. The port opens as before and a failure is only logged.
- `cihi_workforce_list_workbooks`, `cihi_workforce_list_tables`, `cihi_workforce_get_table`
  and `cihi_workforce_get_notes` (`modules/cihi/workforce/`, issue #252): CIHI's health
  workforce data tables. The workbooks are listed from CIHI's "Health workforce: Data
  tables" page (a workbook is read only if that page names it): the physician supply,
  distribution and migration tables (2025, with the 2001-2024 and 1971-2000 histories), the
  National Physician Database utilization and payments tables (2024-2025 and the historical
  files), regulated nurses (RNs, LPNs, NPs, RPNs), pharmacists, physiotherapists,
  occupational therapists and personal support workers in Alberta, in English and French.
  Rows come back by jurisdiction, profession, specialty, year, age or sex, each with its
  sheet row (the cell is the column letter plus the row), the table's own notes and CIHI's
  citation line. A mark CIHI prints ('—' no data, 'n/a', 'x' suppressed, 'n/r') is returned
  as that mark, never as zero or blank; a percentage cell comes back as percentage text
  ('90.4%' for the stored 0.904). A filter on a value the table does not have fails with
  the real values, and "Alberta", "Alta." and "Alb." match each other. Not read: Quick Stats
  dashboards,
  the two .zip archives, hidden helper sheets, drop-down tabs, and any workbook over the
  existing 30 MB download cap (the NPDB historical utilization 1996 to 2014, 40 MB, is
  refused). CIHI's Terms of Use limit commercial use and use inside software applications
  without its written authorization: every result carries them in `provenance.caveats`
  and is flagged `commercial_use: not_allowed`.
- `plan_query`: a `health_workforce` topic routes questions about physician, nurse,
  pharmacist, therapist and support worker counts to the new tools, apart from the
  `health` topic's indicators.
- `cmhc_get_methodology`: CMHC's survey methodology and definitions as a tool,
  for the Rental Market Survey (reliability codes and their CV thresholds,
  suppression, the release rule of 4 or more responding entities, vacancy and
  availability) and, new, the Starts and Completions Survey and Market Absorption
  Survey (start, completion, absorbed: sold and completed, when a unit counts as
  sold, unabsorbed units, SAAR, dwelling types), in English or French. The Rental
  Market Survey text was only a `docs://` resource, which `search_tools` does not
  find, and the absorption survey's was not in the server: in the Maple Test, both
  kinds of question were answered from memory. The new text is also served as
  `docs://cmhc/starts-absorption-methodology` (French:
  `docs://cmhc/fr/methodologie-mises-en-chantier`).
- `cmhc_get_table_data` takes an optional `aggregate`: `"annual"` sums a monthly
  flow time series (housing starts (actual), completions, absorbed units, with
  `row_field="TIMESERIES"`) into calendar-year totals, and `"ytd"` into January
  to the latest month for every year, so Edmonton's January to September 2026
  starts compare with the same months of 2025. Agents had been adding up the
  monthly rows by hand. `aggregation_note` (also in `provenance.coverage`) says
  the totals were summed by MapleStats from CMHC's monthly values and which
  incomplete years were left out. Stocks (inventories), rates (starts SAAR),
  prices and rental-market values are refused, never summed. The annual totals
  match HMIP's own annual export of the same table.
- `cmhc_get_table_options` says which axis each label names (`breakdown`:
  `"column"` for HMIP's "By:" list, `"row"` for "Display Options:"), and keeps
  the row label of the default table ("Survey Zones") as well as its column
  label ("Bedroom Type").
- `wds_get_data_from_cube_coord` takes `coordinates`, a list of up to 300 coordinates of one table, and fetches them in one WDS request (`getDataFromCubePidCoordAndLatestNPeriods` accepts a list of pairs). Each series comes back in the new `series` field, in the order asked, with its own context and, with `transform`, its own computed values; a coordinate WDS cannot serve is listed in the new `failed` field with the reason instead of failing the call. `coordinate` still works as before and keeps the single-series shape. One benchmark question made ten single calls per run.
- `docs_read_resource` and `docs_list_resources`: read any of the server's `docs://` pages (per-source gotchas, well-known series and categories, `docs://catalogue`, ...) through `call_tool`, for hosted clients that show the model only `search_tools`, `call_tool` and `plan_query` and never offer MCP resources. With `lang="fr"` an English page with a French version returns that version. `SERVER_INSTRUCTIONS` says so in one line.
- `docs://cmhc/rms-methodology` (French: `docs://cmhc/fr/methodologie-ell`): the CMHC Rental Market Survey's methodology from CMHC's own pages, with their URLs: October timing (the April survey ended in 2015), scope (privately initiated structures of 3 or more rental units in urban areas of 10,000 or more; the secondary rental market's Condo Apartment Survey in 17 CMAs), vacancy, availability (collected 2005 to 2017 only), turnover and rent definitions, the a/b/c/d reliability codes with CMHC's CV tables, and the release rules (4 or more responding entities, CV of 10 % or less for averages).
- `cmhc_get_table_data` results carry `flag_legend`: what each flag in the result means (a/b/c/d reliability, `**` suppressed, `++` not significant, `n/a`), in the call's language, since HMIP's own CSV notes give the legend only for some tables.
- `MAPLE_GIS=0` runs a statistics-only profile from the same install. It hides the 14 pure geospatial tools (`bcgw_get_active_wildfires`, `bcgw_get_mining_tenure`, `bcgw_query_layer`, `statcan_geo_list_services`, `statcan_geo_get_layer_detail`, `statcan_geo_query_layer`, `eccc_coverages_search`, `eccc_coverages_describe`, `eccc_coverages_get_data`, `nrcan_nbac_query_fires`, `nrcan_geo_locate`, `nrcan_geo_search_names`, `ab_wildfire_get_fire_perimeters` and `cwfis_get_fire_perimeters`) from `search_tools`, `plan_query`, the server instructions and `docs://catalogue`. A call by name reads as any unknown tool, `plan_query` drops the steps and the words that point at them, and the three modules that hold only such tools (`bcgw`, `nrcan_nbac`, `nrcan_geo`) are not registered, so a preload does not import them. The 40 tools that serve rows or figures from a map service (ArcGIS Hub, ECCC observations, the other Alberta and CWFIS wildfire tools, LODE, the census spatial layers) stay. The variable is on by default: with it unset, every tool, listing, plan and text is what it was.
- `statcan_surveys_get_survey_metadata` reads the whole IMDB record, not only its status, frequency, description and subjects. `methodology` holds the eleven sections as text (`target_population`, `instrument_design`, `sampling`, `data_sources`, `error_detection`, `imputation`, `estimation`, `quality_evaluation`, `disclosure_control`, `revisions_and_seasonal_adjustment`, `data_accuracy`), and short fields give the record's `reference_period` and `collection_period`, whether response is `mandatory` or `voluntary` (`response`), how data are obtained (`collection_methods`), the design (`survey_design`) and the sentences that give the sample's size (`sample_size`). A new optional `section` argument (one name or a list) returns those sections in full and no others; without it every section is cut to about 900 characters at a sentence end, `trimmed_sections` names the cut ones and `provenance.limits` says how to get them whole.
- `ircc_backlog_get_percentages`: IRCC's monthly backlog percentage, actual and
  projected, for seven programs (Express Entry federal and provincial nominee,
  spouses, partners and children, citizenship grant, temporary resident visas,
  study permits, work permits) from January 2022, read from the tables on
  IRCC's "Inventories and backlogs" page. Percentages only, not counts; the
  result gives each program's last actual month, because the page's tables ended
  in September 2025 (projections to November 2025) although the page itself was
  modified in October 2026. Backlog is not a processing time.
- When a cached result's refresh is answered with a Cloudflare bot check (as
  Statistics Canada does for scripts since November 2026), the server returns
  the last good copy instead of an error, and its provenance caveats say when
  that copy was fetched. The store is in memory, separate from the cache, and
  capped by `MAPLE_LAST_GOOD_MB` (default 32; 0 turns it off). Idea from
  vrraiv/sixfigures (PR #105), which keeps the last good table on a 403.
- Maple Test v3: 36 out-of-sample questions on technical data and documentation (survey
  scope and revision policies, units, NAICS and NOC codes, WDS series and table metadata,
  Valet series metadata, CMHC definitions, and dataset metadata and DataStore fields on
  seven CKAN portals, Ontario and Alberta included), keyed from the publishers' own APIs
  and pages (`build_key_v3.py`) and graded on the facts each answer must state
  (`python -m tests.maple_test run|grade --version v3`). The weekly key checks in
  `smoke.yml` and `maple-test.yml` now cover it.
- Maple Test v4 has a fresh held-out test set: 25 questions written and keyed on
  2026-11-09 from the publishers' own APIs (`build_key_v4_test.py`, with `--check`), before
  any server answered them, stratified like the set they replace and reviewed by an
  independent agent. The first test set (in-sample for MapleStats) moved to dev, as the
  rotation rule says. The grader reads a comparison's call from an optional regex.
- Maple Test v4 results, 2026-11-10: on the fresh held-out test set (25 questions,
  out-of-sample), hosted MapleStats answered 84.0% correctly and OpenMCP 52.0%; on the dev
  set (in-sample for MapleStats) 92.2% and 68.1%. A person read the 17.3% of answers the
  judge flagged, not all of them.
- Maple Test v4: 47 questions kept from v1 to v3 (near-duplicates and questions every
  comparable server always got right or always got wrong dropped, by an item analysis of
  the hand-reviewed grades), split into a public dev set and a held-out test set with a
  rotation rule (`build_key_v4.py`). Answers end with a JSON block the grader reads first;
  an LLM judge, calibrated against the v1 to v3 hand reviews, sends only disputed or
  uncertain answers to a person (`grade --version v4 --judge`, `calibrate.py`). Runs take
  one pass plus extra passes on volatile questions, ask hosted arms' questions in parallel,
  run arms side by side (`run-many`), and can serve MapleStats' upstream HTTP from a frozen
  cassette (`--frozen`).
- `statcan_reference_get_section_text` reads the pages of a scanned PDF by OCR
  (optional, off by default). A scan, an image of each page with no text layer,
  used to come back empty; with `MAPLE_OCR=1`, the new `ocr` extra
  (`pip install "maplestats-mcp[ocr]"`, pypdfium2) and the `tesseract` program
  with its English and French data (the Docker image has all three), the pages
  are drawn by PDFium and read by Tesseract 5, one page at a time. New arguments:
  `ocr` (`auto`, the default, reads the first 5 scanned pages of a PDF that is
  mostly scanned or the scanned pages of the `section` asked for; `off`;
  `force`, which also reads pages that have text) and `pages` (`'6-10'`,
  `'1,3,5-7'`: the pages to read, at most 10 a call). New result field
  `ocr_pages` lists the pages recognised by OCR; `pages_without_text` counts
  the pages with no text layer. Each page read starts with a line giving the
  engine, the resolution and the mean word confidence, and `provenance.limits`
  and `caveats` say that the text is recognised from a scan, not the
  publisher's, which pages were read, which were not, and what to pass to read
  them. Where OCR is not available, `auto` leaves the pages empty and says why,
  and `force` is refused.
- Caps, all new (none of the existing ones moves): 10 pages a call, 40 s for the
  whole PDF step (the same budget as text extraction), a 15 s kill timeout per
  page, one OCR page at a time on the server (a second caller waits up to 10 s,
  then gets a "busy" error), at most 12 megapixels a page (the resolution drops
  from 200 dpi to as low as 100, then the page is refused), a refusal for a page
  whose images declare more than 60 megapixels (a 107 KB file can declare a
  30,000 x 30,000 pixel image), 60,000 characters of OCR text a call, and,
  on Linux, `MAPLE_OCR_MEMORY_MB` (default 1024) as an address-space cap on the
  Tesseract process. The recognised text of each page is cached with its
  resolution and the engine's version.
- `MAPLE_OCR` and `MAPLE_OCR_MEMORY_MB` in the README's settings table and the
  website's connect page. The Azure deployment sets `MAPLE_OCR=1`; `render.yaml`
  sets `MAPLE_OCR=0` (512 MB).
- `statcan_reference_get_section_text` and `statcan_reference_get_publication`
  say when a PDF page has no text layer. A scanned PDF (an image of each page,
  as Manitoba's 1870-1995 election results and many PBO information-request
  letters are) used to come back as pages found, 0 characters and no warning.
  Now `PublicationText.pages_without_text` counts the pages read with under 25
  characters of text, `provenance.coverage` names them, `provenance.limits`
  says whether they are scans (an image the size of the page) or blank pages or
  drawings and points to the PDF page (`#page=N`), and each such page holds a
  bracketed line saying so in the text, in English or French. Nothing is read
  by OCR yet; the pages still come back empty.
- `plan_query`: each plan step has an optional `call` field, the arguments of a first call to
  its tool as JSON, with `<...>` where only the question can supply a value (`{"vector_ids":[<ids>],"latest_n":1}`).
  Every tool gets one from its required arguments in the tool catalogue, and 21 of the most used
  tools (WDS, CMHC, the census profile, the open-data portals) have a written recipe. A model can pass it to
  `call_tool` without a `search_tools` call first.
- `socrata_query_dataset_rows` takes optional `group` and `having` (SoQL's
  `$group` and `$having`), so counts and sums by category are computed by the
  portal over every matching row, e.g. Calgary's 2025 building permits by
  permit type with `select="permittype, count(*) AS n"`, `group="permittype"`.
  `order` was already there.
- `statcan_check_access`: which Statistics Canada services answer scripts right
  now. It sends one small request to each service MapleStats reads (WDS, full-table
  files, SDMX, CIMT, The Daily's feeds and archive, indicators, catalogue search,
  microdata files, the Census Profile and RDaaS APIs, the census site) and reports
  each as answers, blocked, error or no answer, with the time checked and the
  tools that use it. It only observes StatCan's Cloudflare check, never answers it.
- A daily workflow (`.github/workflows/statcan-access.yml`) runs the same check and
  fails when StatCan blocks or unblocks a service since
  `docs/findings/statcan-access.json`, so the repo owner gets an email.
- `wds_get_full_table_download`: new `file_check` and `notes` fields. The tool
  asks StatCan for the file's first bytes and says whether the link served the
  file or the captcha just now, and the notes name the WDS tools a script can
  still use.
- Every error from a StatCan page behind the captcha now says it is StatCan's
  change (not a MapleStats outage), that the `wds_` tools still answer, and the
  closest route for that page (WDS tables for CIMT trade, the release archive
  for The Daily's feeds, a browser download for files). Details in
  `docs/findings/statcan-captcha-2026-11.md`.
- `statcan_geosuite_` (3 tools): Statistics Canada's Census GeoSuite (92-150-X) for the
  1996, 2001, 2006, 2011, 2016 and 2021 censuses, the geographic attribute tables from
  provinces down to dissemination blocks (enumeration areas in 1996): codes and unique IDs,
  English and French names, the hierarchy, population and dwelling counts, land area and
  representative points. `statcan_geosuite_list_tables` lists a year's tables with row and
  column counts, sizes, source file, licence and attribution; `statcan_geosuite_describe_table`
  gives each column's type, label, code meanings and StatCan field name with sample rows;
  `statcan_geosuite_query` filters one table by exact codes (a trailing `*` matches a prefix)
  and a case- and accent-insensitive name search, with `limit` up to 1,000 and `offset`.
  StatCan's own copy on www12.statcan.gc.ca is behind a Cloudflare bot challenge, so the
  tables are read as Parquet from MountainMath's re-host (data.mountainmath.ca), which
  checked them column by column against StatCan's file; every result says so in
  `provenance.caveats`, with the original file's URL and download date. Each file is
  downloaded once (15.5 MB at most) and queried with DuckDB, which can read that file only.
  `plan_query` routes census geography lookups (codes, UIDs, census tracts, dissemination
  areas and blocks) to it, and to the official 2016 Standard Geographical Classification in
  `rdaas_`.
- `statcan_reference_get_publication`: a StatCan publication's editions and
  table of contents from its catalogue number ("71-543-G", "62-553-X",
  "13-017-X", "62F0014M2021011", any case) or a www150.statcan.gc.ca
  publication URL. It reads the catalogue page (/n1/en/catalogue/<number>)
  for the editions, newest first, then the chosen edition's main page for its
  title, release date, PDF link and sections: the page's own headings and the
  edition's other pages (chapters, appendices, glossary). `edition=` picks an
  older one ("2020001", "2020"). A PDF-only edition (15-203-X, the Guide to the
  Labour Force Survey up to 2006) is read from the PDF: its sections are the
  PDF's bookmarks, or its pages ("page=192") when it has none.
- `statcan_reference_get_section_text`: the text of a guide or methodology
  publication, to quote and cite instead of answering from memory: one
  section (`section=`, an id or title from `statcan_reference_get_publication`,
  a page id from an earlier result, or a page URL), or the sections best
  matching `query=` across up to 40 pages of the edition ("involuntary
  part-time" finds the definition in Section 3 of the Guide to the Labour Force
  Survey; "owned accommodation" chapter 10 of the CPI Reference Paper). A query
  reads first the pages whose titles hold its words and stops once enough
  sections hold every word: "owned accommodation" reads 6 of the CPI Reference
  Paper's 15 pages in about 2.5 s instead of 6 s. Plain text with headings and
  tables kept and menus, footers and modals dropped, cut at `max_chars` (6,000
  by default) with `next_start_char` to read on; each section carries its own
  URL and the result the edition's release date. PDF-only editions, or a PDF
  URL given as the publication, are read with pypdf (up to 25 MB and 400
  pages): pages and the headings inside them as sections, each cited as
  `<pdf>#page=N`, the same query and paging, and a note that line breaks,
  columns and tables may come out imperfect ("gross output approach" finds the
  provincial GDP allocation methods on page 192 of 15-203-X). English and
  French (`lang="fr"` reads the `-fra.htm` pages). Only www150.statcan.gc.ca and
  www.statcan.gc.ca are fetched, redirects included; pages and extracted PDF
  text are cached for a day.
- `statcan_reference_get_section_text` says where a concept is defined when it
  is not in the guide being searched: the supplementary unemployment rates R1
  to R8 in table 14-10-0077-01's footnotes (not in any edition of the LFS
  guide), and the provincial allocation of GDP by industry in 15-203-X.
- `plan_query` points definition and methodology questions about the LFS, the
  CPI and GDP and the national accounts to `statcan_reference_get_section_text`,
  questions on R1 to R8 to table 14-10-0077-01's footnotes
  (`wds_get_cube_metadata`), and the provincial allocation methods (gross
  output, selected factor incomes) to 15-203-X.
- pypdf (BSD-3-Clause, pure Python) is a new dependency, for PDF text.
- `/stats` counts the chat demo's calls as `chat-demo`. Its default backend is Anthropic's
  MCP connector, which announces its own client name and takes no custom headers, so the demo
  adds `?client=maplestats-chat` to the endpoint URL. The server accepts a `?client=` value
  only when it matches a label in its fixed list (anything else is ignored and the announced
  name decides), and stores nothing but that label. The privacy page mentions it.
- `/stats` now says what kind of client made the calls: `by_client` (and `by_day_client`
  per UTC day) count calls under a label from a fixed list (`claude-code`, `claude-ai`,
  `cursor`, `codex`, `python-fastmcp`, `uptime-check`, ... or `other`), matched from the
  name the client announces when it connects. The announced name itself, arguments and
  addresses are still never stored, and nothing new is sent to GoatCounter. Counts from
  before this change show as `untracked`. They are saved in `MAPLE_USAGE_STATS_FILE`.
- `MAPLE_INTERNAL_TOKEN`: a client that sends this secret in an `X-Maple-Internal` header
  is counted as `internal`, and `/stats` gives `calls_excluding_internal`, so the
  maintainer's own calls and benchmark runs can be told apart from everyone else's.
  `tests/maple_test` sends the header when `MAPLE_INTERNAL_TOKEN` is set in its environment.
- The privacy page says that `/stats` records the kind of client.
- `/stats` now says why calls failed: `error_codes` (failures by code) and
  `by_error` (failures per tool, by code), using the codes that lead every tool
  error (`not_found`, `invalid_input`, `upstream_unavailable`, `upstream_error`,
  `data_locked`, `unknown_tool`, `error`). Only that fixed list is kept, never the
  message or the arguments. The codes are saved to `MAPLE_USAGE_STATS_FILE` with the
  call counts; failures counted before this release show as `uncoded`.
- `wds_get_full_table_download` (CSV) returns a Python script that rebuilds the
  whole table through WDS, which StatCan still serves to scripts, now that it
  blocks scripted full-table downloads. The script asks for every series in
  batches and writes StatCan's own CSV layout; checked byte for byte against
  StatCan's file on 2026-11-18 for 36-10-0104 (whole), 18-10-0004 and
  14-10-0287. `members`, `start_period` and `end_period` keep part of a table,
  and a new `rebuild` field gives its size in WDS calls; past 2,000 calls there
  is no script and the notes say how to narrow it. The idea comes from
  vrraiv/sixfigures (PR #105); the code is MapleStats' own.

### Changed

- `boc_search_series` and `boc_search_groups` also match entries holding every
  word of a query, after the exact substring matches: "US dollar noon" now
  finds "U.S. dollar (noon)".
- **Breaking for clients that parse results:** through `call_tool`, results are now brief by default, so their shape changed: provenance keeps only `source`, `url`, `as_of`, `coverage`, `limits`, `licence` (name and link only), `commercial_use` and `caveats`; a list of six or more rows (`observations`, `rows`, ...) is one object `{"format": "csv", "rows": n, "csv": "header\nrow..."}` (with `columns` giving each column's keys when a value is nested) instead of a JSON object per row; and the fields listed under Added are left out. Pass `detail="full"` to `call_tool` for the previous output. A tool called directly by its own name still answers in full, matching its output schema. `reproduce_code` and `reproduce_workbook` read full results, and the chat demo reads both shapes.
- In every result, brief or full, a note, caveat, footnote or licence repeated across items of one list (StatCan series from one table, datasets on one portal) is stated once in a top-level `shared_notes` list and each item holds `shared_notes[i]` in its place.
- Smaller defaults, each saying how to get more: `sdmx_get_data` and `sdmx_get_vector_data` with no period return the latest 24 observations per series (was 100; pass `last_n_observations`); `boc_get_observations` and `boc_get_group_observations` with no window return the 30 most recent dates (was as many as fit in 200 KB; pass `start_date` or `recent_*`); `ckan_read_resource` returns 50 rows (was 100; `limit` up to 1000); `statcan_pumf_get_codebook` returns 25 variables (was 50; `query` or `limit`). `wds_get_data_from_vectors` keeps `latest_n=12`: brief CSV rows cost little, and twelve periods cover a latest value with its recent trend.
- `statcan_census_profile_get_data`: `level` is optional. A DGUID names its level in its first nine characters (read from the 14 live geography codelists: no prefix is in two levels), so "Kelowna, BC and Canada" is one call with the three codes. The levels in a call are fetched at the same time (StatCan answers parallel requests in parallel: 36 s for two levels, one wait instead of two), and the values come back in the order asked. A code whose structure is unknown (a new vintage) is refused with an error that says how to pass `level`; `level` is still accepted, and used for exactly such a code.
- `plan_query` sends census figures for Canada, provinces, metro areas and agglomerations to the WDS 98-10 tables first, which answer in under a second against the census profile's 33 to 47 s: population and dwellings (98-10-0005), average and median age (98-10-0020), household income (98-10-0061) and monthly shelter cost by tenure (98-10-0253), with a ready coordinate recipe for each (position of each dimension, member ids of the statistics, ids of Canada and the provinces, `wds_get_cube_metadata` with `member_query` for a place). Municipalities and census divisions (98-10-0004, -0022, -0060) and the income of census tracts (98-10-0058) are named too. Every figure was read through both and compared with the census profile's value for the same place, exactly equal. The profile stays in the plan for other characteristics and for dissemination areas, forward sortation areas and the like, and for the share of households spending 30% or more of income on shelter: the 98-10-0252 counts differ from it by rounding, so that table is not routed. "Shelter cost" and "frais de logement" now match the housing topic. A question about the census median age used to start with the profile's geography search and now starts with 98-10-0020.
- `plan_query` lists a step that two topics share once, under the topic that ranks first, so the plan does not carry the same text twice.
- The descriptions of `statcan_census_profile_get_data` and `statcan_census_profile_search_geography` point to the 98-10 tables first for Canada, provinces and metro areas.
- The fitness note on census boundaries now also applies to results from the 98-10 tables the planner routes to (98-10-0004, -0005, -0020, -0022, -0058, -0060, -0061 and -0253).
- The chat demo shows what it is doing while it works: the seconds elapsed, the step it is on
  (planning, finding a tool, reading a source), and the answer as it is written, instead of a
  blank wait until the end. The page now reads `POST /api/chat/stream` (newline-delimited JSON:
  `tool` and `text` events, a `ping` every 10 s while quiet, then one `final` or `error`); the
  guards, limits, counts and answer are the same as `POST /api/chat`, which still works. The old
  note that the first question "can take up to a minute while the data server wakes" is gone: the
  server has been always on since the move to Azure.
- `statcan_census_profile_get_data` and `statcan_census_profile_search_geography` now say how slow
  StatCan's census service is (30 to 45 s for a data call and about 20 s for the first search at a
  level, measured 2026-11-16) and tell a model to make one call per geography level with
  everything it needs in it. A demo answer comparing Kelowna with BC and Canada made three data
  calls (two at one level) and spent about 95 s of its time waiting for this service.
- The chat demo's step budget is cut from 12 to 2 requests per question (`CHAT_MAX_TOOL_STEPS`,
  still set by environment variable). On the Anthropic path one request is not one model call:
  the MCP connector runs up to about 10 model steps inside it before it pauses the turn, so 12
  requests allowed about 120 steps for one question (a vague question made 17 tool calls over
  93 to 158 s) and 2 allow about 20. The second request is the last, and its system prompt now
  tells the model to stop calling tools and answer with what it has and say what is missing; if
  it still pauses or writes nothing, the visitor gets the step-limit message as before. The
  first request's prompt gains one sentence asking the model to put independent calls in the
  same step. The `openai` backend, where the app runs the loop and a round is one model call,
  has its own limit, `CHAT_MAX_TOOL_ROUNDS`, which keeps the old default of 12 (at most 12
  model steps); its last round gets the same wrap-up, and a tool call asked for in it is not
  run.
- The chat demo can turn on prompt caching with `CHAT_PROMPT_CACHE=1` (off by default, so the
  request is unchanged until it is set): the system prompt and the MCP toolset carry
  `cache_control: {"type": "ephemeral"}`, which caches the tool list and the prompt (about
  1,800 tokens, above Haiku 5.5's 512-token minimum). Cache reads and writes show as
  `cache_read` and `cache_write` under `tokens` in the chat's `/stats`, as before.
- The chat's `/stats` gains `per_answer`: for each answered question, how many requests to the
  model, tool calls and model steps it took, as p50, p95 and a histogram, also per UTC day
  under `by_day`. Counts only, like the rest of `/stats`: never a question, an answer, a tool's
  arguments or an address.
- `cimt_*`: a call with nothing cached is faster, about 4 s instead of about 10 s for `cimt_get_trade`. The static code-list files (commodities, countries, US states, provinces, units) now have their own rate limit of one request a second, apart from the REST service's one request every two seconds, which is unchanged. The lists load while the periods and the trade rows are fetched, instead of after them, and a call that fails cancels the lists still waiting. `cimt_get_top_partners` loads only the list it names partners from (countries or US states), not both.
- `cimt_*`: the code-list files are read as JSON once their trailing commas are removed, about three times faster than the regular expression used before (0.35 s against 1.1 s for a 16 MB list shaped like HS10), and a list over 1 MB is read in a worker thread, so it no longer holds up the server's other requests. A file that does not read as JSON falls back to the regular expression.
- `sdmx_get_data` and `sdmx_get_vector_data`: the SDMX data document is cached for an hour, as WDS vector data are; errors and empty answers are not cached. The status-code legend (WDS getCodeSets) and the table metadata behind the newer-data note are fetched alongside the data instead of after it. `provenance.cached` now says whether the data came from the cache.
- `ckan_search_datasets`: each result now names the division or custodian that
  owns the dataset (`owner_unit`) where its portal states one (Toronto's owner
  division, Yukon's custodian), and counts the resources whose rows
  `ckan_datastore_search` can query (`datastore_resources`; 0 means none, empty
  where the portal has no DataStore). Toronto publishes every dataset as "City of
  Toronto" and names the division only in `owner_division`, which no tool
  returned: in the Maple Test, answers to "which City division owns this dataset"
  said the portal names none, and an answer that stopped at the search result could
  not say whether the rows were queryable. `ckan_get_dataset` now also returns
  Toronto's `owner_division`, `owner_section`, `owner_unit` and `last_refreshed`
  under `extras`.
- `ckan_search_datasets`: each result now states the dataset's update frequency
  (`update_frequency`) where its portal publishes one: federal (in plain words),
  Ontario, Alberta, Québec, Northwest Territories, Yukon, Montréal, Toronto and
  Niagara. Before, it was only in `ckan_get_dataset`'s `extras`, and since the
  compact `search_tools` lines no tool's one-line description said where to find
  it: in the Maple Test, two answers in three to an Ontario question stopped at the
  search result and said the frequency was not given. The one-line descriptions of
  `ckan_search_datasets` and `ckan_get_dataset` now name the fields each returns.
- `cmhc_get_table_data`, its `flag_legend` and the CMHC fitness note now point to
  `cmhc_get_methodology` instead of the `docs://cmhc/rms-methodology` resource.
- **Breaking for clients that parse `search_tools`:** each tool found is now its `name`, a one-line `description` (the docstring's first paragraph, cut to its first sentence when long) and `arguments`, the input schema on one line (`{portal: "federal"|"on"|..., query?: str, lang?: "en"|"fr"}`; `?` marks an optional argument, and a list of more than about 140 characters of accepted values is cut to its first values and a count). Annotations stay only on a tool that is not read-only. `search_tools` takes `detail="full"` for the previous answer (whole description and `inputSchema`). Measured offline on ten queries: 12,675 characters against 57,743 (78% fewer). The Python, R and Julia clients still read `inputSchema`, so their search frame's input-schema column is empty against this server until they ask for `detail="full"`.
- `call_tool` with arguments that fail validation now ends its error with the tool's full input schema (`Full input schema of <tool>: {...}`, in French with `lang="fr"`), so a call built from the one-line signature can be fixed without searching again.
- Brief results (`call_tool`'s default) now shape catalogue and metadata tools too: `wds_get_cube_metadata`, `wds_search_cubes`, `ckan_search_datasets` and the other `ckan_*` metadata and list tools (not `ckan_datastore_search` or `ckan_read_resource`), `statcan_census_profile_search_geography`, `statcan_census_profile_search_characteristic`, the `statcan_geo_*` list and layer-detail tools and `statcan_daily_get_release_calendar`. The search tools among them used to keep their full format. A brief result of these keeps one language of a bilingual pair (`cube_title_en` or `_fr`, as `lang` asks), cuts notes, descriptions and footnotes over 200 characters to their first sentence (ending `...`, HTML tags removed), drops per-item tags, groups, StatCan subject and survey codes, a CKAN slug equal to the id and a machine name beside its display title, states once (`<list>_common`) a value every item of a list shares, and lists the first 10 members of a dimension of more than 30 (`members_shown`, with `member_count` the total) unless the call passed `dimension` or `member_query`. Identifiers, titles, dimension names with member counts, dates, licence and citation stay. Measured offline on 11 calls: 46,386 characters against 107,446 (57% fewer); `detail="full"` is unchanged.
- `wds_get_data_from_cube_coord` caches its data for an hour, as `wds_get_data_from_vectors` does (it was never cached). It fetches the table's metadata beside the data instead of after it, and a `transform` reads the series' frequency from that cached metadata instead of a separate `getSeriesInfoFromCubePidCoord` request, so a cold call waits for two rounds of requests instead of three or four.
- `wds_search_cubes` parses the table inventory and folds its titles once per fetched inventory instead of on every search (about 8,000 tables and 16,000 titles, about 245 ms per search on the hosted server, blocking other requests).
- `statcan_delta_list_tables`: the `detail` parameter is now `include_members`
  (same meaning: dimension members and correction notes for one `product_id`).
  `detail` is call_tool's argument for a brief or full result, and the server
  removes it from every data tool's arguments, so the old parameter could never
  be set and asking for members returned none. Pass `include_members=True`
  instead. A test now fails if any tool takes a parameter named `detail`.
- `boc_search_series` and `boc_search_groups` find the Bank of Canada's core
  inflation measures whatever the query adds or how it spells them: when no
  entry holds every word of the query, they read each hyphenated word run
  together ("CPI-X" as `CPIX`, "cpitrim"), then rank entries by the rarer query
  words they hold, and `provenance.coverage` says the result is that partial
  match. "CPI-trim inflation", "core inflation CPI-trim" and "CPI-trim
  year-over-year" returned nothing before; they now start with `CPI_TRIM`.
- `boc_search_groups` with "Banking and Financial Statistics" or "BFS" in the
  query searches only the groups named by a BFS table code (`A4_RATES_MONTHLY`,
  `C1_MONTHLY`, `E1_MONTHLY` and 82 more), since no group label names the
  publication.
- `statcan_surveys_search_surveys` matches a survey's acronym and whole words
  of its name: "IPPI" gives 2318 (Industrial Product Price Index), "RMPI" 2306,
  "LFS" 3701, "EICS" 4428, "SEPH" 2612, and the French "EPA", "IPMB" and "ECAE".
  Before, the query was a plain substring of the name, so "IPPI" found only the
  Coastwise Shipping Survey and "LFS" or "EICS" found nothing.
- `plan_query` routes questions on core inflation (CPI-trim, CPI-median,
  CPI-common, also table 18-10-0256-01), price levels across cities (the
  discontinued inter-city index, table 18-10-0003-01), hedonic quality
  adjustment (the CPI Reference Paper), Labour Force Survey definitions such
  as involuntary part-time (the Guide to the Labour Force Survey), the Bank of
  Canada's Banking and Financial Statistics, and IMDB survey ids (a new
  survey-metadata topic), in English and French.
- Docstring keywords so `search_tools` finds `boc_search_series` and
  `boc_search_groups` for core inflation and Banking and Financial Statistics,
  `statcan_surveys_search_surveys` for survey ids and acronyms, and
  `statcan_surveys_get_survey_metadata` for survey definitions, which names the
  survey guides that hold them.
- `eccc_query_items`: a query of `climate-normals`, `climate-monthly`,
  `climate-daily` or `climate-hourly` by station (`CLIMATE_IDENTIFIER`, `STN_ID` or
  `STATION_NAME`) that matches no row now says why in `note`, from
  `climate-stations`: whether such a station exists, its record dates, and whether
  it has that kind of data at all (`HAS_NORMALS_DATA`, `HAS_MONTHLY_SUMMARY`,
  `HAS_HOURLY_DATA`). A station with `HAS_NORMALS_DATA = N` has no published
  normals, and the note says to report that. In the Maple Test, a question on the
  1981-2010 normal of Toronto City Centre (opened 2009) got zero rows and an answer
  that the normal was "not in the data I could reach" rather than that none is
  published.
- `ircc_get_express_entry_round` without `draw_number` returns the latest
  round, as `ircc_get_latest_express_entry_round` does, instead of refusing
  the call (8 of its 16 calls on the hosted server by 2026-11-10 were errors).
- A server serving HTTP now imports every module and builds the search index at startup, before it opens its port, so the platform's probes keep traffic away until it is ready. Before, a module was imported on the event loop the first time one of its tools was called, which held every other request: the first StatCan call after a start took 12.7 s against 0.09 s afterwards. Startup takes longer instead (on a laptop, `/health` answered after 12-18 s against 4 s). `MAPLE_PRELOAD=0` turns it off, and `MAPLE_PRELOAD=1` turns it on for stdio, where it stays off by default so desktop clients start fast. The Docker image's health check now allows a 120 s start period.
- `search_tools` finds the StatCan tools for Labour Force Survey questions.
  "Labour Force Survey vector series unemployment" now ranks
  `wds_get_data_from_vectors` and `wds_search_cubes` second and third (before:
  neither in the top 20, behind ILO, World Bank and ABS tools), and "LFS
  headline unemployment rate Alberta latest month" ranks
  `statcan_indicators_get_indicators` first (before: fifth, behind ECB, ABS and
  Eurostat). The docstrings of `wds_search_cubes`, `wds_get_data_from_vectors`
  and `statcan_indicators_get_indicators` name the survey, in French too
  (« Enquête sur la population active », EPA). The discovery benchmark is
  unchanged except one French query that moved up.
- `statcan_indicators_get_indicators` lists Canada before the provinces. The
  feed's own order put Nunavut wholesale sales first in an unfiltered call and
  Prince Edward Island first for "unemployment rate".
- `plan_query`'s labour and inflation steps say what to pass to
  `statcan_indicators_get_indicators` (`query='unemployment rate'`,
  `query='consumer price index'`). Called without a query, the tool returned no
  Labour Force Survey row.
- The server instructions now tell agents that MapleStats data is for
  information only, and to say an answer is not investment, tax, legal or
  financial advice when it touches those decisions.
- The StatCan reference reader keeps a downloaded PDF's bytes in the shared file
  cache for 3 hours, so a second call (another language, or the OCR of its
  scanned pages) does not download the file again.
- `plan_query`: a plan leaves out steps the question does not need: Borealis, the 2001-2016 census
  archive and the boundary maps unless the question asks for them; Alberta's dashboard unless the
  question is about Alberta; occupation, wage, methods and Toronto building-score steps unless the
  question uses their words; an Edmonton rent question no longer lists Edmonton Police, Transit
  and EPCOR; a permit, licence, inspection or planning question that names a city lists only that
  city's (or its province's) records. The plan's output is not larger on average than before.
- `wds_get_series_as_of` and `plan_query` name the 16 tables that have revision history
  (12-10-0163, 14-10-0220, 14-10-0223, 16-10-0012, 16-10-0013, 18-10-0256, 20-10-0003,
  20-10-0056, 20-10-0067, 20-10-0076, 34-10-0035, 34-10-0036, 36-10-0018, 36-10-0103,
  36-10-0104, 36-10-0434), so a model asks for a vintage only on those; the live chat
  demo's 21 `wds_get_series_as_of` calls all failed because the table had none.
- The README, website, agent skill, registry and ChatGPT listing descriptions now lead with provenance: each figure's citation, quality flags and licence, the not-published route, `check_answer` and `reproduce_code`, and the Maple Test result as a percentage. The server instructions now ask agents to keep StatCan quality flags with a value and to pass on the licence when the user will reuse the data.
- `statcan_delta_list_real_time_tables`: the three tables WDS does not serve
  now carry `bulk_csv_url` and `last_reference_period` (2025-05, 2025-05 and
  2024-08, from the zips' metadata files), and the notes say that only the
  metadata and vector routes are unavailable, that the series ended, and that
  the CSVs are very large and not read row by row by this server.
- Website: the home page says plainly that MapleStats is an MCP server an agent
  calls, not a data portal, and that it keeps no copy of the data. The benchmarks
  page states its limits first (the maintainer wrote and graded the questions;
  half are on sources other servers do not cover), gives the core-question range
  beside the headline score, and adds a section on the independent test planned
  next. The FAQ and the connect page say a local copy has no limit of its own.
- Website: the worked examples were captured again from the live sources.
- `sdmx_get_data`, `sdmx_get_vector_data`, `sdmx_get_structure` and
  `sdmx_get_key_for_dimension`: when StatCan's SDMX service answers with its
  captcha (every request since 2026-11-18 from the networks checked), they read
  the same series and codes from WDS and say so in provenance. A key that
  covers more than 300 series is refused with the dimension to narrow.
- `statcan_daily_get_releases`: with `subject="all"`, reads the latest releases
  from The Daily's release archive when its RSS feed answers with the captcha.
- `reproduce_code` writes scripts only where a script can work: StatCan's Web
  Data Service. `wds_get_data_from_cube_coord` (without a transform) and the
  other `wds_` tools now fetch their series through WDS instead of downloading
  the whole table's zip. For a service StatCan blocks (SDMX, CIMT, The Daily's
  RSS feeds, catalogue pages, www12) and for full-table zips, it returns no
  script and says why. R scripts no longer use `get_cansim()`; the {cansim}
  vector functions stay.
- Scripts that download a StatCan file that still works (PUMF and LODE zips,
  the Delta File) stop with a plain message if StatCan answers with its captcha.
- `statcan_daily_get_release_calendar`: with `upcoming_only=False` the history now
  includes every past Daily release matching the query (`kind: "daily_release"`,
  from the full archive), not only key indicators and catalogue products. In the
  Maple Test, "when were the provisional poverty estimates for 2025 released"
  searched the calendar's history and found nothing, though The Daily released them
  on 2026-11-04.
- `wds_get_cube_metadata`: `release_time` now says it is the table's latest release
  or revision, not when a reference period was first published, and points to
  `statcan_daily_search_archive` for release dates. An answer gave a table's
  November revision date as the date its year was first published (in May).
- `statcan_reference_search_documents` and `statcan_surveys_get_survey_metadata`
  say that their results hold titles, descriptions or metadata only, and point
  to `statcan_reference_get_section_text` for a guide's text.
- Errors from StatCan's blocked catalogue and publication pages now point to
  ODESI on Borealis (`borealis_odesi_search_datasets`), which lists StatCan's
  public use microdata files, and say that PUMF zips still download.
- The FAQ and README explain StatCan's bot check, what still works and what
  MapleStats does about it; the FAQ no longer says a blocked source always
  returns an error, since a dated last good copy can come back instead.
- Server instructions, Statistics Canada entry: each prefix now names what an
  agent would route on. `wds_` adds revision history (`wds_get_series_as_of`);
  `sdmx_space_` names the shared space's contents (interprovincial trade, rural,
  PCEIP education, Quality of Life); `rdaas_` adds concordances;
  `statcan_indicators_` gets a description; `statcan_pumf_` says it computes
  weighted tables (`statcan_pumf_tabulate`); `statcan_geo_` names the spatial
  layers (deprivation, housing need, roads) next to the census boundaries, and
  under `MAPLE_GIS=0` drops "census boundaries", whose tools that profile hides.
- Requests to `www150.statcan.gc.ca` (WDS, SDMX, CIMT) through the shared HTTP
  helpers keep their connection open between calls; a retry still goes out on
  a fresh connection so it can reach another backend. Measured from the hosted
  container on 2026-11-09: median 20 ms per request instead of 109 ms.
- StatCan WDS data results: a percentage change, or a contribution to one, in a
  table "at annual rates" now gets a note that it is the change from the
  previous quarter or month, not an annualized rate. 36-10-0104's "Chained
  (2017) dollars percentage change" for GDP was 0.8 in 2026-Q2, which is
  2,524,127 / 2,503,604 - 1. The note names the table's annualized member when
  there is one ("Contributions to percent change, annualized").
- StatCan WDS data results: a contribution to percent change on a "Less:" line
  or one of its children (36-10-0104's "Less: imports of goods and services")
  now gets a note that StatCan publishes it with the sign of the line's own
  change, so it is subtracted when adding components up to the total. WDS sends
  +0.364 (annualized) for 2026-Q2 while imports rose, and GDP's 3.316 is reached
  only with it subtracted.
- `wds_search_cubes`: a keyword search lists active tables before archived ones
  (each group still in table-number order). Results were in table-number order, so
  "job vacancy" showed four inactive tables ahead of the current monthly ones and
  the seasonally adjusted 14-10-0432 ninth of 13; in the Maple Test one answer to
  the August job vacancy rate used the unadjusted 14-10-0371. A listing with no
  query keeps the inventory's order.

### Fixed

- `ab_economic_list_tables` reads the StatCan table number before a `_SQL` or
  `_stage` suffix (`JobVacanciesQuaterly_14100398_SQL` is 14100398). Seven-digit
  endings, which the dashboard truncated, are still left empty.
- `arcgis_hub_query_feature_layer` with `return_geometry=True`: a result over the 200,000-byte response budget had its polygons cut, not its rows. On real layers (Ontario GeoHub, Manitoba and Niagara Region, 2026-11-17) every vertex first lost its second coordinate and then each ring was cut to its first part, so the shapes returned were not valid polygons. The budget now drops whole rows, as it already did for the other geometry tools, and `provenance.limits` says how many rows were kept (for example "the first 3 of 5 items in `rows`"). The budget itself is unchanged. As for `statcan_geo_query_layer`, a single row larger than the budget still comes back whole rather than empty.
- `wds_get_data_from_cube_coord` (and the other WDS results with a ready citation): a cell of a table without vectors, such as the 98-10 census tables, cited "Vector v0". The citation now names the table alone: `Statistics Canada. Table 98-10-0061-01, <title>. Released 2023-03-29.`
- The chat demo no longer doubts its own earlier answers in a follow-up. A conversation sends the
  model only the text of its earlier replies, not the data lookups behind them, so on the live demo
  a CMHC rent question asked after a census question added "my earlier figures were not retrieved
  from Statistics Canada, treat them as unverified" to a correct, cited answer. The system prompt
  now says earlier replies were built from tool results fetched at the time.
- `check_answer` names both mistakes when a figure is in the table's scale
  (thousands) and from the newer period. Alberta employment cited as 2660
  persons for 2026-09 is 2,659.9 thousand, the 2026-10 value; it was reported
  only as a wrong value.
- CKAN DataStore queries can filter by a column that is not in the requested
  output fields. Unknown filter columns are still checked against the full schema.
- Python, R and Julia clients: `search_tools` (`ms_search_tools` in R) asks the server for `detail="full"`, so its `input_schema` column holds each tool's input schema again instead of `{}` against the compact search. The frame gains an `arguments` column, the one-line signature, filled with `detail="brief"`; the column a response does not carry is null (`NA`, `missing`). Against a server older than the compact search, which rejects `detail`, the clients repeat the search without it. The test fixtures are re-recorded against the hosted server.
- `cmhc_get_table_data`: the total row of a cross-tab table (one row per
  province or centre) came back with an empty `period`, because CMHC's CSV
  export leaves that row's label cell blank. It is now labelled with the
  requested geography's name ("Canada", or the province for a centre
  breakdown), like every other row is with its own.
- `cmhc_list_metropolitan_areas` searched by `name` now cites the province page
  the match came from (Edmonton: `MetsByProvince/48`). Before, the result named
  the `{province_id}` template, and `reproduce_code` fell back to whichever of
  the 13 parallel province requests finished last: an Edmonton lookup cited
  Saskatchewan's page (`/47`).
- `cmhc_get_table_data` dropped the period a table refers to. CMHC states it on
  the line under the export's title ("October 2025", "January 1990 to September
  2026"), and a cross-tab's rows are provinces or centres, so the values came
  back undated. The result now has a top-level `reference_period`, in CMHC's
  words, and a `citation` line that carries it. `provenance.as_of` is set to the
  first of the latest month when the period names a month. Brief mode keeps all
  three.
- A Rental Market Survey table fetched without a `dwelling_type_desc_en` filter
  is CMHC's combined row and apartment figure (Edmonton's 2025 average rent:
  $1,493, against $1,464 for apartments only), and nothing in the result said
  so. `applied_filters` now includes CMHC's own defaults, `default_filters` names
  the ones CMHC chose, and `filter_notes` gives, for each filter, the value
  applied and the other values that can be passed.
- `cmhc_get_table_data` refused `column_field="Bedroom Type"` on "% Change of
  Average Rent", although "Average Rent ($)" accepts it: that table has a single
  column breakdown, so HMIP lists no column labels for it. The label is now
  accepted there when the table's own title names it, a column code HMIP lists
  only in a link (`RENTQUARTILE`) is accepted as given, and a wrong label is
  refused with the valid column and row labels and their codes listed
  separately.
- `cmhc_get_table_data` refused field codes that are words, such as Core Housing
  Need's `column_field="HouseholdType"` and `row_field="Province"`, even though
  `cmhc_get_table_options` lists exactly those codes. It treated only numbers and
  `TIMESERIES` as codes and looked anything else up as a label. A value is now
  matched against the table's own codes first (in any case, sent in HMIP's
  spelling), then against its labels.
- `wds_get_data_from_vectors` and `wds_get_data_by_reference_period_range`
  with a `transform` or `frequency` sent one request per vector before
  checking the 300-vector limit. The limit is checked first.
- Daily and weekly series aggregated to a lower frequency (Bank of Canada,
  StatCan) lost a complete last or first period when the observations sit
  more than four days from its edge, as weekly Wednesday data do. The
  tolerance now follows the spacing of the observations.
- `statcan_reference_` searches, `statcan_surveys_search_rdc_holdings`,
  `statcan_surveys_search_rtra_datasets` and `statcan_daily_get_releases`
  kept a page that could not be parsed (a maintenance notice answered with
  HTTP 200) in the cache, so they failed for up to a day after StatCan
  recovered. Such a page is no longer cached. The Daily tools also treat an
  HTTP 406 or 409 as an error, not as the page.
- RDaaS tools let a reply that is not JSON out as an untyped error; it is now
  an upstream error.
- `sdmx_get_structure` reported "no such table" for any WDS fault; only a
  table that does not exist says so now.
- `statcan_pumf_tabulate` lost value labels when the data and the codebook
  write a code differently (`01` and `1`).
- `statcan_lode_list_files` failed when one file's link was dead; that file
  now comes back with no size and a note.
- `statcan_census_profile_search_geography`,
  `statcan_census_profile_search_characteristic` and
  `statcan_sdg_search_indicators` ignore accents: "montreal" finds
  "Montréal". The SDG search also labelled every result as cached.
- `statcan_census_profile_archive_get_download_link`: the description said
  only CSV and TAB are covered; 2016 also offers IVT and XML.
- `telecom_prices` tables: a data row whose values all fall between 1990 and
  2100 was read as a year header, dropping the row and mislabelling the rows
  after it.
- `cer_query_file` ignored `start` and `end` on a file with no date or year
  column; it now says so.
- `electricity_quebec_get_facility_flows`: an `end` given as a date alone
  dropped that day's hours after midnight.
- `check_answer` read "per thousand" and "pour mille" as a scale of 1,000,
  and rejected a typeset minus sign ("−3.1") or accounting parentheses as
  not a number.
- `reproduce_code` on a `calc_` tool or `check_answer` wrote a script for an
  unrelated metadata request; it now declines. Generated Julia filters
  matched empty cells as the text "missing", and a NUL character in an
  argument broke generated Python and R scripts.
- CKAN, ArcGIS Hub and Socrata searches and queries: two different requests
  could share one cached answer when an argument held a colon.
- A source with its own licence terms whose file sits on a statcan.gc.ca URL
  (the transit agency list) was labelled with the Statistics Canada licence
  and `commercial_use` "allowed".
- CER and GC InfoBase CSV files with a trailing comma on a data row failed
  with a shape error.
- WFS sources: a blank error text from the server raised an untyped error.
- Python client: a server-sent-events body holding U+2028 or U+0085 inside
  JSON text failed to parse.
- `gazette`, `cihi` and CMHC data-table tools let a malformed XML feed or
  sitemap out as an untyped error (and `gazette` kept the bad feed cached for
  an hour); it is now an upstream error and is not cached.
- `tc_recalls`: a `make` or `model` of only dots (`..`) was normalised out of
  the request path, returning every recall; it is rejected.
- `earthquakes` search: `event_id` with any other filter silently ignored the
  filter; the combination is refused.
- `abs_get_data` dropped the series' unit multiplier, so a value in thousands
  read as units; `unit_multiplier` now carries it.
- `bc_environment`: an impossible date (`2024-13`, `2024-02-31`) passed as a
  bound and silently matched the wrong rows or raised an untyped error; it is
  rejected.
- `oeb_query_dataset`: `year=202` matched 2020 to 2029 by prefix; `year` must
  be a four-digit year.
- `drivebc` events: a `bbox` missed a road segment crossing the box with no
  vertex inside it.
- `cwfis_get_fire_danger` no longer says a point in Canada is outside the grid
  when the fire season has ended there. Outside the season regions drop off the
  national fire danger map (on 2026-11-10 it covered Ottawa but not Kelowna,
  Edmonton or Whitehorse); the error now says so, and that no current rating
  does not mean no risk.
- The CMHC docs said a `-` cell is a counted zero and that `++` means not applicable; CMHC defines `-` as no units in the universe for the category and `++` as a rent change not statistically different from zero.
- A tool whose module failed to import on the server now answers
  `[module_unavailable]`, naming the module and the import error, instead of
  `Unknown tool: 'call_tool'`, and `/stats` counts it under that code.
- `ckan_get_dataset` on the `federal` portal (open.canada.ca) now returns the portal's own dataset fields in `extras`, which were all dropped before: update `frequency` with a plain-words `frequency_label` (English or French), `date_published`, `date_modified`, `portal_release_date`, `time_period_coverage_start` and `_end`, `org_title_at_publication`, `jurisdiction`, `subject`, `audience`, `collection`, `data_series_name`, `data_series_issue_identification`, `program_page_url` and `maintainer_email`, plus each resource's `date_published`. The fields are kept in brief results.
- CKAN `extras` now read bare `{"en", "fr"}` dicts in the requested language (English when that translation is blank), shorten midnight timestamps ("2017-09-07 00:00:00") to the date, and leave out the year-1 placeholder date some records carry.
- Several readers checked a download's size only after the whole body was in
  memory, or had no cap at all. `get_raw` now takes `max_bytes`: a declared
  Content-Length over it is refused unread and a body that outgrows it is cut
  off mid-stream. The existing caps are unchanged; they now apply before the
  read in `cbsa_tariff` (the Access zip), `fed` (the release zips), the CBSA
  border wait times file, `competition_bureau` pages, the ECB structure,
  dataflow and series files, and the CIPO data dictionary.
  `ourcommons` pages, XML and CSV files (16 MB) and `dfo_landings` CSV files
  (40 MB) had no cap and now have one.
- `transit_*` feeds: a deflate bomb inside one 4 MB range of a feed's
  `stop_times.txt` was inflated whole (about 4 GB) before the 1 GB scan limit
  was checked; the limit now applies while inflating. A host that ignored a
  `Range` request and answered 200 with the whole feed had that feed read into
  memory before the status was checked; it is no longer read. Redirects of
  feed links are now checked like the other remote ZIP readers (same site or a
  known file host, never plain http, an IP address or `localhost`).
- `statcan_lode_*` previews: a host that answered a `Range` request with 200
  and the whole archive (up to 1.67 GB) had it read into memory before the
  status was checked. It is no longer read, and a range answer longer than the
  range asked for is an error.
- `ised_ip_horizons_get_dictionary`: the dictionary ZIP's workbook was inflated
  whole whatever its size, so a 5 MB ZIP could hold gigabytes. The workbook is
  capped at 20 MB inflated, the limit `remote_zip.read_member` puts on codebooks.
- `cbsa_tariff` only follows an Access zip link on `www.cbsa-asfc.gc.ca` over
  https; an absolute link to another host on the edition page is ignored.
  `dfo_landings` only downloads catalogue links on `api-proxy.edh-cde.dfo-mpo.gc.ca`,
  and reads a file with a byte Windows-1252 leaves undefined (0x81) instead of
  failing on it.
- `fed_*` parses a release in the file-parsing pool instead of a thread of the
  default executor that DNS lookups share, so a 127 MB XML parse no longer
  holds up name resolution.
- Nine readers opened `.xlsx` workbooks with openpyxl directly and skipped the
  unpacked-size check that the other readers apply (it refuses a workbook whose
  ZIP parts unpack past 400 MB in all, or 32 MB for a part openpyxl loads whole,
  before any of it is read). A small crafted file could hold a parsing worker for
  tens of seconds. The check now covers the Manitoba and Saskatchewan election
  results (`elections_provincial_*`), the historical federal results
  (`elections_results_*`), `finance_canada_*` fiscal tables, the CIPO data
  dictionary (`ised_ip_horizons_get_dictionary`), the NFD dictionary
  (`nfd_describe_table`, which still answers without it), `nl_stats_read_file`,
  the OEB workbooks (`oeb_*`) and the telecom price workbooks (`telecom_prices_*`).
- `ircc_*`, `isc_*`, `elections_financial_returns_*` and the Saskatchewan and
  British Columbia election files decoded UTF-8 and then strict Windows-1252, so a
  file with one of the five bytes Windows-1252 leaves undefined (0x81, 0x8d,
  0x8f, 0x90, 0x9d) failed with a decoding error. They now fall back to latin-1
  as the other CSV readers do. `phac_infobase_*` does the same when a table's
  declared encoding fails.
- CSV files read through the shared CSV reader (CER, GC InfoBase, CDC, CGC,
  NFD, Yukon, elections results) are read as UTF-16 when they start with a
  UTF-16 byte-order mark; they were read as Windows-1252, which gave text full
  of NUL characters and column names that matched nothing.
- A CSV with a quote left open (the rest of the file becomes one field) failed
  with a bare `_csv.Error`; the shared CSV reader and `phac_infobase_*` now
  raise an upstream error that says so.
- XML that declares entities (the "billion laughs" expansion) is refused by
  defusedxml before anything is expanded, but four readers caught only the
  parser's `ParseError`, so the refusal reached the client as an untyped error.
  `ourcommons_*` (as "returned no XML"), `statcan_delta_*` (codeset and metadata
  files) and the StatCan SDMX tools now report it like any unreadable XML, and
  `oeb_*` XML files that are malformed or declare a DTD are an upstream error.
- `statcan_delta_*` parsed the metadata XML of a Delta File (up to 80 MB) on the
  server's event loop, and `recalls_*` decoded and read its open-data JSON file
  (up to 64 MB) there too, so every other request waited for seconds while either
  ran. Both now parse in the file-parsing pool. `statcan_cimt_*` code lists moved
  from a thread of the default executor, which DNS lookups share, to the same pool.
- `statcan_surveys_get_survey_metadata` with `lang="fr"`: `status` and `frequency` were always empty, because the French record labels them "Statut" and "Fréquence".
- `statcan_indicators_get_indicators` says when an indicator has no level.
  StatCan's own feeds (`ind-all.json`, `ind-econ.json`, `ind-hp.json`) send
  `value` as an empty string for some indicators and fill only `growth`:
  checked on 2026-11-16, 119 of 2,378 indicators in `all`, 26 of 230 in
  `economic` and 3 of 116 in `homepage`, among them the Consumer Price Index
  (`growth` "3.1%", 12-month change), its components, the price indexes and
  real GDP. The empty text is upstream, not a parsing gap, but nothing said so
  and a reader could take the empty `value` for a missing answer. Now
  `provenance.limits` names the indicators of the result whose `value` is empty
  (in English or French), says that only `growth` is given, and points to the
  series behind them (`source_table`, with `wds_get_cube_metadata` and
  `wds_get_data_from_cube_coord`, or `wds_get_data_from_vectors`; `v41690973`
  for the all-items CPI of Canada). `value` is still a plain string, so the
  output shape is unchanged; the tool's other notes in `limits` now end with a
  full stop, like the other tools' notes.
- `pmra_search_products` and `pmra_get_product`: the English product extract is now read
  by column name, so a column Health Canada inserts before `Current / Historical` can no
  longer shift status, ingredient or registrant values. A header that has the known first
  column but lacks one of the 16 known names is refused. The French extract and the other
  extracts are still read by position over the leading columns.
- `arcgis_hub_get_dataset`: Kamloops' Photo Grid layer advertises CSV, shapefile,
  GeoJSON and KML exports that all answered HTTP 404 (2026-11-16). The tool now returns
  no links for that one layer and points to `arcgis_hub_query_feature_layer`.
- `ons_get_series` without `dataset` now reads the dataset ONS released most
  recently, not the first search hit. ONS search began ranking PGDP (last
  released 2018) first for IHYQ, so a request for 2025 quarters found nothing.
  The other datasets are still listed in `other_datasets`.
- The modules smoke test reads AER's and CWFIS's `note` with `.get()`: brief
  results leave out a null field.
- `plan_query` leaves one city's tools out of a plan for other places. A
  question about rents in Edmonton and Calgary listed RentSafeTO and Toronto's
  short-term rentals, and one about restaurant inspections in Ottawa started
  with Toronto's DineSafe. Toronto, Edmonton (`eps_`, `ets_`, `epcor_`) and
  Vancouver tools stay when the question names that city, its province, or no
  place.
- `pmra_search_products` and `pmra_get_product`: every call
  failed with "the product extract has 18 columns, expected 16" since Health Canada added
  two columns (active ingredient concentration and CAS number) to the end of the product
  extract. The first 16 columns are unchanged, so extra trailing columns are now ignored;
  a header with fewer columns is still refused.
- `reproduce_code`: for an SDMX call with a transform and an `end_period`, the generated
  R, Python and Julia now stop on the last day of `end_period`, as the tool does
  (`end_period="2024"` on a monthly series keeps 2024-12; the scripts stopped at 2024-01).
- `aer_*` ST98 and `cihi_*` workbook readers now check a workbook's declared unpacked size
  before loading it, as the other `.xlsx` readers do.
- `.xlsx` size limit: the 32 MB per-part cap now applies only to the parts openpyxl loads
  whole (shared strings, styles, workbook, theme). A large embedded image or pivot cache no
  longer fails with a misleading "unpacks to ... XML" error; the total cap is unchanged.
- `electricity_alberta_monthly_summary`: a month AESO has not published (or whose page has
  no readable table) is remembered as missing for 5 minutes, so a range holding a
  never-published month no longer re-requests it on every call; a late-posted month is
  still picked up within minutes.
- `wds_get_full_table_download` no longer refuses the three real-time vintage
  tables 16-10-0118, 16-10-0119 and 20-10-0019 as unknown tables. They are
  missing from WDS's table inventory and metadata, but their full-table CSV zips
  exist (122, 134 and 270 MB; one row per vintage in the `Release` column), and
  the link is returned.
- `reproduce_code` no longer replays an arbitrary request for a tool that fans
  out over ids. When a tool made several requests to one endpoint that differ
  only in an id or a year (13 provinces' lists, one CSV per year) and its
  result's URL names none of them, `reproduce_code` fell back to the last
  request recorded, which depends on the order the parallel requests started in
  and so changed from run to run. It now returns no script and a note: "This
  result combines N requests to one endpoint family (...), so a script cannot
  say which one to repeat. Call the tool again with an argument that selects
  one of them, then reproduce that call." (also in French). A result that names
  one of the requests, one request to the endpoint, and paging through one
  endpoint behave as before.
- `bc_lobbyists_search_registrations`, `bc_lobbyists_search_activity_reports`
  and `bc_lobbyists_summarize_activity`: a `client` name no longer returns, along
  with the clients it names, every record that has no client number. A client
  number is compared only when `client` is all digits.
- `bc_env_get_snow_readings` and `bc_env_get_streamflow`: an `end` earlier than
  the current season (snow) or water year (streamflow) with no `start` no longer
  reads only the current file and answers with an empty series, in the
  streamflow case with a note blaming the station id. The call is now refused
  with a message that asks for `start`, since reading the archives from their
  first row would stop at the byte cap and return the oldest readings, not those
  nearest `end`. A call with `start` is unchanged.
- `bc_env_get_snow_station_data` and `bc_env_get_snow_readings`: with
  `lang='fr'`, the error for a bad station id or variable now shows the value
  received instead of the literal text `{station!r}` or `{variable!r}`.
- `ab_economic_get_data`: a filter column named `table` is refused with a
  message saying the name is reserved. It used to replace the validated table
  name in the request while the result still reported the table asked for.
- `electricity_alberta_get_pool_price`, `electricity_ontario_get_hourly_demand`,
  `electricity_ontario_get_supply_by_fuel`, `electricity_quebec_get_demand`,
  `electricity_quebec_get_generation` and `electricity_quebec_get_trade`: with
  only an `end_date`, they now return the last `limit` rows up to that date
  instead of the earliest rows of the window, which left out the end date's own
  hours. A call with both dates, or with only a `start_date`, is unchanged.
- `electricity_alberta_get_monthly_summary`: a month whose page AESO has not
  posted yet (or whose page cannot be read) is no longer remembered as "not
  published" for six hours. The next call asks AESO again, so a month appears
  as soon as the page is up.
- `electricity_ontario_get_hoep_history`: with no `year`, the default is now
  2025, the last year of the HOEP series, rather than last calendar year. From
  2027 the old default fell outside the allowed range and the call failed.
- `eccc_query_items`: a `sortby` with several keys, such as
  `STATION_NAME,-LATITUDE`, is no longer refused as one unknown property name;
  each key is checked on its own.
- `hc_drug_search_products`: a blank `schedule` or `atc` no longer counts as a
  filter. A call with only a blank value is refused ("give at least one"), where
  it used to return the whole product table as matches.
- `hc_nhp_search_products`: `query` and `company` now find names and holders
  whose accented letters differ in case from the text typed, such as
  `échinacée` for "Échinacée Plus". The search reported no match before.
- `ons_get_series` and `ons_get_indicator`: `start_period` and `end_period`
  are now compared as dates, so a bound written in another form than the
  series' periods filters correctly. Before, `start_period="2026-07"` on a
  quarterly series kept `2026-Q1` and `2026-Q2`, `start_period="2026-Q3"` on a
  monthly series dropped every 2026 month and ended in "no values", and
  `end_period="2026-03"` on a quarterly series dropped `2026-Q1`. A period is
  kept when it overlaps the window, so a month bound keeps the quarter that
  contains it. A month that does not exist (`2026-13`) is now refused as not
  a period.
- `oeb_list_datasets`, `oeb_describe_dataset` and `oeb_query_dataset`: a
  degraded answer from www.oeb.ca (a listing page with no datasets, or an open
  data page with no yearbook links) is no longer cached, so one bad answer no
  longer fails every call for the next six hours. A listing whose pager still
  has a next page after the page limit now fails with an upstream error
  instead of being cached as the whole catalogue.
- `transit_get_route_summary`: a trip whose first stop departs at `00:00:00`
  (with a blank arrival time) is no longer left out of the directions, the
  hourly counts and the first and last departures while `trips_on_date` still
  counted it.
- `nrcan_geo_search_names`: `radius_km` is rounded up to the whole kilometre
  the place-name service takes, not to the nearest (`0.4` and `2.5` were
  searched as 1 and 2 km, so places between 2 and 2.5 km were missed). When
  the radius is rounded, the result's limits say which radius was searched.
- `nl_stats_read_file`: a date-only Excel cell now reads as `2026-01-01`
  rather than `2026-01-01 00:00:00`; cells that carry a time keep it.
- `socrata_query_dataset_rows` and `opendatasoft_vancouver_query_records`: two
  queries whose free-text parameters differ only in where a `:` falls (for
  example `select="a"`, `where="b:c"` and `select="a:b"`, `where="c"`) no
  longer share a cache entry, so one is no longer answered with the other's
  cached rows.
- `sdmx_get_data`: with a transform, `end_period` now keeps the whole end period.
  `end_period="2024"` on a monthly series cut the transformed points and the
  observations at 2024-01; it now keeps through 2024-12 (and `"2024-Q1"` keeps
  January to March).
- `sdmx_get_data`: the note that the latest periods are not published ("..")
  now sees the last published period, as `wds_` results do. A ".." gap inside
  or at the start of a series was reported as the latest periods being
  unpublished.
- `statcan_pumf_` codebooks: a Stata value-label set attached to several
  variables (`label values q1 yn`, `label values q2 yn`) now labels every one
  of them, not only the first.
- `reproduce_code` for `statcan_indicators_get_indicators`: the scripts now keep
  the rows the tool keeps. They require every meaningful query word in the
  title in any order (with the tool's alternatives, such as "inflation" for
  "consumer price index"), read a province named in the query, and map a place
  name, abbreviation or SGC code in `geo_code` to the feed's own code. Before,
  `"unemployment rate Alberta"` gave an empty table, `geo_code=48` matched
  nothing and `geo_code="AB"` failed; the Julia and Excel Power Query scripts
  also failed to read the nested title. The scripts compare titles with their
  accents, which the tool ignores, and their notes say so.
- `reproduce_code`: a blank word filter no longer produces a script with an
  empty filter (a syntax error in Python and Stata, an empty condition in
  Power Query). The IRCC Express Entry `program` filter is now matched as one
  phrase across the round's name and program, as the tool matches it, not word
  by word.
- `check_answer`: a Statistics Canada outage while re-reading a figure is now a
  "not re-read" note, not "No value is published", "not a StatCan series" or
  "cannot be computed". When the table's metadata does not answer, a note says
  its geography, seasonal adjustment and unit were not checked, instead of
  skipping them silently.
- `check_answer`: a Bank of Canada figure cited for a year, quarter or month of
  a daily rate now matches the period's average or total, as StatCan figures
  do. A correct annual average was flagged and the fix said to use the last
  day's value.
- HTTP transport: a client over the per-client rate limit no longer holds up
  everyone else. Its 429 response used to be sent while the limiter's shared
  lock was held, so a client slow to read that response stalled the rate
  check of every other request until it did.
- `statcan_pumf_tabulate`: a table with bootstrap standard errors (EICS 2024,
  CSWC 2024-2025) downloads the survey's ZIP once instead of twice. The data
  file and the bootstrap weights are now extracted from the same download.
- Hosted server: one module that fails to import no longer stops the startup
  preload. The other modules still load before the port opens and the
  `search_tools` index is still built; the broken module is logged and its
  tools say it failed to load.
- A tool whose module failed to import now fails at once on every later call,
  with the same `[module_unavailable]` error. Each call used to re-run the
  whole import on the server's event loop before failing, holding up every
  other request meanwhile. A module whose resources or prompts fail to import
  is remembered the same way, and its tools are reported as unavailable.
- Tools that read published CSV files (CER, GC InfoBase and others) no longer
  hold up the server while a large file is parsed. Decoding and splitting a
  file of up to 40 MB now runs in the file-parsing pool, where Excel files
  were already parsed.
- Error codes and fix hints now follow the error a tool actually raised. An
  invalid-argument error raised while handling an outage was coded
  `[upstream_unavailable]` with a "the source is down, retry" hint, and
  counted under that code in `/stats`; it is now `[invalid_input]`.
- `boc_get_observations` with a `transform` (`diff`, `pct_change` and the
  other changes) on a daily series no longer fails with a `ValueError` when
  Valet returns no observations for the dates asked (for example a
  `start_date` after the newest row). It now returns the series with no
  transformed points.
- `wds_get_changed_series_list` and `wds_get_changed_cube_list` no longer fail
  when WDS sends an explicit `null` for an entry's `vectorId`, `coordinate` or
  `releaseTime`: a null becomes `0` for the vector id and an empty string for
  the others, as an absent field already did.
- `calc_rank` and `calc_cagr` now work on bimonthly StatCan series (six
  periods a year, WDS frequency code 7). Before, every `period`, `start` or
  `end` was refused with "give a period of that frequency", which no form
  could satisfy. Write a month (`2025-04`): it names the two-month period that
  contains it (March and April, labelled `2025-03`). Any other form for a
  bimonthly series (a year, a quarter, a day) is still refused.
- Website: Open Alberta and the City of Toronto's portal were each listed, and
  counted, twice among the sources: once as a CKAN catalogue and once for the
  tools that read the same publisher. Each now has one row.
- Website: the yield-curve chart ended with the month of its capture, averaged
  over only part of that month. It now ends with the last full month, and the
  home page names it.
- Website and README: the census wording no longer reads as a contradiction.
  The removed items are the 2006-2016 census data tables and the 2016 Census
  Profile service; the archive tools only list the links to the 2001-2016 Census
  Profile bulk files, now labelled as such.
- `cmhc_get_table_data`: `table_name` no longer carries the trailing spaces CMHC
  pads some table names with (for example "Historical Average Rents by Bedroom
  Type  "); the name is stripped where it is read from the portal, so it and the
  `citation` agree.
- `jobbank_get_wages`: `provenance.coverage` now says how many of the published
  cells are economic regions that repeat their province's wage
  (`estimate_geography` "provincial"), so "3 with a published wage" for NOC 21211
  in Alberta no longer reads as three separate estimates when Edmonton repeats
  Alberta's wage and only Alberta and Calgary are distinct. `published_count`
  keeps its meaning (cells with a published wage), and its schema description
  now says it includes those repeats.
- `plan_query`: a province's own tools (`bc_transit_*`, `drivebc_*`, `bc_env_*`,
  `bc_lobbyists_*`, `ab_wildfire_*`, `aer_*`) no longer appear in the plan for a
  question that names only places in other provinces: "transit alerts in
  Calgary" listed BC Transit and DriveBC. Each city the planner knows is now
  mapped to its province (`places.CITY_PROVINCES`). The tools stay when the
  question names no place, names the province or one of its cities, or names a
  place whose province is not on record.
- A SoQL query that Socrata rejects now says why. An aggregate without a
  `group` used to fail with a message cut off inside the dataset's internal
  column list ("SELECT `permitnum`, `statuscurrent`, ..."), which read like a
  complaint about unrelated columns. The error now gives Socrata's own reason
  and code ("Column 'permittype' is not in group by
  (query.soql.column-not-in-group-bys)") with a hint: list the other selected
  columns in `group`, or, for an unknown column, use the `field_name` values
  from `socrata_get_dataset`.
- `reproduce_code` for a grouped `socrata_query_dataset_rows` call now carries
  `$group` and `$having` into the script's URL, so the script returns the same
  grouped counts as the tool instead of raw rows.
- A Cloudflare challenge no longer counts toward opening a host's circuit
  breaker (it still shows in `/stats`). StatCan challenges SDMX and CIMT on
  www150 while WDS on the same host answers, so a few blocked calls in a row
  used to refuse every WDS tool for a minute.
- `statcan_surveys_*`, `statcan_reference_*`: Cloudflare's bot challenge on
  www150.statcan.gc.ca (every automated request since at least 2026-11-17) is
  reported as the typed "unavailable, do not answer from memory" error, like the
  other StatCan modules, instead of "returned HTTP 403, retry once". These were the
  only two modules reading through `get_with_retry`, which hands a 403 back unread.
  `statcan_surveys_search_surveys` now falls back to IMDB's alphabetical index on
  www23, which still answers, so survey search works during the challenge; before,
  the bare 403 skipped that fallback and the tool failed.
- `statcan_daily_search_archive`: the query matched only as one phrase, so "gross
  domestic product by industry provinces" missed "Gross domestic product by
  industry: Provinces and territories", and a year in the query missed a release
  whose year is its reference period. Every word of the query now has to appear in
  the title or reference period, in any order, accents ignored, with question words
  ("when did", "publish") and short connecting words left out. When no release
  holds every word, the releases matching the most words come back with a `note`
  saying so (at least half of the words, and two).
- `statcan_reference_get_section_text` and `statcan_reference_get_publication`
  read the bilingual pages of 15-203-X (Provincial Gross Domestic Product by
  Industry), printed with English and French side by side, a column at a time,
  and keep only the column in `lang`: pages 188 to 196 (the gross output and
  selected factor incomes approaches) now read as clean English, or as clean
  French with `lang="fr"`, instead of lines of both interleaved with accented
  words split ("constitu ées"). Such a page is laid out again with pypdf's
  layout mode to find the gutter; a table across the page stays as it was, and
  one-column PDFs are read as before. The result says how many pages had a
  column dropped. Extracting all 277 pages takes about 4 s longer (13 s
  instead of 9 s, measured on a busy machine).
- PDF section headings: a table's labels and wrapped cells ("Vanity
  Industries", "NFLD. - T.-N.", "Government Business Total") are no longer
  taken for headings, since a heading must now be followed by running text;
  headings with one word in lower case ("Approach based on Selected Factor
  Incomes", "Perspective on the use of the Income and Expenditure Accounts")
  and, on two-column pages, French headings in sentence case are.
- A query whose words are stems ("gross" is searched as "gros") now gets its
  phrase bonus, counted five times at most, so the "Gross Output Approach"
  heading on page 192 of 15-203-X ranks above the statistical tables that repeat
  "gross output" in every row.
- 13-017-X's 2008 edition links the PDF of the whole edition from its side menu
  only; it is now found (`pdf_url`). When a query reads the 40-page cap of an
  edition with more pages than that and such a PDF, the PDF (one download,
  every page) is searched too: matches on pages already read stay cited by
  their HTML page, the others by their PDF page (`#page=N`). The provenance
  says so. Queries that stop early are unchanged ("supplementary labour
  income" reads 5 pages, "provincial allocation" about 30).
- `statcan_reference_get_section_text`'s description no longer says a query
  searches every page of the edition; it says up to 40 pages, then the whole
  PDF where there is one.
- `statcan_reference_search_documents`, `statcan_reference_search_analysis` and
  `statcan_reference_search_data` no longer fail with "missing #ndm-results" when a
  search matches nothing. StatCan's catalogue answers a zero-match search with a
  "found no results" page that has no results list; that page is now an empty result,
  and `provenance.limits` explains that every word of the keyword must match and
  suggests fewer or broader words.
- `sdmx_get_data` now says which requested members came back with no series. A key
  such as Ontario and Canada by mortgage interest cost in table 18-10-0004-01 used to
  return the Canada series alone, with no sign that Ontario was dropped;
  `provenance.limits` now names each missing member (or each missing combination when
  several members per dimension are crossed). A key that matches no series at all is
  a NotFound that names the members asked for, flags ids the table does not have,
  says which members the combination is published for (mortgage interest cost: Canada
  only), and points to `sdmx_get_structure` to check the available members.
- StatCan WDS data results: a series whose latest periods are ".." (status 1,
  "not available for a specific reference period") now gets a note naming those
  periods and saying StatCan has not published them, instead of only the status
  text on each null value. Only trailing periods count, since rows before a
  series starts are ".." too. For 36-10-0711's current-dollar "All industries"
  series, ".." for 2024 and 2025 in every province and territory while the
  chained-dollar series has both years, the note points to 36-10-0222-01, which
  publishes current-price GDP for those years at market prices rather than basic
  prices.
- StatCan WDS data results: an unadjusted series in a table whose title says
  "seasonally adjusted" (14-10-0287, "seasonally adjusted and trend-cycle") now
  gets a note naming its own Data type member ("Unadjusted"), since the title is
  in every citation. A "Trend-cycle" series gets a note that it is a smoothed
  version of the seasonally adjusted one, which is the headline.

### Security

- `statcan_pumf_tabulate` checked that `url` is a Statistics Canada ZIP link
  only after its first request, so any HTTPS URL was fetched once. The check
  now runs before any request, as it already did for the other PUMF tools.
- `statcan_lode_preview_member` capped the compressed bytes it read but not
  what they inflate to; a small, highly compressed member could fill memory.
  It now stops at 64 MB inflated and reports the preview as partial.
- File tools that take `header_row` (CKAN, Alberta, ECCC Datamart, NWT)
  reject a value above 1,000 before reading; a huge value used to hold the
  whole sheet in memory first.
- ArcGIS service links read from a portal catalogue are checked by host, not
  by a substring: an IP address, `localhost`, a link with credentials, or
  `/rest/services/` only in the query string is refused.
- `statcan_pumf_tabulate`: the microdata download now checks every redirect
  like the PUMF listing and codebook reads do, and refuses with an error a
  redirect to plain http, an IP address, localhost, or a host that is neither
  the publisher's own site nor a known file host. It used to follow a
  redirect to any host.
- Excel workbooks whose ZIP parts unpack to more XML than the server will load
  (400 MB in all, or 32 MB for a part read whole, such as the shared strings)
  are refused before they are opened, with an error that says to download the
  file from the portal instead. A small crafted file could otherwise hold a
  parsing worker for tens of seconds where no time limit could stop it.
- The error a caller sees when a module fails to load gives the exception type
  and a message with server file paths removed; the full text stays in the
  server log.
- Python scripts from `reproduce_code` now identify themselves as "MapleStats MCP
  reproduction script" with the project's address, instead of a browser-like
  User-Agent (`Mozilla/5.0 (compatible; research script)`). No MapleStats code
  poses as a web browser. The old value is kept, unused, in
  `reproduce/render.py` as a record.

## [0.5.0] - 2026-11-08

The largest release so far: 457 tools in 89 modules (399 in 78 for 0.4.8). New international comparators (OECD, Eurostat, ILOSTAT, UK ONS, ABS, Federal Reserve Board, ECB), Bank of Canada survey and projection tools, cross-series `calc_` tools, R, Python and Julia clients, Alberta energy (AER ST98, AESO) and fisheries (DFO) data, City of Toronto tools, StatCan Daily release tables, and LFS standard errors and CVs with SAS, SPSS and Stata files in PUMF tabulation. The hosted server now offers PUMF tabulation. No tool from 0.4.8 was removed.

### Added

- `ab_wildfire_get_municipal_fires`: wildfires that Alberta municipalities report
  outside the Forest Protection Area, from the two municipal layers of Alberta
  Wildfire's status map: status, hectares, start date, the local government with
  its fire line and website, mutual aid zone and location, filtered by state,
  municipality, date or distance from a point.
- Australian Bureau of Statistics module, `abs_` (4 tools): `abs_get_indicator` gives eight
  headline Australian series (CPI and trimmed-mean inflation, unemployment, participation
  and employment-to-population rates, quarterly GDP growth, Wage Price Index growth,
  population growth), each naming the Statistics Canada table to pair with;
  `abs_search_datasets`, `abs_describe_dataset` and `abs_get_data` reach any of the ABS's
  1,228 datasets by SDMX key as tidy rows. CC BY 4.0, no key (the ABS removed Data API keys
  in November 2024).
- `aer_st98_list_tables` and `aer_st98_get_table`: AER's ST98 Alberta Energy
  Outlook, from the executive-summary data workbook of each edition (2022 to
  2026; a new edition linked on the ST98 page is picked up without a release).
  Reserves and resources, WTI, WCS and Henry Hub prices, capital expenditure,
  primary energy production, demand and removals, crude oil and bitumen supply,
  bitumen upgrading and drilling, as tidy rows (series, year or month or item,
  value, unit, edition) with AER's ten-year forecast flagged (`forecast` is true
  from the edition year on) and estimated years marked from AER's own notes.
  Checked against the reports: the 2026 workbook gives 16 007 PJ of primary
  energy production in 2025 and 18 503 PJ in 2035, the 2025 workbook 16 969 PJ
  (base case) and 16 723 PJ (tariff case) in 2034. AER's copyright terms apply
  (non-commercial reproduction with attribution), as for ST1 and ST3.
- Alberta electricity from the AESO's public Energy Trading System reports
  (ets.aeso.ca, keyless; the keyed api.aeso.ca is not used), four tools:
  `electricity_alberta_get_pool_price` (hourly pool price, 30-day rolling
  average and Alberta Internal Load since 1999),
  `electricity_alberta_get_daily_pool_price` (daily, on-peak and off-peak
  averages, up to a year per call), `electricity_alberta_get_monthly_summary`
  (the Pool Monthly Summary since 1999) and
  `electricity_alberta_get_supply_demand` (current load, generation by fuel,
  interchange and assets). AESO's terms allow non-commercial use only: every
  result carries them in `provenance.licence`, `commercial_use: not_allowed`
  and a `commercial_use_notice`.
- `skills/maplestats/SKILL.md`: a portable instruction file (Agent Skills
  format) that teaches Claude Code, Codex, Cursor and similar agents to use
  MapleStats well: start with `plan_query`, ask for latest periods, report
  seasonally adjusted monthly headlines, read `context` and caveats, cite the
  table, vector, period and release date, run `check_answer`, offer
  `reproduce_code`, and handle unpublished figures and error codes. The README
  and the Connect page link to it.
- `arcgis_hub_*`: the City of Nanaimo's GIS Open Data Portal (`portal="nanaimo"`,
  gisdata.nanaimo.ca, 86 feature layers), under the Open Government Licence -
  Nanaimo. Whitehorse (terms bar commercial use) and the District of North
  Vancouver's GEOweb (no catalogue API) were checked and are recorded as not built.
- `bc_transit_*` (3 tools): BC Transit real-time GTFS feeds for the 12 systems
  `transit_*` already schedules (Victoria, Kelowna, Kamloops, Nanaimo and eight
  more), with the same `bct_<system>` keys. `bc_transit_get_vehicle_positions`
  gives live bus positions with occupancy, `bc_transit_get_stop_predictions`
  predicted departures with delays and cancelled trips flagged, and
  `bc_transit_get_service_alerts` detours and stop closures. BC Transit Open
  Data Terms of Use in `provenance.licence`.
- Bank of Canada surveys and projections, found without a Valet group name:
  `boc_get_business_outlook` (Business Outlook Survey: the BOS, activity and price
  indicators, balances of opinion and firms' inflation expectations),
  `boc_get_consumer_expectations` (Canadian Survey of Consumer Expectations: inflation
  expectations at 1, 2 and 5 years, wages, job probabilities, spending, interest
  rates), `boc_get_mpr_projection` (the Monetary Policy Report's quarterly projection
  for Canada, contributions to GDP growth and global growth, latest or named Report)
  and `boc_get_staff_projections` (staff economic projections by vintage, with
  forecast quarters marked). Each finds the newest quarter, Report or vintage from
  Valet's live inventory and returns one row per value with its unit and period, plus
  the publication's month, page and chart groups. `plan_query` routes questions about
  expectations and forecasts ("what do businesses expect for inflation", "Bank of
  Canada GDP forecast") to them.
- `boc_get_group` returns the group's page `link`.
- Calculations across series, done by MapleStats with the formula shown instead of by
  the assistant: `calc_ratio` divides one StatCan or Bank of Canada series by another,
  period by period, after applying StatCan's scale factors (a province's share of
  national employment, rent over income with `frequency='annual'`); `calc_rank` ranks
  places for one period, from a list of series or a table coordinate with `*` at the
  dimension to rank across, with ties sharing a rank; `calc_cagr` gives the compound
  annual growth between two periods, with the number of years; `calc_count_changes`
  counts and lists the times a series moved in a window, such as the Bank of Canada's
  policy rate decisions (Valet `V39079`). Every result carries each input's citation
  (table, vector, release or retrieval date) and the values used. Series of different
  frequencies are refused unless `frequency` and `aggregation` convert both; an index
  divided by another unit, current by constant dollars, a ranking across units and the
  compound growth of a rate are refused with the fix.
- The chat demo serves `/stats`: how each question ended (answered, refused and by which
  limit, failed), billed model tokens by kind, model and tool calls with the tools by
  name, the model's stop reasons, the turn number of each question, the p50 and p95 time
  to an answer, the same per UTC day, and how much of today's question and token limits
  is used. It keeps no questions, answers, tool arguments or addresses. With
  `CHAT_USAGE_STATS_FILE` the counts are kept in a file across restarts (the Azure
  deploy mounts the `chat/` folder of the server's file storage for it);
  `CHAT_USAGE_STATS=0` turns the route off.
- `GET /.well-known/openai-apps-challenge` on the HTTP server answers with the
  token in `MAPLE_OPENAI_APPS_CHALLENGE` as plain text, without a bearer
  token, for OpenAI's plugin domain verification; unset, it answers 404.
- A terms of service page on the website (`terms.html`, English and French),
  linked from the footer.
- `distribution/chatgpt/`: the ChatGPT app directory package (`plugin.json`
  with five positive and three negative review test cases, `mcp.json`), a ZIP
  builder, a live checker for the test cases and the demo video script.
- `ckan_*`: Niagara Open Data (`portal="niagara"`, niagaraopendata.ca), the regional
  CKAN catalogue of Niagara Region, its municipalities and Brock University (546
  datasets, DataStore row queries included). Each publisher has its own Open
  Government Licence 2.0. The site had answered with a Cloudflare challenge on
  2026-11-03; its API answered every call on 2026-11-08.
- `statcan_daily_get_release_tables`: reads the tables published inside a Daily
  release (`t003a-eng.htm` and, before 2014, `t131206a003-eng.htm`) as tidy rows,
  with the values as first published, before later revisions: the free source of
  first estimates for surveys with no real-time table, such as the Labour Force
  Survey. Each row has its heading group (a province), parent rows, row, column,
  unit, the cell as published and as a number; each table its title, units,
  notes, sources and CSV link. `tables`, `search` and `limit` (500 by default,
  5,000 at most) keep responses bounded, and `truncated` says when rows were left
  out. Releases from 2012 on, in English and French.
- `statcan_daily_get_article`: new `release_tables` field listing the release's own
  tables (number, title, page).
- `dfo_landings_*` (2 tools): Fisheries and Oceans Canada commercial fisheries
  landings from open.canada.ca (Open Government Licence - Canada, commercial
  use allowed). `dfo_landings_get_landings` returns tidy rows (year, province
  or territory, species group, species, quantity in tonnes, value in dollars,
  suppressed and total flags) for sea fisheries 1990-2024 and freshwater
  fisheries 1990-2019, in English or French; `dfo_landings_list_tables` lists
  the years and files.
- European Central Bank Data Portal as a euro area comparator (`ecb_`, 5 tools),
  over the ECB's SDMX 2.1 API, no key. `ecb_get_indicator` gives thirteen
  headline series (the deposit facility, main refinancing and marginal lending
  rates, €STR, the euro in Canadian and US dollars, euro area HICP inflation,
  M3, household loans, mortgage rates and the 10-year yield), each with the
  Bank of Canada or Statistics Canada series to set beside it;
  `ecb_list_datasets`, `ecb_describe_dataset`, `ecb_search_series` and
  `ecb_get_series` reach any series of the ECB's 105 datasets by SDMX key.
  Rows are tidy (date, value, unit, frequency, series id). Free reuse,
  commercial included, with "Source: ECB statistics".
- Eurostat module (`eurostat_`, 4 tools), keyless: compare the EU, the euro area
  and member states on twelve headline indicators (GDP growth, GDP per capita in
  PPS, HICP inflation, unemployment, employment rate, house prices, government
  debt and deficit, exports and imports) with the Canadian series to pair with;
  search Eurostat's datasets and tables by title or code in English or French;
  describe a dataset's dimensions, codes and status flags; and get any dataset as
  tidy rows (geo, time, unit, value, flag), with EU27, euro area and country-name
  shortcuts and flags such as provisional, estimated and break in series decoded.
- US Federal Reserve Board releases as comparators for Canada (`fed_`, 5 tools),
  read from each release's complete XML file, no key: H.15 interest rates,
  policy rates, H.10/G.5 exchange rates, G.17 industrial production and
  capacity utilization, H.6 money stock, G.19 consumer credit, household debt
  service ratios, H.8, H.4.1, commercial paper, G.20, charge-off and
  delinquency rates, SLOOS and SCOOS. `fed_get_indicator` gives fifteen
  headline series (the federal funds rate, 2- and 10-year Treasury yields, the
  Canadian dollar per US dollar, industrial production and others), each with
  the Bank of Canada or Statistics Canada series to set beside it;
  `fed_search_series`, `fed_describe_release` and `fed_get_series` reach any
  other series. Rows are tidy (date, value, unit, frequency, series id). The
  module does not use the Data Download Program, which the Board is retiring.
  The planner now answers US interest rate, Treasury yield, dollar, industrial
  production and money questions with a Federal Reserve plan.
- ILOSTAT module, `ilo_` (4 tools): `ilo_compare_countries` puts Canada beside the G7 or
  other countries on 13 internationally comparable labour indicators from the
  International Labour Organization (unemployment, youth unemployment, participation,
  employment-to-population, LU3 underutilisation, NEET, weekly hours, temporary
  employees, monthly earnings and minimum wage in PPP dollars, and the ILO modelled
  estimates of unemployment, labour income share and output per hour), by sex and, for
  survey series, quarterly or monthly; `ilo_search_datasets`, `ilo_describe_dataset` and
  `ilo_get_data` reach any of ILOSTAT's 1,215 datasets by SDMX key as tidy rows, in
  English or French. CC BY 4.0, no key.
- A Julia client, `clients/julia/` (`MapleStats.jl`, not registered yet): `search_tools`,
  `plan_query`, `call_tool`, `get_data` (a DataFrame with `citation`, `provenance` and
  `left_out` in its metadata) and `reproduce_code` over the hosted `/mcp` endpoint,
  using HTTP.jl. Its row rule is `reproduce_workbook`'s. Design in `docs/clients.md`.
- OECD Data Explorer module, `oecd_` (4 tools): `oecd_compare_countries` puts Canada
  beside the G7 or other OECD countries on 16 preset indicators (Economic Outlook
  projections, GDP per hour worked, productivity growth, GDP per capita, unit labour
  costs, PPPs, tax-to-GDP, real house prices, price-to-income and price-to-rent ratios,
  the composite leading indicator); `oecd_search_datasets`, `oecd_describe_dataset`
  and `oecd_get_data` reach any of the OECD's 1,552 dataflows by SDMX key as tidy rows.
  The module keeps to the OECD's limit of 60 data downloads an hour (at most 50, cached)
  and flags datasets whose metadata point to third-party owners.
- UK Office for National Statistics module, `ons_` (3 tools): `ons_get_indicator` gives 15
  headline UK series (CPI, CPIH, core and RPI inflation, quarterly, annual and monthly GDP
  growth, unemployment, employment and inactivity rates, regular and total pay growth,
  vacancies, public sector net debt, retail sales volume), each naming the Statistics
  Canada table to pair with and how the definitions differ; `ons_search_series` and
  `ons_get_series` reach any ONS time series by its id (CDID). Open Government Licence
  v3.0, no key.
- The planner answers UK questions about prices, output, jobs, pay and public debt with
  the new `united_kingdom` topic instead of calling them out of scope.
- `ourcommons_list_expenditure_reports`, `ourcommons_get_member_expenditures` and
  `ourcommons_get_member_expenditure_details`: the House of Commons' quarterly
  Members' Expenditures Reports from 2020-2021 Q2, in English and French. Spending
  per MP on staff salaries, travel, hospitality and contracts, filtered by name,
  riding or caucus and sorted by any category, and one MP's itemized trips,
  hospitality events and contracts.
- `statcan_pumf_tabulate`: standard errors and CVs for the Labour Force Survey PUMF
  (71M0001X), which ships no bootstrap weights. The server builds the calibrated
  Poisson bootstrap that the LFS PUMF User Guide 2025 prescribes (sections 6.1 and
  6.2, Appendix A): 1,000 replicate weights calibrated to the 220 province, age group
  and gender domains of Appendix B, with a fixed seed so a table repeats exactly. It
  works for totals, shares and means. On the October 2026 file, unemployment by
  province matches Table 14-10-0287 and the standard errors fall within 0% to 15% of
  the published ones.
- `statcan_pumf_tabulate`: each cell has a new `quality` field: acceptable, marginal
  or unacceptable, per the LFS guide's Table 5 (5 or more respondents; CV under 15%,
  15% to 35%, above 35%). Cells are flagged, not suppressed. The field is null where
  a guide's rule has not been checked.
- `statcan_pumf_tabulate` and `statcan_pumf_get_codebook` read SAS (`.sas7bdat`), SPSS
  (`.sav`, `.zsav`) and Stata (`.dta`) data files when a ZIP has no CSV or
  fixed-width file, such as the Canada's Core Public Infrastructure Survey PUMF
  (34-25-0001, 2020 and 2022). With no codebook file in the ZIP, the variables come
  from the data file itself. The file is converted once, in chunks, to a cached CSV.
  The new dependency is `pyreadstat` (Apache-2.0, over the MIT ReadStat library),
  because DuckDB 2.0 has no reader for these formats. On the 86 MB CCPI 2022 file the
  first table took 31 s with a 194 MB peak process memory, and later tables took 4 s.
- A Python client, `clients/python/` (`maplestats`, not on PyPI yet): `search_tools`,
  `plan_query`, `call_tool`, `get_data` (a polars frame with citation and provenance)
  and `reproduce_code` over the hosted `/mcp` endpoint, with no MCP SDK. Its row rule
  is `reproduce_workbook`'s, and `tests/test_client_tidy_parity.py` keeps the two equal.
  Design in `docs/clients.md`.
- An R client, `clients/r/` (`maplestats`, not on CRAN yet): `ms_search_tools()`,
  `ms_plan_query()`, `ms_call_tool()`, `ms_get_data()` (a tibble with `citation`,
  `provenance` and `left_out` attributes) and `ms_reproduce_code()` over the hosted
  `/mcp` endpoint, using httr2. Its row rule is `reproduce_workbook`'s. Design in
  `docs/clients.md`.
- `toronto_*` (5 tools): City of Toronto open data from the portal's DataStore
  tables, as tidy rows with the dataset citation and the Open Government Licence
  – Toronto. `toronto_get_neighbourhood_profile` gives one of the 140
  neighbourhoods' census indicators (2016, 2011, 2006, 2001) beside the city
  total; `toronto_get_apartment_evaluations` and
  `toronto_summarize_apartment_scores` read RentSafeTO apartment building scores
  by building, ward or property type; `toronto_summarize_short_term_rentals`
  counts registered short-term rentals by ward, property type or FSA;
  `toronto_search_dinesafe` searches DineSafe restaurant inspections.
- `docs/examples/toronto/`: a worked example (RentSafeTO scores by neighbourhood
  beside the 2016 renter share) with a script that re-fetches the data.
- `MAPLE_USAGE_STATS_FILE`: the `/stats` call counts (per tool and per UTC day) can be
  kept in a JSON file, read at startup and saved every minute and on exit, so a deploy
  or restart no longer starts them from zero. Processes sharing the file add their
  counts together, which keeps the calls served by both revisions during a rollout.
  The hosted Azure server keeps it on its file share at `/data/usage/stats.json`;
  `docker-compose.yml` uses a named volume.

### Changed

- The public endpoint (`https://mcp.maplestats.danielstats.io/mcp`) now offers
  `statcan_pumf_tabulate`. It runs on 1 vCPU and 2 GiB instead of 0.5 vCPU and 1 GiB,
  and keeps downloaded microdata files on its Azure file share (at most 5 GB), so only
  the first table from a file waits for the download. Tool calls there may run 230 s
  (`MAPLE_TOOL_TIMEOUT_SECONDS`) instead of 120 s, just under Container Apps' 240 s
  ingress limit. The
  README, the Connect, FAQ and StatCan pages no longer say the tool is off there. The
  Render backup keeps it off.
- `search_tools` with `MAPLE_SEARCH=hybrid` (the optional semantic prototype, off by default):
  a query that names a tool, a tool family, a StatCan table number or a vector is now ranked by
  BM25 and the identifier boosts alone, as in the default mode. Fused with the embedding, such
  queries ranked a wrong tool first more often (identifier probes R@1 0.79 to 0.69). The default
  `search_tools` is unchanged. Phase 2 re-measured on 2026-11-07 (gate still not met) in
  `tests/discovery_benchmark/phase2.md`; Phases 3 and 4 proposed in `docs/discovery-phases-3-4.md`.
- `statcan_indicators_get_indicators`: every word of `query` must appear in the title,
  in any order and ignoring accents, instead of the whole query as one phrase; "CPI" and
  "inflation" find the Consumer Price Index and "GDP" finds gross domestic product.
  `geo_code` also takes a province name or abbreviation ("AB", "Alberta", "Québec"), and
  a place named in `query` ("unemployment rate Alberta") filters by it when `geo_code` is
  not given. A `limit` above 300 is lowered to 300 and noted instead of failing. When
  nothing matches, `provenance.limits` says why: the geographies the indicator is
  published for, or titles holding some of the words.
- `call_tool` runs a tool whose name a client changed only by a namespace, case or
  separator (`maplestats.wds_get_data_from_vectors`, `WDS-GET-DATA-FROM-VECTORS`), and an
  unknown name's error suggests up to three close tool names. A misspelled name is never
  run. `/stats` counts such a call under the tool it ran.
- Website: the OECD, Eurostat, World Bank and BIS modules have their own group, International
  comparators, on the Sources and Tools pages instead of sitting under federal and national
  sources, and the About page counts them separately. The Connect page shows how to install
  the R, Python and Julia clients and links the agent skill file from the hosted-server
  section, which now says the maintainer pays for it and that a tool call can run 230 s.
  `llms.txt` lists the skill file.
- `ckan_read_resource` and `ckan_describe_resource` now give the precise reason
  they refuse Toronto's files: the portal's robots.txt disallows
  `/dataset/*/resource/*/download/*` for automated agents (the API stays
  allowed). `plan_query` sends Toronto restaurant inspection questions to
  `toronto_search_dinesafe`, whose table answers again after the HTTP 500
  errors of 2026-10-27.
- The `/stats` per-day counts are now kept for 400 days, not 90.
- `wds_get_data_from_vectors`, `wds_get_data_by_reference_period_range` and
  `wds_get_data_from_cube_coord` ask StatCan's independent requests together instead of
  one after another: the data and the code legend at once, the series information and
  each table's metadata beside them, and several tables' metadata at the same time. A
  cold call for three vectors went from about 3.0 s to 1.3 s (live, 2026-11-06); the
  hosted server's median for `wds_get_data_from_vectors` was 6.4 s. Series information is
  now cached, so a `transform` no longer asks for it twice or again on every repeat.

### Fixed

- The AER licence text now links AER's current copyright page
  (aer.ca/copyright-and-disclaimer; the old address answers a redirect).
- Tool time limit: a call made through `call_tool` (every HTTP client's path) that ran
  out of time waiting on a publisher was reported as the server's own slow work;
  nested calls now share one count of pending requests. A deadline that falls in a
  retry's backoff, a Retry-After wait or a publisher's rate-limit wait, within 35 s of
  the last request, also counts as waiting on the source.
- `/stats`: two processes saving the counts at once (old and new replica during a
  deploy) no longer lose one's counts on Linux: the read-add-replace runs under an
  advisory lock.
- `oecd_` inflation preset: where a country publishes both, the national CPI is kept
  over the harmonised index.
- ISED corporations: the landing-page link points to the current federal corporation
  search page (the old page answers 404).
- Python client: `citations()` runs in linear time (a 200-series result took 87 s).
- `statcan_daily_get_article`: negative numbers in the text are whole again. StatCan
  wraps the sign and first digit in a separate element, and the text came out with
  a space inside the number ("( -1 37,000)" for -137,000 in the January 2018 Labour
  Force Survey release). A Unicode minus is now written "-", and screen-reader
  labels such as "Catalogue number" stay separate from the number that follows.
- `statcan_pumf_tabulate`: queries run on two DuckDB threads. On a many-core machine
  with `MAPLE_DUCKDB_MEMORY_LIMIT` set, DuckDB's default thread count ran out of memory
  on the Census 2021 individuals file (384MB limit) and on the EICS 2024 bootstrap join
  (384MB and 512MB); two threads finish both inside 384MB.
- `nrcan_energy_use_get_table`: Comprehensive Energy Use Database titles read
  "Residential Sector - Alberta - Table 1: ..." instead of the glued
  "Residential SectorAlberta1Table 1: ...". The database now runs to 2023 and
  the tools return it (no year bound in the client); the docstrings say so and
  explain page=0 (2000 and the latest six years) and page=1. oee.nrcan.gc.ca
  answers again, so the live smoke test runs these tools and reads a 2023 table.
- `electricity_quebec_get_trade`: the latest hours fill `limit` again when Hydro-Québec
  publishes exports more than 12 hours late. On 2026-11-07 the lag reached 14 hours,
  and a request for the latest 3 or 6 hours returned fewer; 36 extra hours are now
  fetched before the unpublished ones are dropped.
- `reproduce_code` and `reproduce_workbook`: when the tool being reproduced fails, the
  error keeps that tool's code. An outage of open.canada.ca on 2026-11-07 came back as
  `[invalid_input]`, which tells an agent to change its arguments; it is now
  `[upstream_unavailable]` (retry later), and likewise for `[not_found]`,
  `[upstream_error]` and `[data_locked]`.
- `/stats`: a usage-stats file that exists but cannot be read for a moment (a network
  share's transient error) is no longer treated as missing, so a save can no longer
  replace the saved history with only the latest counts.
- Tool time limit: a call that runs out of time while waiting on a publisher is still
  `[upstream_unavailable]` (retry later), but one that runs out while the server is
  computing (a large tabulation or join) is now `[invalid_input]`, asking for a
  narrower request, since retrying it unchanged would time out again.
- `ourcommons_` expenditures: a blank amount in a member's report is returned as
  missing (`null`), not 0, and sorts last; totals add the amounts reported.
- `electricity_quebec_get_trade`: a `limit` near the maximum is filled too when
  Hydro-Québec publishes late (the extra hours are no longer capped).
- Website: the home page's square counted 48 federal publishers while the Sources section
  counted 49 federal and national sources, because the two CRA sources shared the short name
  "CRA". Each now has its own name, and the site build stops if two national sources share one.
- `ilo_`: ILOSTAT answers an IIS "403 Access is denied" page now and then (seen on
  2026-11-08 from three networks, including the hosted server). That page is now
  `[upstream_unavailable]` (retry later), and describing or comparing a dataset
  falls back to the dataflow's own definition when the full dataflow list is
  refused, so `ilo_compare_countries` keeps working.
- A tool call that runs past the server's time limit (120 s by default) now carries the
  `[upstream_unavailable]` code and the "retry in a minute" fix, as a request timeout
  does. It was coded `[error]`, so a slow `tc_recalls_search` on 2026-11-07 failed the
  live smoke test instead of being skipped as an outage.
- Tool errors: an upstream HTTP 5xx now carries the `[upstream_unavailable]` code
  and the "source is down or slow, retry in a minute" fix, for every source. About
  80 call sites raised a 5xx as a plain upstream error, so a Borealis outage on
  2026-11-05 (`borealis_*`, `elections_results_get_historical`) told agents the
  source had answered with an error. A 4xx or an unexpected response is unchanged.

### Security

- `plan_query` reads at most the first 2,000 characters of a question. The planner
  runs on the event loop and its time grew faster than the length (13.5 s at
  400,000 characters, minutes at 1 MB), so one oversized question under the 2 MB
  body cap stalled every request on a hosted server, health checks included.
- `wds_query_series` workers ask the kernel to kill them first if the container
  runs out of memory, so a runaway query fails on its own instead of taking the
  server, and every caller's session, down with it.

## [0.4.8] - 2026-11-05

### Added

- `statcan_daily_get_release_calendar` and `statcan_daily_get_upcoming_releases` say what
  is known when nothing scheduled matches: `not_scheduled` gives the same release's last
  dates (the provincial and territorial economic accounts came out on 2025-11-06,
  2024-11-07 and 2023-11-08), any release of it already scheduled (the 2025 accounts on
  2026-11-05), and an estimate from the usual gap, labelled as an estimate and never as a
  date Statistics Canada announced.

### Changed

- The chat demo has its own address, `https://chat.maplestats.danielstats.io`, and the website links there.
- The chat demo moves to Azure Container Apps (Canada Central), next to the MCP server, so it no longer sleeps between visitors. It still runs Claude Haiku 5.5, now at medium effort with up to 4,000 output tokens per model call and 12 tool steps per answer (were low, 2,000 and 8), so questions that need several lookups finish more often. The page now lists disclaimers above the conversation: answers can be wrong, MapleStats is not affiliated with Statistics Canada or any government agency, answers are not advice, questions go to Anthropic, and the demo is rate-limited.
- The website's chat demo links (home page, connect and privacy pages, in English and French) now open the Azure-hosted chat, which does not sleep. The Render copy stays up as an unadvertised backup.
- A date-range request that ends before the newest published data now says so: `provenance.limits` opens with "Newer data exist", the series' last period and release date, today's date, and the argument that returns the latest values. Agents were choosing date ranges from an out-of-date sense of today (2024 windows in November 2026) and reporting those values as current. Covers `wds_get_data_by_reference_period_range`, `sdmx_get_data`, `sdmx_get_vector_data`, `boc_get_observations`, `boc_get_group_observations` and `ab_economic_get_data`. For the Bank of Canada, a range ending before today makes one extra cached `recent=1` request.
- The server instructions, `search_tools` and `plan_query`'s guidance now tell agents to fetch the values with these tools rather than stopping at a table number and answering from a web search or memory, and to ask for the latest periods rather than a date range.
- The Docker image now sets `MAPLE_REQUIRE_AUTH=1`: it listens on every
  interface, so it refuses to start without `MAPLE_AUTH_TOKEN` unless a
  deployment opts out with `MAPLE_REQUIRE_AUTH=0` (the public Render and Azure
  deployments do).
- Docker images are pushed and deployed to Azure only after CI passes on main,
  from the commit CI tested. Before, they were built on the same push as CI
  and deployed even when the tests failed.
- `wds_get_data_from_vectors` refuses more than 3,000 periods, or more than
  60,000 observations in total (vectors times `latest_n`), instead of returning
  hundreds of MB inline; `wds_get_full_table_download` covers larger requests.
- `fcac_search_bank_accounts` refuses `max_monthly_fee` and
  `sort="monthly_fee"` for savings accounts, whose search results carry no fee.
  Before, the filter dropped every account and reported none matching.
- `search_tools` results leave out each tool's title and, for a read-only tool, its
  annotations: about 12% less text in every search result, which an assistant re-reads on
  each later turn. A tool that is not read-only keeps its annotations.
- The server instructions and `search_tools` say plainly that the tools it finds run
  through `call_tool`: in the Maple Test, a third of answers tried to call a found tool
  by its own name, and each attempt cost a turn.
- Website copy pass, in English and French. The home page has a plainer opening and new claim headings, and the chat demo now sits right under the hero with a one-line notice (the chat page keeps the full terms). The Statistics Canada post is about a quarter of its old length and less technical. The Connect page is tighter, and its Claude, ChatGPT and Microsoft 365 Copilot steps and its environment-variable table fold away; a link to one of them opens it. The Tools lede and the Contribute steps are simpler.
- The About page links OpenMCP to its repository (`opendatafyi/openmcp`), and the footer says the project is not affiliated with any government or institution; its line about the hosted server's privacy is gone (the Privacy page keeps it).
- The Contribute page and the README add uptime, Pyright and licence badges.

### Fixed

- `wds_query_series` errors no longer show a Windows path that starts with a single
  backslash (`\.duckdb\extensions\...`); it is replaced by `<path>` like any other path.
- The release calendars ignore words that only ask the question ("next", "release",
  "date"): "next consumer price index release" matched nothing scheduled.
- `check_answer`: a Bank of Canada figure cited without a period is compared
  with the latest observation. Before, it passed whatever its value. A period
  it cannot read is reported, and a figure it could not re-read (Valet or WDS
  down) gets a note instead of passing silently. A newer period is found by
  date, not by label, so a quarter such as 2026-Q3 no longer reads as newer
  than the month 2026-07.
- `statcan_pumf_tabulate`: a mean leaves out the value variable's reserve codes
  (valid skip, not stated, don't know and the like, as the codebook labels
  them), which inflated means by orders of magnitude.
- `reproduce_code`: the R script for StatCan tables and vectors keeps
  suppressed observations (missing `val_norm`) with their status and symbol,
  as the tool and the other languages do. The WDS vector scripts in R, Python,
  Julia and Excel skip a vector WDS could not serve instead of failing on it.
- `telecom_prices`: numbers written as French text (`59,97 $`, `1 234,5`) are
  read with a decimal comma. Before, `59,97 $` became 5997.
- `ab_wildfire`: `date_basis="assessed"` counts Alberta calendar days. The
  assessment time is UTC, and the bounds were UTC midnight, 18:00 the
  evening before in Alberta.
- `dfo_iwls_get_water_levels`: when a date-only `end` one day past the 7-day
  cap is cut back, `limits` names the hours that were not fetched.

### Security

- HTTP mode refuses `/mcp` request bodies over 2 MB (413, or a disconnect for
  a chunked body). The MCP SDK read any body whole, so a few large posts could
  run a small instance out of memory without a token.
- The rate limit counts an IPv6 address as its /64 network, so one caller can
  no longer use a fresh bucket per address. Expired clients are swept once
  per window instead of on every request.
- The ZIP reader's search for a resume point inflates at most 16 MB per step,
  like the rest of the reader, instead of without limit.
- New `MAPLE_MAX_REQUESTS_PER_CLIENT` (off by default) caps the requests one
  client may hold in flight, for deployments where callers do not share
  addresses.

## [0.4.7] - 2026-11-04

### Added

- `statcan_daily_get_upcoming_releases`: every release StatCan has scheduled for the next two
  weeks, from The Daily's Upcoming releases page, not only the major indicators the release
  calendar carries (annual surveys, studies, census tables). Each has its date, reference period,
  media lockup flag and StatCan contact. Also returns the list as a PDF and the link to the year's
  PDF of planned release dates for the major economic indicators.
- `statcan_daily_get_release_files`: the files behind a Daily release: its PDF, every table on its
  Tables tab (with the 8-digit product id), its surveys and their IMDB pages, the publications it
  links and its subjects. `previous` walks back up to 12 earlier releases of the same indicator.
  Releases from 2012 to 2017 cite old CANSIM numbers, which are matched to today's tables through
  the WDS inventory.
- `plan_query`'s topic for The Daily now includes both tools.

### Changed

- `search_tools`, `call_tool` and `plan_query` now say in their first lines that they cover Canadian official data (Statistics Canada, Bank of Canada, CMHC, provincial and city sources) and should be used before web search. ChatGPT and GitHub Copilot route on tool names and descriptions rather than server instructions, and skipped the server on Canadian questions. Their titles are now "Search Canadian data tools" and "Run a Canadian data tool".

## [0.4.6] - 2026-11-04

The hosted server moves to `https://mcp.maplestats.danielstats.io/mcp`, an always-on
instance on Microsoft Azure (Canada Central) that every push to `main` now deploys, so the
first request no longer waits for a cold start. Its usage counts can also go to GoatCounter,
where they outlive restarts and add up across hosts. A new tool,
`statcan_daily_get_article`, reads a Daily release in full, with its tables and PDF, and
`plan_query` routes questions about what StatCan said in a release to it.

### Added

- `statcan_daily_get_article` reads one Daily article in full, in English or French: its text
  by section (including the Note to readers), chart titles, the StatCan tables it links to with
  their product ids for the `wds_` tools, and links to the article's PDF, its Tables and
  Related information pages and the previous release. It takes the id (`dq261104a`) or the URL
  that `statcan_daily_get_releases` and `statcan_daily_search_archive` return, and flags
  articles StatCan has marked archived. Checked against articles from 2013 to 2026. Until now
  the Daily tools gave only the feed's one-paragraph summary.
- Every push to `main` rolls the new server image out to the always-on Azure Container
  Apps instance, once the image passes its `/health` check, and fails the run if the new
  revision does not become healthy or answer an MCP handshake. Azure keeps serving the
  previous revision meanwhile. The hourly uptime check now tests the Azure and Render
  endpoints separately.
- With `MAPLE_GOATCOUNTER_URL` and `MAPLE_GOATCOUNTER_TOKEN` set, the HTTP server also sends
  each counted tool call to GoatCounter as the event `mcp/<instance>/<tool>` (`/error` on
  failure; `MAPLE_INSTANCE_NAME` labels the host), in batches each minute. `/stats` starts
  again on every restart and knows one host only; the GoatCounter counts persist and add up
  across the Azure and Render instances. Only the registry tool name, outcome, host label
  and time are sent, never arguments or addresses, and visitor counting is off.
- The chat demo's page counts views with GoatCounter, like the website, under a fixed path,
  so the question a `?q=` link carries is not recorded.
- `plan_query` has a topic for The Daily: a question about what StatCan said in a release ("What
  did StatCan say about the September trade numbers?", "note to readers", "communiqué de
  Statistique Canada") now plans `statcan_daily_get_releases`, then `statcan_daily_get_article`
  for the full text and PDF, then the tables for the figures. "The daily", "le quotidien",
  "press release" and "communiqué" count only next to a word naming StatCan, so the daily
  average temperature or a city's press release stays off it.
- The server's Docker image is published to GitHub's container registry as
  `ghcr.io/dsanchezp18/maplestats-mcp` (tags `latest` and the short commit) on every
  push to `main`, after the image passes its `/health` check. Pull requests still
  build and test it without pushing.

### Changed

- Website: the About page's alternatives list now includes `ca-economic-indicators-mcp`
  (donniertf-hub), a hosted server for StatCan headline indicators with a free tool
  limited to 20 calls a day and two more on a paid monthly plan.
- The public endpoint is now `https://mcp.maplestats.danielstats.io/mcp`, an always-on
  server on Microsoft Azure (Canada Central), so the first request after a quiet spell no
  longer waits up to a minute. Limits are unchanged (60 requests a minute per client,
  `statcan_pumf_tabulate` off). `server.json`, the README, the Connect, FAQ and privacy
  pages and the chat demo use it; `https://maplestats-mcp.onrender.com/mcp` keeps working
  as a backup.
- The server instructions and `plan_query`'s guidance describe what `check_answer` does
  instead of telling the assistant to call it before every reply.

### Fixed

- Every tool's title is now also in its `annotations.title`. Claude's connectors
  directory reads the title from there and flagged `search_tools`, `call_tool` and
  `plan_query` as untitled.

## [0.4.5] - 2026-11-03

This release fixes `check_answer`, which flagged a correct percent change as wrong and
suggested the index level instead (a 3.1% CPI change was told to become 167.7). It brings
back StatCan's reference, analysis, data and survey searches: since about 2026-10-29
StatCan has answered those pages with a 404 to any request without a referrer. CMHC data now
covers cities (CMAs) as well as Canada and the provinces, through
`cmhc_list_metropolitan_areas`. The chat demo gets a token budget, a full Content Security
Policy, and charts of the percent change an answer quotes. Nothing breaks a caller: the tool
surface changes are one new tool and one new optional `provenance` field.

### Added

- Chat demo: a daily token budget (`CHAT_DAILY_TOKENS`, default 3,000,000 input plus
  output tokens, summed from the usage of every model call on both backends). A spent
  budget answers 429 with a message before any model call. The counters stay in
  memory and reset on restart, so `chat/README.md` now says the real backstop is a
  spend limit on the API key's workspace.
- `cmhc_list_metropolitan_areas`: CMHC's 225 metropolitan areas (CMAs, census agglomerations
  and smaller centres) with the `geography_id` to pass with
  `geography_type="MetropolitanMajorArea"`, filtered by `name` ("Toronto" is 2270) or
  `province_id`. The `cmhc_` tools now return rents, vacancy rates and housing starts for a
  city, not only for Canada and the provinces.

### Changed

- Chat demo: a series computed by the server (`transform="yoy_pct_change"` and the
  like on WDS, SDMX and Bank of Canada tools) is charted and tabulated in its own unit
  (percent, percentage points, an index), with the server's formula in its notes. The
  published levels follow as a second series while there is room under the
  8-series cap. Before, the panel showed only the levels and ignored `transformed`.
- CI runs the test suite in the Python 3.15 image that both Docker images use since a
  Dependabot update, and the package lists 3.15 as supported. The release workflow refuses a
  tag on a commit that is not on `main`.
- The transit smoke test accepts a schedule published up to 14 days before it starts (exo
  La Presqu'ile's 2026-11-09 feed), tries the next three Wednesdays for departures, and
  reports a feed whose server is down (STS Sherbrooke, 2026-11-03) as SKIPPED rather than
  stopping the whole run.

### Fixed

- Chat demo: a failure after a billed model call (while reading the answer or the tool
  results) is no longer refunded against the per-address and daily caps. Only a backend
  failure known to have happened before any billed call is given back.
- `check_answer`: a figure written as a percent or a change ("percent", "%", "pourcentage",
  "12-month change", "variation", or no unit in a question about inflation or growth) cited
  against an index or level series (the CPI, 2002=100) is compared with the series' 12-month
  and one-period percent changes, not with its level. Until now a correct 3.1% Quebec
  inflation rate for 2026-09 was reported wrong with the fix "Use 167.7", the index level. A
  wrong percent now gets a problem quoting the computed changes, and a percent whose earlier
  period is not published gets a note instead of a problem.
- `check_answer`: places are matched on whole names. "Victoria" no longer matches
  "Victoriaville, Quebec", "London" no longer matches "Londonderry", and the province of
  Quebec no longer matches the Québec CMA (nor Quebec City the province). A question naming a
  city with its province ("Victoria, BC") asks for the city, so a British Columbia series no
  longer passes for it, and the suggested member is the one with the exact name.
- `cmhc_list_categories`, `cmhc_get_table_options` and `cmhc_get_table_data` accept
  `geography_type="CMA"` (and "RMR", "metro", "centre", "city"), which CMHC answered with an
  error, and a place name as `geography_id` ("Toronto", "Ontario") when exactly one area
  carries it; an unknown type, id or name is refused with the valid choices instead of
  reaching CMHC. `cmhc_get_table_data` also accepts the field labels that
  `cmhc_get_table_options` shows ("Bedroom Type", "Historical Time Periods") in place of
  their codes. Together these failed the chat demo's Toronto rent question.
- Chat demo: CMHC time series (`cmhc_get_table_data` with `row_field="TIMESERIES"`) are
  charted and tabled under the answer, one series per column. A saved conversation the page
  cannot draw is dropped instead of stopping the rest from loading, and a result the chart
  cannot draw shows a note under the answer instead of replacing the answer with an error.
- The HTTP server (`python -m maplestats_mcp`) and the chat demo keep an idle connection open
  for 130 s instead of uvicorn's 5 s. Behind a proxy that reuses connections for longer
  (Render's), a request sent down a connection uvicorn had just closed failed at the proxy
  with a plain-text 502, which the chat demo showed as "The demo server did not answer".
- `ourcommons_get_ministry` in English: the House of Commons moved the English ministry feed
  from `/Members/en/ministries/XML` to `/members/en/ministry/xml`; the old address answered
  its 404 page, so the English call failed (French was fixed in 0.4.4).
- `statcan_surveys_search_surveys`: StatCan's survey directory answers 404 since 2026-10-29.
  The search now lists surveys from IMDB's alphabetical index instead (917 surveys, active
  and inactive, same ids), and says so in `provenance.limits`.
- `wds_get_data_from_vectors` and the other vector tools refuse more than 300 vectors, and
  vector ids that are not positive 32-bit numbers, before calling StatCan. StatCan answered
  them with HTTP 416 (reported as an upstream error to retry) and a "JSON syntax error".
- CMHC: an HTTP 200 error page in place of a province's metropolitan area list is no
  longer cached for a day, which refused valid ids such as Toronto's meanwhile. Field codes
  are upper-cased on every path (`timeseries` works like `TIMESERIES`).
- `call_tool`: a switched-off tool (`wds_query_series`, `statcan_pumf_tabulate` on the hosted
  server) says it is switched off and what to use instead, rather than "unknown tool". An
  unknown name is echoed back cut to 100 characters. Calling `call_tool` or `search_tools`
  through `call_tool` is an `invalid_input`, without the advice to retry.
- `search_tools` answers "No tools matched" with a suggestion instead of an empty result,
  and reads at most 500 characters of a query.
- `plan_query` leaves out tools this server has switched off, so a hosted plan no longer
  sends the model to `statcan_pumf_tabulate`.
- `rdaas_get_classification_index_entry` now carries `provenance` (source, licence and
  URL), the one tool that had none.
- The reproduction script for CIPO patent data carries the RapidSSL intermediate
  certificate itself, instead of downloading it over plain http and trusting it.
- The HTTP server sends `X-Content-Type-Options: nosniff` and HSTS on every response.
- Docker: the server image creates `/data/cbsa_tariff`, which `docker-compose.yml` uses as
  the CBSA tariff cache; it was owned by root, so every `cbsa_tariff_` tool failed under
  compose. Compose keeps it in a named volume.
- Website: the About page links Kole Harvey's `statcan-mcp` and `bank-of-canada-mcp` at their
  current repositories (the old links were dead), and the Connect page links OpenAI's moved
  developer-mode article, in French on the French page. The benchmark tables use decimal
  commas on the French page, and the count of answers read by hand says it includes the
  updated MapleStats runs. The French home page offers French example questions and says, under
  the tool search, that tool descriptions are in English. Chart labels that wrap onto several
  lines are read with a space between the lines by screen readers. Several French phrasings
  were corrected, and the Contributing page no longer lists Python versions that can go out of
  date.
- README: the Docker Compose command sets `MAPLE_AUTH_TOKEN` first, without which the server
  refuses to start, and the lint and format commands include `scripts`, as CI runs them.
- SECURITY.md: the chat demo is in scope.
- `statcan_reference_search_documents`, `statcan_reference_search_analysis`,
  `statcan_reference_search_data`, `statcan_pumf_search` and
  `statcan_surveys_search_surveys` work again. Since about 2026-10-29 StatCan answers its
  404 page (and a redirect loop for the survey directory) to any request without a
  `Referer` header, while the same pages load for a browser following StatCan's own menu.
  These tools now send StatCan's home page as the referrer. The survey search keeps IMDB's
  alphabetical index as a fallback.

### Security

- Chat demo: on Render the per-address rate limit reads `CF-Connecting-IP`
  (`CHAT_CLIENT_IP_HEADER`) before `X-Forwarded-For`, whose rightmost entry behind
  Cloudflare may be a shared edge address that put many callers in one bucket. Falls
  back to `X-Forwarded-For` when the header is missing or not an IP address.
- Chat demo: the page sends a full Content-Security-Policy (scripts only from this
  origin, the two pinned cdnjs files and the page's inline script by a SHA-256 hash
  computed at startup; no framing), and every response sends
  `X-Content-Type-Options: nosniff` and `Referrer-Policy: strict-origin-when-cross-origin`.
  Model text is sanitised without images, and its links open in a new tab with
  `rel="noopener noreferrer"`.

## [0.4.4] - 2026-11-03

This release adds Job Bank wages, IRCC processing times, federal proactive disclosure
(contracts, grants, ministers' travel and hospitality), server-side SQL over StatCan
series, leaf members, and three portals; `check_answer`, which re-checks the figures an
answer cites before it is given; reading notes derived from StatCan's own metadata; and
new caveats on traps found by the Maple Test v2. Results are smaller: a `search_tools`
answer went from 15,702 to 6,605 characters, table 14-10-0287's cube metadata from
36,579 to 18,769, and a search, data and plan sequence from 20,849 to 11,526 characters
(45% less); on the Maple Test the cost per question fell by about a third. Nothing
breaks a caller, but two defaults changed: `wds_get_cube_metadata` returns 10 distinct
footnotes instead of 25 footnotes, with repeats merged (`footnote_limit` raises it), and
`reproduce_workbook` no longer saves a file unless `MAPLE_EXPORT_DIR` is set (without
it, a local server returns the workbook as base64, as a hosted one does).

Security: `wds_query_series` now runs each query in a separate process with a memory and
time cap (one query could exhaust a small server's memory), and it is off by default when
serving HTTP (`MAPLE_QUERY_SERIES=1` turns it on). The House of Commons tools work in
French again after the House moved its French feeds.

### Added

- `check_answer`: the last call before replying with figures. It takes the
  question and each figure the answer will report (value, unit, period,
  geography, and a StatCan vector, a table and coordinate, or a Bank of Canada
  series), re-reads them from the source and returns only the problems, each
  with a fix: a value that differs from the published one, a missed scale
  factor (thousands, millions), a newer period, a series for another place than
  the question names (with the right coordinate when the table has it), an
  unadjusted series where an adjusted one exists, E, F or suppressed flags,
  current against constant or chained dollars, an index given as dollars,
  chained or not-additive components added together, and surveys a fitness rule
  says not to compare. A figure not published at the asked geography gets the
  route: public microdata when its codebook has the variables (the Canadian
  Income Survey PUMF has no disability variable), else a custom tabulation,
  RTRA or a Research Data Centre, with their access conditions and a pointer to
  `statcan_surveys_search_rtra_datasets` and `statcan_surveys_search_rdc_holdings`.
  `plan_query`'s guidance and the server instructions point to it.
- WDS and SDMX series context: short reading notes derived from StatCan's own
  metadata, added only when it shows the issue: three-month moving averages,
  chained and constant dollars, E, F and x periods named, footnotes saying
  totals are not the sum of their components, archived tables (with the table
  that replaced them) and terminated series, and unadjusted series whose table
  also has the seasonally adjusted one.
- `arcgis_hub_*`: three portals. `portal="sk"` is the Saskatchewan GeoHub
  (geohub.saskatchewan.ca, 129 provincial geospatial datasets), back after its
  2026-10-03 removal: saskatchewan.ca's terms of use exclude its sub-sites, and
  most items carry the Government of Saskatchewan Standard Unrestricted Use
  Data Licence v2.0, which allows commercial use. `portal="waterloo"` is the
  City of Waterloo (data.waterloo.ca, Waterloo Open Data User Licence),
  distinct from the Region of Waterloo's `portal="waterloo_region"`; its
  catalogue also lists Kitchener, Region and Cambridge items under their own
  licences. `portal="new_westminster"` is the City of New Westminster
  (opendata.newwestcity.ca, Open Government Licence - City of New Westminster
  v1.0); searches default to Feature Service, as the site has only the "all"
  collection.
- `plan_query`: "Waterloo" alone now maps to the City of Waterloo and the
  Region's portal, "Region of Waterloo" to the Region only; New Westminster
  and the Saskatchewan GeoHub are mapped too.
- Chat demo: under each answer, a panel with a chart, a sortable and filterable table
  with CSV download, and the sources (table number and title linked to the StatCan page,
  vector, geography, unit, release date, reading notes and table cautions), built from
  the tool results rather than the model's text. Reads StatCan WDS and SDMX series and
  Bank of Canada Valet series. Conversations are kept in the browser; New chat and a
  light or dark theme switch are in the header. Modelled on Eurostat Assistant's chat.
- Every tool error starts with a machine-readable code, then the message, then the
  suggested fix: `[invalid_input]`, `[not_found]`, `[upstream_error]`,
  `[upstream_unavailable]`, `[data_locked]`, `[unknown_tool]` (else `[error]`), so an
  assistant can branch on the kind of failure without parsing the sentence.
- `provenance.lang`: the language MapleStats wrote the result's own text in (`en` or `fr`).
- The weekly live workflow (`smoke.yml`) rebuilds the Maple Test v1 and v2 answer keys
  from the sources (`--check`) and opens the smoke-failure issue when a published value
  was revised or a trap no longer holds.
- `wds_get_full_table_download` (CSV) now also returns Python and R scripts that download
  the zipped table to `data/raw/`, keep the `members` asked for (`{"Geography": ["Canada"]}`,
  dimension and member names checked against the table's metadata) and the periods from
  `start_period` to `end_period` (an end of `2025` keeps all of 2025's months), then print a short summary: the size, each column's
  distinct values and the first and last rows. An assistant runs the script and reads the
  summary instead of pulling a large table's rows into the conversation. The new arguments
  are optional; with `format="sdmx"` they are refused.
- `reproduce_code` takes `summary=True`, which ends the R and Python scripts with the same
  printed summary (no Stata, Julia or Excel version is written then). Reproduction filters
  gain a "one of these values" match, used for the members.
- Job Bank wages from Employment and Social Development Canada (`jobbank_*`, a new
  module): low, median and high hourly or annual wages for the 516 NOC 2021 occupations,
  for 86 geographies (Canada, nine provinces and 76 economic regions; Prince Edward Island
  and each territory are one economic region), from the yearly "Wages" dataset on
  open.canada.ca. `jobbank_search_occupations` finds NOC codes by title
  (English or French) or code prefix, `jobbank_get_wages` gives one occupation's wages
  by region or province, `jobbank_compare_occupations` compares 2 to 25 occupations in
  one region, and `jobbank_list_regions` lists the economic regions. The newest release
  is found from the dataset at run time (2025 on 2026-11-03), with `release_year` for
  the 2023 and 2024 releases. Each row carries the wage unit, the data source Job Bank
  names, the reference period and whether the cell is published; each result cites the
  release. A fitness-for-use caution says these are Job Bank estimates from the Labour
  Force Survey and other sources, not a Statistics Canada table. OGL-Canada.
- IRCC application processing times (`ircc_processing_list_application_types`,
  `ircc_processing_get_time`): IRCC's current times for 57 application types read from
  the JSON files behind its "Check processing times" tool (visitor visas, study and work
  permits from inside or outside Canada, by country of residence where they vary; Express
  Entry and other permanent residence programs; sponsorship; refugees; citizenship; PR
  cards and documents), with people waiting for forward-looking types and IRCC's
  last-updated date. The files have no documented API: a change in their shape raises an
  error naming the file. Point-in-time estimates, cached for an hour, with a
  fitness-for-use caution that they are not a time series.
- Federal proactive disclosure module (`disclosure_*`, 6 tools) over Treasury Board's
  government-wide Proactive Publication tables on open.canada.ca:
  `disclosure_search_contracts` (contracts over $10,000),
  `disclosure_search_grants` (grants and contributions),
  `disclosure_search_travel` and `disclosure_search_hospitality` (ministers, their
  staff and senior officials), `disclosure_summarize` (count and sum of value grouped
  by department, vendor or recipient, program, province, riding, person, title, fiscal
  year and more) and `disclosure_list_datasets` (ids, row counts, last update). Search
  by name, title, department or `owner_org` code, program, province, riding, fiscal
  year, date range and value range, with paging (up to 100 rows per call). Every row
  carries its dataset and resource ids and the open.canada.ca page to cite. The portal
  has no `datastore_search_sql`, so totals are summed by MapleStats from up to 100,000
  matching rows; amendment rows, which restate an agreement's whole value, are
  collapsed to each agreement's latest by default (`value_mode='all_rows'` sums them
  as published).
- Fitness-for-use caveat for every `disclosure_*` result: amendment rows, values in
  CAD with taxes over the whole contract term, and quarterly (contracts, hospitality)
  or monthly (travel) publication with late entries added to past quarters.
- WDS and SDMX series `context` carries `citation`, a sentence to quote beside each value:
  publisher, table number and title, vector and release date ("Statistics Canada. Table
  14-10-0287-01, Labour force characteristics, .... Vector v2062815. Released
  2026-10-09."), in the call's language. The server instructions ask assistants to cite
  every figure with it and the value's reference period.
- WDS data tools (`wds_get_data_from_vectors`, `wds_get_data_from_cube_coord`,
  `wds_get_data_by_reference_period_range`, `wds_get_bulk_vector_data_by_range`,
  `wds_get_changed_series_data`): each series now carries `context`, with the table
  number, title and page URL, the series title, the unit of measure (for example
  "Dollars" or "2024 constant dollars"), scale, frequency, geography, every
  dimension's member label, the table's last release time and period range, and
  notes on reading the unit (current vs constant dollars, index levels). A series
  with no observations in the requested window says which periods it does have.
- `sdmx_get_data` and `sdmx_get_vector_data`: each series carries the same `context`,
  so the unit is a label ("2024 constant dollars"), not only a code ("455").
- `plan_query` has an income topic: median and average family, household and
  individual income, with table 11-10-0190 first for family and household income.
- Fitness-for-use caveats for the CPI tables 18-10-0004 and 18-10-0005 (annual
  average vs December over December; mortgage interest cost is published for Canada
  only, and Toronto has six CPI series), the CMHC Rental Market Survey tables
  34-10-0127, 34-10-0130 and 34-10-0133 (survey rent vs asking rent; which structures
  each covers), and the income tables 11-10-0190, 11-10-0238 and 11-10-0239
  (families vs individuals; constant dollars). The CMHC caveat also says that most
  series start later than their table.
- `wds_get_leaf_members`: the lowest-level members of one dimension of a StatCan
  table (members that are no other member's parent), so a sum or ranking across
  provinces, industries or product groups leaves out totals and subtotals. It
  returns each leaf with its parent, the number of parents left out, the ids as a
  list and comma string, an SDMX `+` key fragment and full key for
  `sdmx_get_data`, and example coordinates for `wds_get_data_from_cube_coord`.
  `dimension` takes the position or the name ("Geography", "Géographie").
  `under_member_id` keeps one branch (a NAICS sector, the CPI's "Food");
  `member_query` filters leaf names. Leaves that may still double-count are set
  aside in `flagged_leaves`: names that read as totals ("Canada" alone, "Total
  private dwellings"), StatCan's T-coded NAICS aggregates ("Goods-producing
  industries", "Energy sector") and leaves outside the main hierarchy (the CPI's
  "All-items excluding food"). Notes say when the leaves mix geographic levels
  (the CPI's leaves are cities, not provinces), mix units, or come from a
  dimension with no parent links (age groups).
- `wds_query_series`: computes on the server instead of in the assistant's head.
  It fetches up to 20 StatCan vectors for a reference-period range or the latest
  N periods, loads them into a table `obs` (vector, table, reference period, value,
  scale, status, series title, unit, frequency, geography) and runs one SQL query
  with DuckDB, returning only the result: an annual average, a sum, a ranking, a
  peak. Each series used comes with its citation. The query is read-only and
  sandboxed: a single SELECT (or WITH ... SELECT), no file, network or extension
  access, at most 500 result rows and a 20-second limit. Any other statement, or
  SQL that DuckDB rejects, is an invalid-input error that lists the columns of
  `obs`.
- Website: a "Why MapleStats" section on the home page (for anyone who works with Canadian figures) and a "How we test it" page
  (`benchmarks.html`, English and French) with the method, the Maple Test and CanData
  benchmark results, and their limits; linked from the footer. The README has the same
  "Why MapleStats" section, pointing to that page.

### Changed

- Income caveats (11-10-0190, 11-10-0238, 11-10-0239) now say the Canadian Income Survey
  has no household unit (households are a Census unit; the 2021 Census Profile gives
  median household income for 2020) and that the median belongs beside an "average
  income". The low-income caveat points to the Census for areas smaller than a province.
  The LFS/SEPH caveat says detailed-industry earnings, such as provincial public
  administration (NAICS 912), come from SEPH, since the LFS wage table stops at broad
  sectors.
- The City of Hamilton (open.hamilton.ca) and Niagara Open Data
  (niagaraopendata.ca, the Region's CKAN catalogue) were checked again on
  2026-11-03 and stay out: both answer automated requests with a Cloudflare
  challenge.
- New fitness caveats: LFS estimates below the province are three-month moving averages
  (14-10-0458, 14-10-0459, 14-10-0462; single months only for Montréal, Toronto and
  Vancouver in 14-10-0460); IRCC monthly counts are admissions and permits, not
  population, which comes from StatCan's demographic estimates (17-10-0009, 17-10-0040,
  17-10-0121). The low-income caveat says rates by disability (11-10-0090) are for Canada
  only.
- Benchmarks page and home page: MapleStats's cost after the fixes (USD 0.074 per
  question, was 0.116); the home page names `check_answer`, which the assistant can call
  before replying, and the routes for figures that are not published.
- Maple Test version 2 results (53 questions, 11 setups, three runs each, blind hand
  review) on the benchmarks page and in `tests/maple_test/README.md`.
- The shared CKAN client can send an action as a POST with a JSON body, so a
  DataStore filter listing hundreds of values (every day of a date range) fits.
- `provenance.caveats` now also follows the tables a result contains, so a call by
  vector ID gets the same caveats as a call naming the table.
- Every failed tool call ends with a suggested fix ("Fix: ..."), by error class, when
  the module did not give one. A WDS coordinate with no series now says whether a
  member ID is wrong (naming the dimension) or the combination is not published
  (naming each member), instead of passing on WDS's bare status.
- `reproduce_workbook` saves files only when `MAPLE_EXPORT_DIR` is set; without it, a
  local server returns the workbook as base64, as a hosted one does. By default every
  tool, `call_tool` included, is now annotated read-only and idempotent. Set
  `MAPLE_EXPORT_DIR` to keep saving workbooks to a folder.
- `search_tools` answers are about 60% smaller ("unemployment rate by province": 15.7 KB
  to 6.6 KB). Each tool comes back with its name, title, description, input schema and
  annotations; the output schema is left out, and so are the description's `Keywords`
  and `Mots-clés` lines, which only serve the ranking. The ranking itself is unchanged:
  the index still reads the whole docstring.
- `wds_get_cube_metadata` returns a footnote that WDS repeats under several ids once,
  with the other ids in the new `same_text_ids` field, and `footnote_limit` now
  defaults to 10 distinct texts (it was 25 footnotes, repeats included).
  `provenance.limits` says when footnotes were cut; pass a larger `footnote_limit` for
  the rest. The answer for table 14-10-0287 went from 36.6 KB to 18.8 KB.
- `provenance.reproduce` is one short sentence, and the Statistics Canada licence in
  `provenance.licence` gives the licence name, link and attribution. The rule that
  adapted data must not be presented as endorsed by the publisher is stated once in the
  server instructions instead of in every result. Fitness-for-use caveats are unchanged.
- New fitness caveats: merchandise trade (table 12-10-0011 and the CIMT tools) says the
  monthly headline is the balance-of-payments basis, seasonally adjusted, and that CIMT is
  customs basis and unadjusted; building permits (34-10-0292) say the headline value is
  seasonally adjusted in current dollars. The server instructions now say to report a
  monthly StatCan headline seasonally adjusted unless asked otherwise, and to say which.
- README and home page claims say what the server does: every StatCan series carries a
  citation and every other result names its source and licence; `check_answer` re-reads
  the StatCan and Bank of Canada figures the assistant sends it, when it calls it; quality
  flags are spelled out on StatCan values; the server only reads, the scripts it writes
  run only if the user runs them, and saving a workbook is opt-in. The README's coverage
  table lists `jobbank_`, `cra_charities_` and `telecom_`, and "Using it" names
  `check_answer`.
- Server instructions: `check_answer` takes the StatCan and Bank of Canada figures cited;
  the full-table script is offered and run only if the user agrees; `wds_query_series`
  for averages, sums and rankings over a few series where the server offers it; `lang='fr'`
  for a French question.
- `plan_query` answers a question written in French in French when `lang` is left at its
  default.
- `plan_query`: a department's spending or headcount ("How much did ESDC spend in
  2023-24 and how many employees") is planned as government spending, GC InfoBase first;
  it had no plan before. "Spend" and "employees" count only beside a department, so
  household spending and payroll employment questions are not affected.
- `search_tools`: GC InfoBase now ranks first for federal spending by department and for
  public servants by department, above proactive disclosure, whose tools say they hold
  contracts, grants, travel and hospitality, not total spending or headcount.
  `wds_search_cubes` ranks first for "unemployment rate Toronto CMA" and "GDP by industry
  monthly", and `jobbank_get_wages` (not the Ontario electricity price history) for an
  occupation's average hourly wage; `jobbank_get_wages` points to LFS table 14-10-0417
  and SEPH (14-10-0223) for StatCan's own wage figures.
- The moving-average reading note for a seasonally adjusted series (14-10-0459) no longer
  says to compare with the same months a year earlier; that advice is for unadjusted
  series. The French unadjusted-series note reads "d'ordinaire celle qu'on compare d'une
  période à l'autre".
- Fitness caveats: SEPH's exclusions name military personnel of the defence services;
  the Job Bank caveat says the LFS sample leaves out the three territories, some remote
  regions and First Nations reserves, and calls the median "salaire en vigueur" in French.

### Removed

- `nwt_stats_list_files` and `nwt_stats_search_files`: the `business-dynamics`
  topic (business conditions survey tables). The NWT Bureau of Statistics
  removed that page from its relaunched site; it answers 404 since 2026-10-29.

### Fixed

- WDS and SDMX series context no longer calls chained (2017) dollars or
  constant dollars "current (nominal) dollars": 36-10-0104 and 34-10-0292 give
  those series the plain "Dollars" unit, and the price basis is now read from
  the member.
- The `Docker images` workflow now starts the chat image and checks `/health`, not only
  builds it: an image missing a module built fine and would have failed on Render.
- Live smoke scripts that stop at an upstream outage no longer report PASSED: they say
  SKIPPED and exit 75, so a source that is down week after week shows in the weekly run.
- `ab_wildfire_get_fire_danger`: a point in Alberta with no rating polygon (late
  in the fire season the layer covers only part of the province) no longer gets
  a note saying it is outside Alberta.
- `statcan_reference_search_documents`, `statcan_reference_search_analysis`,
  `statcan_reference_search_data`, `statcan_pumf_search` and
  `statcan_surveys_search_surveys`: since 2026-10-29 StatCan's listing pages
  (`/n1/{lang}/type/...`) answer 404 while its own menus still link them. These
  tools now say the StatCan page is unavailable and point to a tool that still
  works (`wds_search_cubes`, or `statcan_surveys_get_survey_metadata` for a known
  id) instead of a bare "returned HTTP 404".
- `statcan_surveys_get_survey_metadata`: an unknown survey id raises NotFound
  again, at once. StatCan's 404 page, where IMDB sends it, answers 503 since
  2026-10-29 instead of 500, so the call retried for about 100 seconds and
  ended in a generic upstream error.
- `statcan_delta_list_files` with `include_sizes`: checks file sizes 4 at a
  time instead of all 46 at once, which timed out in bulk and paused every
  other www150.statcan.gc.ca tool for a minute.
- `check_answer` read whole numbers as rounded to their trailing zeros, so 20000
  passed for a published 24000 and 1000 for 1400. A cited value now matches at
  its written precision (170 means 169.5 to 170.5), `value` also takes text
  ("6.50") to keep trailing decimals, and a scale word never widens the match
  beyond 5% of the value ("2 million" no longer passes for 2.4 million).
- `check_answer`: a year cited for a monthly or quarterly series was labelled as
  its first month while the value and flags of its last month were read. The
  year is now compared with its average (said so, with the range of the
  values), a single month's value cited as the year is named as that month, E,
  F and x flags are read for every month, and a newer period is judged at the
  cited granularity.
- `check_answer` scale words follow the language: in French a billion is 10^12
  and a milliard 10^9 ("3,44 billions de dollars" was reported off by a factor
  of 0.001), and a bare "m" (metres) is no longer read as millions ("M$" and
  "$M" are).
- `check_answer` added Canada to the asked places whenever a question said
  "Canadian" or "pays", so a Canada series passed for "Canadian workers in
  Alberta"; Canada now counts only when no province or city is named. Each
  figure is checked against its own `geography` when given, else the places
  asked, instead of the question's first place for every figure.
- `check_answer` told the answer to say a figure is not published (and to go to
  microdata, custom tabulation, RTRA or an RDC) whenever the cited table lacked
  the place, although another table may publish it (Toronto's unemployment rate
  is in 14-10-0459 and 14-10-0460, not 14-10-0287). It now reports that the
  table has no member for the place, with a `wds_search_cubes` query and the
  tables a fitness rule names; the not-published route is kept for cases known
  to be published nowhere (11-10-0090 disability poverty below Canada).
- `check_answer` failed as a whole ("try again") when one vector id was invalid,
  because WDS answers HTTP 500 for the whole series-info batch; the ids are now
  retried one by one and only the bad one gets a `series` problem.
- `check_answer`: a figure from another source than StatCan or the Bank of
  Canada is no longer a problem asking for a source id the answer cannot give;
  it is listed in the new `notes` field as not checked.
- `jobbank_compare_occupations` with `province` and the default region returned
  Canada-wide medians; it now returns that province's.
- Job Bank covers 86 geographies: Canada, nine provinces and 76 economic regions (Prince
  Edward Island and each territory are one economic region), not "86 economic regions".
- Website: the home page search counts every tool ("Top 5 of 395 tools", as the other
  pages say), and an open tool card on the Tools page no longer runs past the screen at
  360 px.
- Maple Test version 2 re-graded: every one of the 1,923 answers read under one written
  rule per question, with per-answer overrides (`arm/qid#repeat`), false claims and
  referrals counted apart. The key accepts each country's own series on X-12, grades
  A-04 on the Census household median, no longer requires unasked values on C-03, C-11,
  C-12 and X-24, and needs the figure on flag questions that ask for one; the grader no
  longer joins separate numbers ("July 1, 2026, 399,133"). The benchmarks page and
  `tests/maple_test/README.md` lead with per-half results, show each server's declared
  scope, say the other-sources half was chosen from MapleStats' coverage, label the
  after-fix runs in-sample, and list setup issues and versions.
- `ourcommons_*` in French: the House of Commons moved its French feeds to French paths
  on www.noscommunes.ca by 2026-11-02 (`/deputes/fr/recherche`, `/position-des-partis`,
  `/conseil-des-ministres`, `/{id}/fonctions`); the old `/members/fr/...` paths now
  redirect to a 404 page, so every French call failed. English feeds use the published
  `/Members/en/.../XML` form. The English ministry feed (`/Members/en/ministries/XML`)
  also answers the 404 page as of 2026-11-03 and is not fixed yet.
- Live smoke tests: the workflow reports a run that ends SKIPPED (exit 75: a source down,
  locked or reloading) as a warning and in the job summary instead of failing the job and
  opening the smoke-failure issue. The modules smoke test counts `[upstream_unavailable]`
  errors and an EPS reload as skips; the EPS smoke test skips only its load-date check
  while EPS reloads.
- DuckDB spilled to `.tmp` in the working directory, which in the Docker image is
  `/app`, owned by root, so spilling past `MAPLE_DUCKDB_MEMORY_LIMIT` failed
  (patent, open-database, microdata and tariff queries). Spills now go to a
  subfolder per query of the system temp folder (`MAPLE_DUCKDB_TEMP_DIR`),
  removed when the query ends, at most `MAPLE_DUCKDB_TEMP_MAX_GB` (default 1).

### Security

- `wds_query_series` is off by default when serving HTTP (`MAPLE_QUERY_SERIES=1`
  turns it back on) and on for local installs: DuckDB's memory limit does not cover scalar functions that build large
  lists or strings, so a single query could exhaust a small instance's memory, and the
  time limit does not interrupt one long operator.
- `wds_query_series`: one query could exhaust the server's memory. DuckDB's
  `memory_limit` does not cover scalar functions that build one large list or
  string, and its interrupt acts only between operators: with a 256 MB limit,
  `SELECT len(range(100000000))` reached 7 GB, `SELECT repeat('x', 10000000)
  FROM range(500)` 9.6 GB (the 500-row cap did not bound bytes), and `SELECT
  len(range(1000000000))` had the process killed, each running 16-29 s past
  the 5 s limit while holding a worker thread and a request slot. The SQL now
  runs in its own process with one thread, an address-space cap
  (`MAPLE_QUERY_MEMORY_MB`, default 256; enforced on Linux, where those queries
  now fail in under half a second with an invalid-input error) and no disk
  spilling, killed at the time limit, at most `MAPLE_QUERY_MAX_CONCURRENT`
  (default 2) at once; the server waits on it without a thread. Results are
  capped at 1,000,000 characters and one text cell at 50,000, each with an
  error that says what to change. A normal query takes about 0.15 s longer.
- `wds_query_series`: a SELECT holding a data-modifying CTE (`WITH x AS (DELETE
  FROM obs RETURNING *) SELECT ...`) ran; any INSERT, UPDATE, DELETE or MERGE
  in the statement is now refused. Statements are classified on a locked
  connection instead of DuckDB's default one, and duckdb 2.0.0 or later is
  required (1.5.5 read a file while classifying `PRAGMA import_database`).
- `wds_query_series`: DuckDB's error messages are cut to their first line, with
  file paths removed (`duckdb_extensions()` showed the home folder).

## [0.4.3] - 2026-10-28

This release adds five sources (BIS, the CBSA Customs Tariff, Indigenous Services
Canada, Ontario's Financial Information Return, CRTC telecom prices and market reports),
moving averages and smoothed changes, `provenance.commercial_use` and `caveats` on every
result, and the fixes from the accuracy audit. Two changes can break a caller: some
output fields are now `null` where a blank used to read as 0 (`ircc_*` Express Entry
rounds, `eccc_datamart_npri_facilities`, `hc_device_*`), and several `nwt_stats_*` topic
slugs were merged or removed after the NWT Bureau of Statistics relaunched its site.

### Added

- A disclaimer on accuracy and use: a "What to watch for" section in the README, a
  "Can I rely on the answers?" FAQ entry on the website in English and French, and a line
  in the site footer. Values come as published and any trimming, scaling, cleaning or
  computation is labelled; answers an AI assistant writes from them are AI-generated and
  should be checked against the source; MapleStats is provided as is and is not
  professional, legal or financial advice.
- `plan_query`: four topics for administrative records, in English and French:
  building permits and construction (StatCan table 34-10-0292, CMHC starts, and
  permit records for Calgary, Edmonton, Winnipeg, Vancouver, Toronto, Montreal,
  Laval, Regina, Halifax, Surrey, Victoria and five more Ontario cities), business
  licences (city licence registers and StatCan's Canadian Business Counts),
  restaurant and food premises inspections (Toronto DineSafe, Montreal, Quebec's
  MAPAQ counts, Fraser Health through Surrey) and planning and development
  applications (rezonings, development permits, site plans). Each step names the
  portal and dataset to read with the existing readers, checked live on 2026-10-27,
  and the step for a city named in the question comes first.
- Bank for International Settlements statistics (`bis_`, 4 tools), over the BIS
  SDMX API (no key; free reuse with the BIS cited). `bis_compare_countries`
  puts Canada beside the G7, the euro area or other economies on 13 preset
  indicators: policy rates, household and private debt service ratios,
  credit-to-GDP gaps, household, private and government credit as a share of
  GDP, residential property prices, consumer price inflation and effective
  exchange rates, with Canada's rank. `bis_list_datasets`,
  `bis_describe_dataset` and `bis_get_series` reach any series of the 28 BIS
  datasets (international banking, debt securities, derivatives, CPMI payment
  statistics) by SDMX key, with a CSV link for each query.
- Canada's Customs Tariff from the CBSA (`cbsa_tariff_`, 3 tools), read from
  CBSA's Microsoft Access editions in English and French, 2018 onward.
  `cbsa_tariff_lookup` gives a tariff number's description, unit of measure,
  headings and the lines under it, with the Most-Favoured-Nation, General
  Tariff and every preferential rate (CUSMA, CETA, CPTPP, the UK, Korea and
  other agreements) as written and as a percentage. `cbsa_tariff_search`
  finds lines by words or HS chapter, and `cbsa_tariff_list_editions` lists
  the editions and their effective dates; both lookup and search take an
  edition or a date. The digits are the HS codes `cimt_get_trade` takes.
  Each edition is read once into Parquet (`MAPLE_CBSA_TARIFF_CACHE_DIR`).
  New dependency: `access-parser` 0.0.6 (Apache 2.0, pure Python).
- `docs/library.md`: how to use MapleStats as a Python library without MCP (the
  async client and tool functions, the typed results and provenance, cache, rate
  limits, settings, language and errors), with examples run against the live
  sources. The module APIs are not yet a stable public API; semantic versioning
  covers the MCP tools.
- Fitness-for-use rules: short English and French cautions on when and how a
  number can be used, each resting on an official Statistics Canada, Bank of
  Canada or CMHC page it cites (LFS vs SEPH, LFS sampling variability, the SEPH
  January 2026 level shift, 2021 Census random rounding and boundary changes,
  MBM vs LIM vs LICO and MBM bases, CPI and core-inflation revisions, monthly vs
  quarterly GDP and chained dollars, NAICS and NOC versions, PUMF weights and
  release rules, CMHC Rental Market Survey reliability codes). They match tools
  by name prefix and StatCan tables by product id in any spelling
  (`shared/fitness.py::notes_for`), and are listed with their sources in
  `docs://planner/fitness-rules` (French: `docs://planner/fr/regles-d-usage`).
- `plan_query`: a topic's caveats now end with the fitness-for-use notes for the
  tools and tables its steps name (and for a table number in the question), in
  the plan's language, each note once per plan.
- Indigenous Services Canada and CIRNAC (`isc_`, 5 tools), in English and French.
  `isc_search_first_nations` finds a First Nation by name, band number or
  province among the 646 registry groups of ISC's registered population dataset
  (OGL - Canada); `isc_get_first_nation_profile` reads CIRNAC's First Nation
  Profiles: official name, address, tribal council, reserves with their
  hectares, membership authority, election system, chief and council, and
  geographic zone; `isc_get_registered_population` gives the population
  registered under the Indian Act by sex and residence for the latest month,
  with the yearly figures since 2023; `isc_list_drinking_water_advisories` lists
  long-term drinking water advisories on public systems, current and lifted
  since November 2015, from the file behind ISC's map; and
  `isc_list_short_term_advisories` lists short-term advisories south of 60
  (British Columbia's are the First Nations Health Authority's). Profiles and
  advisories fall under the Canada.ca terms (non-commercial reproduction with
  attribution).
- Every result's `provenance` has a new `commercial_use` field saying whether the
  publisher's terms allow commercial reuse without asking: `allowed`,
  `not_allowed` (non-commercial use only, or written permission needed, as for
  the Canada.ca terms, CIHI, CMHC, the PBO, the AER, the CBSA's Customs Tariff,
  CREA, the Institut de la statistique du Québec and Parliament), `varies`
  (CKAN, ArcGIS Hub, Socrata, Borealis and other platforms whose datasets or
  feeds each carry their own licence) or `unknown` (terms silent, conflicting or
  not found). It comes from one table next to the licence texts in
  `shared/licences.py`, checked against each publisher's terms page, not from
  parsing the text; `provenance.licence` is unchanged. Null where no licence
  applies, as for `plan_query`.
- `wds_get_data_from_vectors`, `wds_get_data_from_cube_coord`,
  `wds_get_data_by_reference_period_range`, `wds_get_bulk_vector_data_by_range`,
  `wds_get_changed_series_data` and `wds_get_series_as_of`: each observation now says
  what its codes mean, beside the integers: `status` ("use with caution", "too
  unreliable to be published"), `symbol` ("preliminary", "revised") and
  `security_level`, in the call's language, decoded from WDS getCodeSets (the same
  wording `statcan_delta`'s legend uses). When getCodeSets does not answer, the codes
  come back undecoded and provenance.limits says so.
- `wds_get_data_from_vectors`, `wds_get_data_from_cube_coord`,
  `wds_get_data_by_reference_period_range`, `sdmx_get_data`, `sdmx_get_vector_data`
  and `boc_get_observations` take an optional `transform` (`diff`, `pct_change`,
  `yoy_diff`, `yoy_pct_change`, `annualized_pct_change`, or `index` with
  `index_base`) and `frequency` (`monthly`, `quarterly`, `annual`, with `aggregation`
  `average`, `sum` or `end_of_period`). The published values stay in `observations`;
  the computed ones come in a separate `transformed` block with the exact formula
  ("Computed by MapleStats: yoy_pct_change = 100 * (x_t / x_{t-12} - 1)"), the unit
  and notes. History for the lag is fetched before the requested window, year-over-year
  compares the same period a year earlier by date (a gap cannot shift it), missing
  values stay missing, and periods the data only partly cover are not aggregated. A
  percent change of a series already in percent or a rate (StatCan uom "Percent",
  Valet unit "Percent": an unemployment rate, the policy rate) comes back as the
  change in percentage points, and says so. Checked live: CPI all-items
  yoy_pct_change for September 2026 is 3.09, The Daily's 3.1%.
- `reproduce_code` repeats these transforms in R, Python, Stata (in its Python block)
  and Julia: the script fetches the same levels, as far back as the tool did, and
  applies the same formula. No Excel (Power Query) query is given for a transformed
  call, and the notes say why.
- Ontario's municipal Financial Information Return (`on_fir_`, 5 tools), from the
  Ministry of Municipal Affairs and Housing's yearly CSV files, 2000 to 2025 (Open
  Government Licence - Ontario). `on_fir_get_schedule` reads one municipality's
  schedule with its labels (revenue, expenses by function, taxation, reserves, debt,
  tangible capital assets, statistics); `on_fir_compare` puts one line side by side
  across municipalities or up to 10 years, per capita and within one tier;
  `on_fir_list_schedules`, `on_fir_search_municipalities` and `on_fir_search_lines`
  find the year, the MUNID and the line code. A year is downloaded once (about 10 MB)
  and kept as Parquet in `MAPLE_ON_FIR_CACHE_DIR` (cap `MAPLE_ON_FIR_CACHE_MAX_MB`,
  default 500). The newest year is incomplete until every return is filed, and each
  result says how many of the 444 municipalities have filed.
- An optional hybrid `search_tools` (Phase 2 of the discovery plan), off by default:
  with `MAPLE_SEARCH=hybrid` and the `semantic` extra (`pip install
  "maplestats-mcp[semantic]"`, then `python -m maplestats_mcp.shared.semantic build`),
  BM25 is fused with a local multilingual embedding model (multilingual-e5-small, int8,
  MIT) by reciprocal rank fusion. Only tool metadata is indexed and queries are embedded
  on the server, never sent to an API. It ranks more first answers right, French above
  all, but not more in the top five, and costs about 220 MB of memory, so it stays off;
  `tests/discovery_benchmark/phase2.md` has the measurements. Without the extra or the
  index, hybrid mode logs why and searches by BM25.
- `provenance.caveats` on every tool result: the fitness-for-use cautions that
  MapleStats' rules (`docs://planner/fitness-rules`) attach to the table or source a call
  used, in the call's language. An empty list when no rule applies.
- One response-size budget for every tool. When a result's JSON is larger than
  `MAPLE_RESPONSE_MAX_BYTES` (default 200,000 bytes), the server keeps a prefix
  of its largest lists (the most recent rows for a time series listed oldest
  first, and an even share across lists of the same field, such as each
  series' observations), so the result still matches the tool's output schema,
  and adds a sentence to `provenance.limits` saying what was cut and how to get
  the rest: narrower arguments, the source's download tool, or
  `reproduce_code`. Results within the budget are unchanged; geometry is never
  cut. Tools that had no bound of their own, and per-tool caps set above the
  budget, are now held to it.
- Six cross-source workflow prompts, in English and French (`lang`), shown in
  a client's prompt menu: `labour_market_snapshot` (Labour Force Survey
  headline and SEPH earnings, with the caution against comparing the two),
  `refresh_with_latest_release` (release calendar, The Daily, changed tables,
  revisions and vintages), `housing_affordability_scan` (CMHC rents and
  vacancy, CPI shelter, Bank of Canada rates), `inflation_check` (all-items
  CPI, the Bank of Canada's core measures and their first estimates with
  `wds_get_series_as_of`), `compare_province_with_peers` and
  `find_and_cite_dataset`. Each ends by asking the assistant to cite the
  provenance and pass on its caveats.
- `telecom_get_city_plan_prices`: CRTC mobile and Internet plan prices by census
  metropolitan area (Edmonton, Toronto, Montréal and the other 21 CMAs), year by year
  from 2016, from the "Prix-Prices" sheet of the CRTC's year-end price workbook. The
  averages are computed by MapleStats (the mean of every reported price, and the mean
  of each provider's lowest price, the CRTC's own method), with the number of prices
  and providers behind each, and optionally the provider and brand rows. `city` takes
  one CMA or several, accents and case ignored ('Montreal', 'Ottawa'). From 2024 the
  CRTC surveys one CMA per province or territory; for a CMA with no rows in a year the
  notes say so and point to the CRTC's provincial urban average.
- `telecom_get_plan_prices`: `province` also takes several provinces or territories at
  once, as a list or a comma-separated string (`['AB', 'ON']`, `'AB, ON, QC'`). A
  single code still works as before.
- CRTC Communications Market Reports, tools prefixed `telecom_` (4 tools):
  `telecom_get_plan_prices` gives the CRTC's year-end average advertised monthly
  prices of mobile plans by data allowance (talk-only, 1 GB to 200 GB; 3G, LTE, 5G or
  the lowest price) and of home Internet plans by speed, for Canada, each province and
  territory, urban and rural areas, 2016 to 2025; `telecom_list_market_tables` and
  `telecom_get_market_table` read the annual retail mobile and fixed Internet sector
  tables (revenue per GB, ARPU, data usage, subscribers, market shares of Bell, Rogers,
  TELUS and other providers, churn, plan size distribution) as tidy series by year, in
  English or French, flag the years that count mobile phone services only (2020 on) and
  leave out the derived growth columns; `telecom_get_quarterly_trends` gives quarterly
  revenues, subscribers, lines, minutes and data traffic for mobile, Internet, wireline
  and TV distribution from 2014 Q1, sorted by quarter. Open Government Licence - Canada.
- `plan_query`: a telecom topic (mobile and Internet plan prices, subscribers and
  competition) in English and French, which also points to StatCan's cellular services
  CPI (vector v1212387935) and notes that ISED's price comparison studies and the
  CRTC's low-cost plan reports are not read by any tool.
- `wds_get_data_from_vectors`, `wds_get_data_from_cube_coord`,
  `wds_get_data_by_reference_period_range`, `sdmx_get_data`, `sdmx_get_vector_data`
  and `boc_get_observations` take `transform="moving_average"` with a new optional
  `window` (2 to 120 periods): a trailing moving average, labelled "Computed by
  MapleStats: moving_average_3 = mean(x_{t-2}, x_{t-1}, x_t)". It composes with
  `frequency` (`frequency="annual", window=3` averages each year first, then takes the
  3-year moving average), is found by date, not by row, so a window that reaches a
  missing or unpublished period is null rather than shorter, and the history the
  window needs is fetched before the requested span, which alone is returned. A
  moving average of a rate (unemployment rate, CPI inflation) stays in the rate's
  unit; no percentage-point conversion applies, and the notes say so. Only trailing
  averages are computed (no centred ones), and daily series need `frequency` first.
  Checked live: the 3-year moving average of the annual unemployment rate (table
  14-10-0327) for 2025 is 6.17, (5.4 + 6.3 + 6.8) / 3. `transformed` gains a
  `window` field.
- `reproduce_code` repeats the moving average in R, Python, Julia and Stata (in its
  Python block).
- `window` now also smooths a change: with `transform` set to `diff`, `pct_change`,
  `yoy_diff`, `yoy_pct_change` or `annualized_pct_change`, the six data tools
  (`wds_get_data_from_vectors`, `wds_get_data_from_cube_coord`,
  `wds_get_data_by_reference_period_range`, `sdmx_get_data`, `sdmx_get_vector_data`,
  `boc_get_observations`) compute the change first, then its trailing moving average
  over `window` periods, matched by date and null when any change in the window is
  missing. So `transform="yoy_pct_change", frequency="annual", window=3` gives the
  3-year moving average of yearly inflation in one call (or `window=36` on the
  monthly 12-month rate). The formula says so ("Computed by MapleStats: moving
  average over 3 years of yoy_pct_change = mean(y_{t-2}, y_{t-1}, y_t), y_t = 100 *
  (x_t / x_{t-1} - 1)"), the history fetched covers both the lag and the window, and
  for a series in percent or a rate the percentage-point change is what gets
  averaged, as the notes say. `transform="moving_average"` is unchanged (the moving
  average of the levels). `window` with `index` is refused with an explanation:
  averaging the index and indexing the average differ, so neither is guessed.
  Checked live: for CPI all-items (v41690973), 2025 is 2.78, the mean of the yearly
  changes in the annual averages for 2023 (3.88), 2024 (2.38) and 2025 (2.07); the
  SDMX tool gives the same.
- `reproduce_code` repeats the smoothing in R, Python, Julia and Stata (in its Python
  block); the generated Python, run live, matched the tool for a WDS call and two
  Bank of Canada calls (monthly CPI, and daily series averaged to months, one of them
  a rate).
- `wds_get_series_as_of`: a StatCan series as it was published on a past date, before later
  revisions. Give the series of a regular table (`vector_id`, or `product_id` + `coordinate`)
  and `as_of`; the values come from the latest release on or before that date, read from
  the table's real-time (vintage) table, with `release_date` saying which release. Works for
  the 16 tables WDS pairs with a real-time table (CPI core measures, monthly and quarterly
  GDP, SEPH employment and earnings, retail, wholesale, manufacturing, trade, balance of
  payments, capital expenditures); any other table is an error, not current data.

### Changed

- `plan_query`: a question about building permits now leads with the building
  permits topic rather than housing; housing still follows it.
- Fields MapleStats computes are now described as computed, with a sentence in
  `provenance.limits` where the computation covers less than the whole result:
  `electricity_ontario_get_realtime_demand` (`average_ontario_demand_mw`, and over how many
  intervals), `electricity_ontario_get_prices` (average, minimum and maximum, unweighted),
  `electricity_ontario_get_adequacy_outlook` (minimum excess and peak forecast),
  `electricity_ontario_get_intertie_flows` (mean flows), `electricity_quebec_get_demand`
  (peak and average over the returned rows only), `electricity_quebec_get_generation`
  (shares are over the returned rows, not every matched row as the schema said),
  `epcor_get_daily_water_quality` (`date` is inferred from a year-less label),
  `senate_get_vote` (yeas, nays and abstentions counted from the ballots, and how many
  malformed rows were skipped) and `ourcommons_get_party_standings` (totals summed by
  province).
- `ircc_list_express_entry_rounds`, `ircc_get_express_entry_round` and
  `ircc_get_latest_express_entry_round`: `invitations_issued`, `crs_cutoff` and every
  `crs_distribution` count (`band_*`, `total`) are now nullable. A blank or missing figure
  in IRCC's feed used to come back as 0, which reads as "no candidates" or "a cutoff of
  0"; it is now null. Every round in the feed had all figures on 2026-10-27, so current
  answers are unchanged.
- `eccc_datamart_npri_facilities`: a record's `year` is now nullable; a row with a blank
  reporting year came back as year 0.
- `hc_device_search_devices` and `hc_device_get_licence`: a device's `licence_number` is
  now nullable; a device with no published licence number came back as licence 0.
- Changelog entries are now one file per change in `changelog.d/` instead of edits to the
  Unreleased section of `CHANGELOG.md`, so pull requests open at the same time no longer
  conflict over it. `scripts/build_changelog.py --version X` writes them into `CHANGELOG.md`
  at release time, and `tests/test_changelog.py` checks each fragment. The tool-surface check
  (`scripts/check_tool_surface.py`) accepts a breaking change named in a fragment.
- CI runs the R and Julia reproduce tests in their own `r-julia` job, with the R library and
  Julia packages cached, instead of on the Python 3.12 leg. The slowest job went from 216 to
  370 s to 138 to 173 s on `main` (2026-10-23 to 2026-10-25), and a skip in that job fails it.
- MapleStats now accepts fastmcp 4.2 (`fastmcp>=4.0.3,<4.3`; it was capped
  below 4.2). `search_tools` and `call_tool` are now built from fastmcp's
  public APIs instead of overriding private methods of its BM25 search, and
  the search index is MapleStats' own. Their names, schemas, descriptions,
  output and ranking are unchanged.
- The English discovery case "ocean water temperature buoy" now expects
  `dfo_iwls_search_stations`, its top result; `dfo_iwls_get_water_levels` had
  matched on "water" alone.
- `provenance.commercial_use` is `not_allowed` for Hydro-Québec results and for Elections
  Quebec and Elections Alberta results (non-profit reuse only), `allowed` for Elections BC
  results (Elections BC Open Data Licence), and `unknown` for Saskatchewan and Manitoba,
  which state no terms; these sources share a multi-publisher licence entry that alone
  would say `varies`.
- `reproduce_workbook`: the Source sheet has a new "Changes made" row listing
  what cleaning changed (columns renamed, text trimmed, empty text left blank,
  text converted to numbers or dates, long integers kept as text), and its
  Attribution row now gives the notice the publisher's terms ask for. For
  Statistics Canada data it is the Open Licence's "Adapted from Statistics
  Canada, <product>, <date>. This does not constitute an endorsement by
  Statistics Canada of this product." once cleaning changed anything, and its
  "Source: Statistics Canada, <product>, <date>. Reproduced and distributed on
  an 'as is' basis with the permission of Statistics Canada." otherwise (in
  French with `lang="fr"`); the product is the table number and the title given.
  For the Bank of Canada and Creative Commons Attribution licences, which ask
  that changes be indicated, the attribution says changes were made. The
  tool results' own `provenance.licence` is unchanged.
- `nwt_stats_list_files`, `nwt_stats_search_files`: the NWT Bureau of
  Statistics relaunched statsnwt.ca, and every topic page now answers a
  redirect or 404 at its old address. The topics point at the new pages, and
  each file's `section` now starts with the collapsible block it sits in
  (for instance "2021 Census > February 9, 2022: Population and Dwelling
  Counts"). Exports of a table shown on a page (`/en/download-xlsx/...`)
  are listed and read as .xlsx files. "(Excel)" and "(Excel File)" are
  dropped from link titles. The module lists about 375 files on 39 topics,
  down from about 630 on 49.
- `search_tools` puts the tools that take an exact identifier first: a tool's own
  name (`boc_get_observations`), a tool-family prefix (`cmhc_dt_`), a StatCan table
  number (`14-10-0287-01`, `14100287`) or a vector (`v41690973`, also how old Bank of
  Canada series are named). A query that was only a table number (`36100434`) used to
  return nothing. The output format is unchanged, and the reviewed discovery benchmark
  scores the same (the boosts only reorder tools below the first accepted one there);
  29 identifier probes go from 0.59 to 0.76 at rank 1.
- The website's tool search applies the same identifier boosts as `search_tools` (a tool
  name or family prefix, a StatCan table number, a vector id), and its index lists tools
  in the server's order, so a search such as `v41690973` or `14-10-0287` ranks the same in
  the browser as through the server.

### Removed

- `nwt_stats_*` topic slugs: `census-2021`, `census-2016`, `census-2011`,
  `census-2006`, `census-2001` and `census-1996` are merged into `census`,
  one page for all six censuses; `oil-gas` and `minerals` are merged into
  `oil-gas-minerals`. `manufacturing`, `community-data` (the statistical
  profile of each community), `statistics-quarterly`, `socio-economic-scan`
  and `community-statistics-summary` are removed: the relaunched site has no
  page for them. A call naming a removed slug is refused with the list of
  current topics.

### Fixed

- `bc_env_get_snow_station_data`, `bc_env_get_snow_readings` and `bc_env_get_streamflow`:
  a cell holding text that is not a number became a null value with nothing said; the notes
  now count those cells, and `bc_env_get_streamflow` also counts rows skipped for having
  fewer than the file's 10 columns.
- `epcor_get_daily_water_quality`: a cell holding text other than a number or EPCOR's "--"
  missing marker (a "<0.01", say) became null with nothing said; `provenance.limits` now
  names those cells.
- `bc_env_list_wells`: when the groundwater-trends table that gives each well's region
  failed, every well came back without a region and that list was cached for 6 hours, so a
  `region=` filter returned 0 wells. The list now says the regions are missing, is not
  cached, and a `region=` filter raises an error instead.
- `aer_get_well_licence_archive_link` and `aer_get_production_volumes_link`: any answer
  other than 200 (a 403, a 429 or a 5xx) was reported as "no file at this address" and
  cached. Only 404 and 410 mean the file is absent now; anything else raises an error and
  is not cached.
- `arcgis_hub_get_dataset`: when the portal's layer list or download API failed,
  `download_urls` was an empty list with nothing to tell it from an item with no downloads.
  `provenance.limits` now says the lookup failed (and, for Red Deer, that the portal's
  download API fails for every item), and a failed lookup is no longer cached for an hour.
- `ourcommons_get_party_standings` and `ourcommons_get_ministry`: a row without a seat
  count or an order of precedence read as 0; it is now an error naming the missing field.
- `electricity_ontario_*`: an hour or interval number missing from an IESO file became
  hour 0; it is now an error naming the missing field.
- `reproduce_code`: for tools that ask the source only for a row count before or after
  their data query (`ab_wildfire_get_fires`, `ab_wildfire_get_fire_perimeters`,
  `eps_list_occurrences` with ArcGIS `returnCountOnly=true`; `electricity_quebec_*` with
  Opendatasoft `limit=0`), the script replayed the count request and returned no rows while
  labelled "exact". Count-only requests are now skipped when choosing the request to replay.
- `reproduce_workbook`: code columns (StatCan coordinates, vector and product ids, DGUIDs,
  postal codes, NAICS, NOC and SGC codes) stay text, as `reproduce_code`'s scripts keep
  them, so coordinates "2.1" and "2.10" no longer collide as the number 2.1. The response's
  notes now say how the rows were cleaned, which columns were converted from text and which
  were kept as codes, and name the fields of the tool's result left out of the rows (a
  total, a truncated flag, a second list); their values go on the Source sheet.
- `represent_search_representatives` with `level="municipal"`: the scan stopped after 8
  pages of 1,000 and reported `has_more=false` with a partial total. It now says the scan
  stopped and sets `has_more`. A representative set that grows past one page of 1,000 is
  read page by page instead of cut at 1,000. `represent_lookup_postcode` and
  `represent_lookup_point` list boundary sets past the 25 whose details are loaded (marked
  `detail_loaded=false`) instead of leaving them out, and a note says how many lack details.
- `ab_wildfire_get_fire_restrictions`: each layer was read with one page of 2,000 polygons
  and a fuller layer was cut silently; further pages are now read.
- `cwfis_get_weather_stations` by point: when the search box holds more stations than one
  request returns, `provenance.limits` says nearer stations may be missing.
- `bc_env_list_wells` and `bc_env_list_snow_stations`: a BC Geographic Warehouse layer
  that outgrows the 5,000-feature request is now an error rather than a silent cut.
- `transit_get_stop_departures`: a station with more than 50 child stops now says
  departures cover the first 50.
- `bc_lobbyists_get_registration`: a filer-client pair matching more than 20 registrations
  now says how many were left out.
- `ckan_list_organizations` and `ckan_list_groups` (BC portal): a facet roster that fills
  its 500-entry limit now says more may exist.
- `nrcan_minerals_get_production` and `nrcan_minerals_get_series`: 1991-1998 values
  marked revised ("386 ʳ") were read as not available; they are now numbers. A new
  `value_as_published` keeps each cell's text, and `provenance.limits` counts values that
  are not numbers and data rows shorter than the header. `nrcan_minerals_get_series` names
  the years where the commodity matched rows in several groups and the group whose row
  it shows.
- `hc_nhp_get_product`: a dose age, dose or frequency given only as a minimum or a
  maximum lost the figure ("year(s)" for "19+ year(s)"); it is now shown as "19+" or
  "≤12". `provenance.limits` says these texts, and `potency`, are composed by MapleStats,
  and that the source's 0 for "not given" is left out.
- `ised_clean_growth_get_federal_investment`: an amount with a scale word other than
  billion or million was read as plain dollars; it is now null. Each table row has a new
  `value_as_published`, `headline.not_found` lists headline figures whose sentence was not
  found in the page, and `provenance.limits` names both.
- `pmra_get_residue_limits` has a new `mrl_as_published` with the extract's own text, and
  says when a value is not a number. The PMRA tools count extract rows skipped for a wrong
  number of cells in `provenance.limits`, and `pmra_get_product` raises an upstream error
  when the record's row is malformed instead of answering "no product".
- `ised_ip_horizons_get_patent` and `ised_ip_horizons_search_patents` say in
  `provenance.limits` when -1/-2 codes, "Unknown" provinces or non-ISO dates in the files
  were returned as null.
- Rows dropped while reading a file are now counted in `provenance.limits` or `notes`:
  `cdc_get_component_prices` (unreadable class or date), `cdc_query_market_data`
  (unreadable dates, and values that are not numbers), `cgc_exports_describe` and
  `cgc_exports_query` (short rows, unreadable year, month or tonnage),
  `recalls_search` and `recalls_summarize` (rows with no numeric notice id),
  `dfo_iwls_get_water_levels` (time steps with a null value) and
  `eccc_datamart_ghgrp_facilities` (rows with no readable year, new `rows_without_year`).
- `eccc_datamart_ghgrp_facilities`: `total_co2e_sum` counted a blank total as 0 without
  saying so. It is now labelled as computed by MapleStats, and a new `total_co2e_blank`
  (with a note) counts the matching records it leaves out.
- `cra_charities_search`, `cra_charities_get_charity` and `cra_charities_get_directors`:
  when open.canada.ca's search finds no list with the tables a tool needs, the pinned 2024
  list is used as before, but `provenance.limits` now says it is a fallback, why, and
  that a newer list may exist.
- `cra_digital_economy_registry_search`: a registry table with no readable row (a layout
  change) raised nothing and answered 0 registrants; it is now an upstream error. Rows
  skipped for a missing cell are counted in `provenance.limits`.
- `nfd_describe_table`: a data dictionary that failed to download or open left
  `dictionary_title`, `source` and `last_updated` null with no word, and the failure was
  cached for hours. The response now says so in `quirks` and `provenance.limits`, and the
  next call tries the dictionary again.
- Health Canada drug, natural health product, device and vigilance tools: a sub-table
  lookup that answered HTTP 404 with an error message (an endpoint the API no longer has)
  was read as "no rows"; only the empty 404 the API sends for no rows is, and the other is
  now an upstream error.
- Lists cut for size now say so. `eccc_search_collections` gives the number of all
  matches in `coverage` and a `provenance.limits` sentence when `limit` cut them;
  `gazette_list_issues` has a new `total_in_feed` and says when `limit` cut the feed;
  `nrcan_geo_locate` has a new `total_found` and says when `limit` cut the results or the
  Geolocator sent results without coordinates; `pmra_search_products` says when
  `by_product_type` lists only the 15 most frequent types, and `pmra_get_residue_limits`
  when `chemicals` lists only the first 50; `hc_drug_search_ingredients` has a new
  `strength_count` per ingredient and says when `strengths` was cut to 8;
  `recalls_summarize` says when a cut on years leaves out the undated ("unknown") group.
- `hc_device_search_devices`: a name search returning more than 25 devices skips the
  model-number lookups, so every `identifiers` list was empty with nothing saying why. A
  new `identifiers_included` field and a `provenance.limits` sentence now say so.
- `tc_recalls_search`: when a search matches more than the 100,000 rows read, a new
  `all_rows_read` field is false and `note` says that `total_matched` is a lower bound and
  that the newest recalls may be missing (it was said only in `provenance.limits`).
- `eccc_coverages_get_data`: a request (one scenario, percentile or season) that returned
  no value is named in `notes`, rather than its rows being silently absent.
- `finance_frt_get_table`, `finance_fiscal_monitor_get_tables`: cells published as "-",
  "..", "n/a" or "s.o." all became null, so nil and not available looked the same. A new
  `symbols` list keeps each marker as published, with its row and column; a Fiscal Monitor
  column holding only markers is no longer dropped as empty.
- `isc_*`: whole numbers were read by stripping every non-digit, so "12.5" became 125 and
  "-3" became 3. Only thousands separators are dropped now; anything else that is not a
  whole number is null.
- `isc_get_registered_population`: a residence's `total` was `men + women` with a missing
  figure read as 0, so a blank sex made the other one the total; it is now null when either
  is missing, and the all-residence `men` and `women` sums are null when any residence lacks
  the figure. These fields, and `isc_get_first_nation_profile`'s `total_reserve_hectares`,
  are now described as computed by MapleStats; the profile adds `reserves_without_hectares`,
  the reserves with no published area that the total leaves out.
- `elections_provincial_get_results`: vote shares, valid votes and Manitoba's turnout that
  MapleStats computes (where the source publishes none) read as published. New
  `vote_share_computed`, `valid_votes_computed` and `turnout_computed` flags say which ones
  are computed, and `elections_provincial_get_seats` describes its totals and shares as
  computed.
- `borealis_odesi_search_variables`: any HTTP 403 from the DDI export read as "no
  variable-level DDI" and was cached. Only Borealis's own "Export Failed" answer means that
  now; another 403 (a proxy or firewall refusing the request) is an error, not cached.
- `cimt_get_trade`, `cimt_get_top_commodities`, `cimt_get_series`, `cimt_search_commodities`:
  when StatCan's commodity or unit code list failed to load, descriptions and units were
  silently missing (top commodities were named by their code). The trade values are still
  returned, and `provenance.limits` now says which names could not be loaded.
- `cbsa_tariff_list_editions`, `cbsa_tariff_lookup`, `cbsa_tariff_search`: a year page
  answering HTTP 404 read as "no editions that year" and was cached for six hours, so
  `latest` could fall back to an older edition without saying so. A year asked for with no
  page is now a NotFound naming the page, never cached; the default two-year listing returns
  the year it could read, with a new `missing_years` and a limits note; and an edition by
  date only steps back past the current year when that year's page is not posted yet.
- `crea_get_hpi_links`: a failed check for the month's zip (no answer, HTTP 403 or 5xx)
  looked like "no zip yet" and was cached for the month. A new `zip_check` (`found`,
  `not_found`, `failed`) and a limits sentence tell the two apart, and a failed check is not
  cached.
- Results cut without saying so now say so:
  - `borealis_search_ivt`: new `total_matched` and `truncated`, and `provenance.limits`
    says how many IVT files were left out and that files come from the top 10 datasets.
  - `nl_stats_read_file`: a sheet longer than 20,000 rows was read to that cap with
    `total_rows` counting only the rows read; `truncated` is now true and the limits say
    so, and each entry of `sheets` has a `truncated` flag.
  - `pbo_get_publication`: charts (SVG), images and print-only blocks were dropped
    silently; a new `left_out` counts them by kind and the limits name them. An HTML slice
    without a table, which was dropped, is now part of `text`; a cut text is named in the
    limits too.
  - `phac_infobase_describe_dataset`: `geo_values` stops at 40 places; a new
    `geo_value_count` gives how many there are, and the limits say when it is cut.
  - `statcan_daily_get_releases`: new `total_in_feed` and `truncated`, with a limits note
    when `limit` cut the feed.
  - `sdmx_space_search`: facets stop at 6, each with its 8 most frequent values; a new
    `value_count` per facet and a limits note say when either cap cut them.
- `worldbank_*`: the WDI indicator list was read as one page of 2,000 with no check; the
  next pages are now read when there are more, and a list short of its stated total is an
  error rather than a search that silently misses indicators.
- `nfd_*` tools: the National Forestry Database moved from nfdp.ccfm.org to
  national-forestry-database.ca (French pages on
  base-donnees-national-forets.ca), and every tool refused the redirect to the
  new host. The module now reads the new hosts over http (their https
  certificate chain is incomplete) and still accepts the old one. A link that
  ends on the NFIS "not found" page, as the fire tables' comments links did on
  2026-10-26, is reported as a missing file instead of a refused redirect.
- `nwt_stats_read_file`: the census and community survey pages link their
  files on bearnet.gov.nt.ca, a staging host that asks for a login. Those
  links are read from the same path on www.statsnwt.ca, where the files
  answer.
- `sdmx_get_data`, `sdmx_get_vector_data`: each observation's own SDMX attributes
  (STATUS_CAN, SYMBOL, SECURITY_LEVEL) are read and decoded into `status_code`/`status`,
  `symbol_code`/`symbol` and `security_level_code`/`security_level`. A suppressed or
  estimated value used to come back as a bare null or number, and a value StatCan
  writes as "NaN" (status F) came back as NaN instead of null.
- `boc_get_observations`, `boc_get_group_observations`: a value Valet sends as text
  that is not a number is still null in `values`, but its text now comes back in the
  row's `non_numeric`, and provenance.coverage counts them; before, it became a null
  with no note. `series` entries also carry Valet's `unit` and `frequency` metadata.

## [0.4.2] - 2026-10-24

0.4.1 was prepared on 2026-10-20 but never published, so its changes ship here too.

### Added

- A circuit breaker per upstream host (`shared/breaker.py`). After 5 failures in a row
  within 5 minutes (timeouts, connection errors, 5xx answers, Cloudflare challenges) a host
  is paused for 60 seconds: its tools fail at once with `UpstreamUnavailable`, in English or
  French, naming the host and when to try again, instead of each caller waiting out another
  timeout. After the cooldown one request goes through as a probe and an answer closes the
  breaker. A call and its retries (`shared/http.py`, `shared/retrying.py` and the modules'
  own retry loops) count as one failure, and 4xx answers never count. Settings:
  `MAPLE_BREAKER` (`0` turns it off), `MAPLE_BREAKER_FAILURES`,
  `MAPLE_BREAKER_WINDOW_SECONDS`, `MAPLE_BREAKER_COOLDOWN_SECONDS`.
- `docs://status`, a bilingual resource listing the hosts paused now and when each is
  tried again.
- `/stats` adds `latency_ms` (each tool's p50 and p95 over its last 500 calls) and
  `upstreams` (the breaker settings, and per host its error counts by kind, refused
  requests, times opened and current state). Still in memory, with no arguments and no
  client addresses; the FAQ and privacy page say so.
- A breaking-change check on the tool surface: `tests/test_tool_surface.py` compares
  `tool_catalogue.json` with its version at the merge base with `origin/main` and fails while a
  breaking change (tool or parameter removed or renamed, type narrowed, required parameter
  added, output field removed) names a tool this Unreleased section does not mention.
  `uv run python scripts/check_tool_surface.py` prints the breaking, additive and other changes.
  CI now checks out the full history for it.
- A weekly `Newest FastMCP` workflow that runs pyright and the test suite against the newest
  `fastmcp`, past the `<4.2` cap, and reports a failure in its run summary without blocking
  merges.

### Changed

- The server imports a module's code only when one of its tools is first called. `tools/list`
  and `search_tools` now read `tool_catalogue.json`, a generated listing of every tool (name,
  title, docstring, schemas, annotations), so importing the server took 5.8 s instead of 20.4 s
  in interleaved runs on 2026-10-23 (Windows, Python 3.12). The first call into a module pays its
  import once (1.5 s for `boc`, 3.2 s for `statcan/wds` in the same runs); later calls are
  unchanged. Listings, search results and the discovery benchmark's scores are identical. Without
  the catalogue file, or for a module it does not list, the server loads modules at startup as
  before. Regenerate it with `uv run python scripts/build_tool_catalogue.py`;
  `tests/test_tool_catalogue.py` fails while it is stale.
- Website: the Connect page's hosting table now lists `MAPLE_CLIENT_IP_HEADER`,
  `MAPLE_TRUSTED_PROXY_HOPS`, `MAPLE_DUCKDB_MEMORY_LIMIT`, `MAPLE_DELTA_MAX_SCAN_MB`,
  `MAPLE_DELTA_MAX_SCAN_SECONDS` and `MAPLE_DELTA_INDEX_DIR`, which the README already
  documented, and a test fails when a setting in `config.py` is missing from it.
- Hosting: the public endpoint keeps Render's 750 free instance hours to itself. The chat
  demo runs in its own Render workspace from `chat/render.yaml`, at
  `https://maplestats-chat-ydx4.onrender.com`, and the site links there. The FAQ (English and
  French) and README say what a cold start costs (35 s measured, up to a minute) and that the
  hosted endpoint is off until the 1st if the month's hours run out.
- Dependabot opens one grouped pull request a month for each ecosystem, covering the server
  and the chat demo together, and collects security fixes into one pull request instead of
  one per advisory and lockfile.
- Dependencies: `duckdb` 2.0 (the open-database and microdata readers were checked against
  it) and, for the chat demo, `anthropic` 2.1.

### Removed

- Smithery publishing: the release workflow's `smithery` job, `scripts/build_smithery_bundle.py`,
  the pinned CLI in `.github/smithery/`, and the Smithery badge in the README and site.
  Smithery answered the 0.4.0 publish with HTTP 403 ("Updating servers has been removed")
  and shuts down its API and CLI on 2026-10-31.
- `keepalive.yml`: GitHub ran its 10-minute schedule only about every four hours, so it never
  kept the free instance awake.

### Fixed

- `bc_env_list_streamflow_gauges` and `bc_env_get_streamflow` with `parameter="stage"`:
  `Stage.csv` now carries 2- to 15-minute readings and grows about 1.3 MB a day (29.7 MB on
  2026-10-20), so the 64 MB cap set in 0.4.0 would run out by mid-November. The gauge list
  now streams the file and keeps one row per station, and past 64 MB a single gauge is read
  by range; with no `start`, that range read covers the last 14 days first and says so in
  the notes.
- `nrcan_nbac_query_fires` with `include_geometry=true`: a GeoJSON answer over the 20 MB
  response cap (the five largest 2023 BC fires are 33 MB) now returns the fires without
  geometry, counted in `geometry_omitted`, instead of an error.
- Range reads (transit GTFS feeds, zip members, sorted archives): a 200 answer to a range
  request from a host that advertises `Accept-Ranges: bytes` is retried twice after 3 s.
  RTC Québec's CDN answered one such request in full on 2026-10-19 and honoured it later.
- `cwfis_get_forecast`: once the fire season ends the SCRIBE forecast layer is empty
  (2026-10-20), and every station name answered "No forecast station name contains ...".
  An empty layer now gets its own message pointing to `cwfis_get_fire_danger`.
- The Cloudflare-challenge error named Statistics Canada for every host, including
  Alberta's economic dashboard, in both languages; it now says the publisher.
- Live smoke tests: `smoke_test_arcgis_hub` rechecks only its failing portals after a
  minute (a full pass takes 15 minutes, so the workflow's whole-script rerun ran out of
  time), the smoke job timeout is 40 minutes, `smoke_test_ab_economic` skips on a GitHub
  runner that Cloudflare challenges, as `smoke_test_modules` already did, and
  `smoke_test_bc_environment` reads a current stage series.

### Security

- `fastmcp` 4.1.3 in the lockfile. 4.1.2 applies component authorization after transforms
  and stops denied resources falling through matching templates. `certifi` 2026.10.23 and
  `opentelemetry-api` 1.45.1 clear the other open Dependabot alerts. Installs with `uvx`
  already resolve these within `pyproject.toml`'s ranges.

## [0.4.0] - 2026-10-20

### Removed

- `statcan/census_tables` (`statcan_census_tables_*`) and `statcan/census_profile_2016`
  (`statcan_census_profile_2016_*`): Statistics Canada's www12 host answers automated
  clients with a bot challenge, 503 errors or timeouts. The 2021 profile, the archive
  download links and WDS tables 17100122 and 17100123 (2016 indicators down to health
  regions) remain. The matching `reproduce_code` builder, planner steps and smoke tests
  went with them.

### Added

- `plan_query`: a `statcan_tables` topic for whole tables, bulk series and vector IDs. It is
  chosen by words such as "full table", a CSV or a vector near "StatCan", and "reconcile"
  near a workbook of vectors, or by a table number like 36-10-0222 or a vector ID like
  v41690973, and starts with `wds_get_full_table_download`. A question
  about reconciling a workbook of vector IDs against a published table used to get only
  provincial portals.
- `cra_charities` module: search CRA's annual List of charities by name, city, province
  or designation, look one up by business number, and list its directors and officers
  (open.canada.ca DataStore, Open Government Licence - Canada).

### Changed

- `MAPLE_DUCKDB_MEMORY_LIMIT` limits DuckDB's memory for queries over downloaded files, and
  `MAPLE_CLIENT_IP_HEADER` (such as `CF-Connecting-IP`) keys the per-client rate limit on the
  caller's own address behind Cloudflare. The hosted instance sets both, and allows 8
  concurrent requests (was 4).
- `fastmcp` is capped below 4.2, because the server uses internals of 4.1.
- The README, FAQ and Connect page say the first request to the hosted server after a quiet
  spell can take up to a minute.
- CI: a new `Docker images` workflow builds the server and chat images and checks that the
  server image starts and answers `/health`. Render deploys from those Dockerfiles, and no
  workflow built them before. CI also runs the chat demo's lint and tests (`chat/`).
- `search_tools` answers are about 38% smaller (a compact answer is 12 to 20 KB, by query): the
  Provenance schema that every tool's result carries is shown once as a short description
  instead of five full copies. Input schemas and the tools' own result schemas are unchanged.
- The server instructions and the docstrings of the WDS vector tools now say that vectors come
  back inline and suit a handful of series, and point to `wds_get_full_table_download` (a CSV
  link with a `VECTOR` column) for a whole table or hundreds of series.
- Discovery: `search_tools` now puts `wds_search_cubes` first for "consumer price index monthly"
  and "population estimates by province" (they led with a real-estate index and PUMF
  tabulation), and `bcgw_get_active_wildfires` ahead of the BC air-quality tool for
  "wildfires British Columbia". Docstring keywords only; the three cases are in
  `tests/test_english_discovery.py`.
- `search_tools` keeps the Provenance definition when another field still refers to it, instead
  of leaving a dangling `$ref`. The compact-answer test now compares sizes against the same
  tools' full schemas over several queries rather than a fixed byte limit.
- The server's Docker image is built on `python:3.14-slim` (it was `python:3.12-slim`), pinned
  by digest. The package classifiers list Python 3.14, and CI tests it.
- Website: the home page's "See it in action" section is a question box, a plain GET form to
  the chat demo that works without JavaScript, beside four example questions and the demo's
  caveats, instead of a stack of example rows.
- Website: the privacy page also covers the chat demo (questions go to a third-party language
  model provider, Anthropic by default) and the website itself (GitHub Pages). The FAQ says the
  server does not write tool arguments down and that HTTP access logs can include the network
  address.
- Website: pages count visits with GoatCounter (page, referrer, browser, operating system, screen
  size and country as aggregate counts; no cookies, no IP address stored), in a GoatCounter site
  shared with other hostnames, so every path starts with the host. The privacy page and the FAQ
  say so; the MCP server and the chat demo are not counted.

### Fixed

- `boc_get_group`: the Bank of Canada renamed the group payload from `groupDetails` to
  `groupDetail` in October 2026, so every group lookup failed with "its payload may have
  changed". Both names are now read.
- `bc_env_list_streamflow_gauges` and `bc_env_get_streamflow` with `parameter="stage"`:
  `Stage.csv` now carries 2- to 15-minute readings and passed the 16 MB download cap 19 days
  into the water year (about 500 MB by September). The gauge list now streams the file and
  keeps one row per station, and a single gauge is read by range; with no `start`, that
  range read covers the last 14 days first and says so in the notes.
- `nrcan_nbac_query_fires` with `include_geometry=true`: a GeoJSON answer over the 20 MB
  response cap (the five largest 2023 BC fires are 33 MB) now returns the fires without
  geometry, counted in `geometry_omitted`, instead of an error.
- Range reads (transit GTFS feeds, zip members, sorted archives): a 200 answer to a range
  request from a host that advertises `Accept-Ranges: bytes` is retried twice after 3 s.
  RTC Québec's CDN answered one such request in full on 2026-10-19 and honoured it later.
- The Cloudflare-challenge error named StatCan for every host, including Alberta's
  economic dashboard; it now says the publisher.
- Live smoke tests: `smoke_test_arcgis_hub` rechecks only its failing portals after a
  minute (a full pass takes 15 minutes, so the workflow's whole-script rerun ran out of
  time), the smoke job timeout is 40 minutes, `smoke_test_ab_economic` skips on a GitHub
  runner that Cloudflare challenges, as `smoke_test_modules` already did, and
  `smoke_test_bc_environment` reads a current stage series.
- A TLS verification failure on PHAC's host is reported as such instead of as a timeout.
- Caller-facing typed errors (about 70, across fcac, nfd, IP Horizons, provincial elections,
  health products, CMHC data tables, the reproduce builders and the shared Cloudflare
  challenge) now follow `lang="fr"`. A LODE download that answers 404 raises `NotFound`, and
  its redirects get the shared host check.
- A server started with `uvicorn maplestats_mcp.asgi:app` (no `MAPLE_TRANSPORT`) counts as
  HTTP, so `reproduce_workbook` no longer writes to the server's own disk and the export tools
  describe themselves as hosted.
- Idle MCP sessions on the hosted server are dropped after 5 minutes instead of 30.
- `plan_query`: the `statcan_tables` topic no longer fires on the disease or map sense of
  "vector". "Vector" and "vecteur" count only within 60 characters of a word that places them
  in a table (table, series, StatCan, CANSIM, workbook, ID, a v-number), so "tick vectors",
  "maladies transmises par les vecteurs" and "vector GIS data" get the usual `search_tools`
  fallback instead of a plan for StatCan vectors; "vector-borne", "vector control", "maladies
  à vecteur", "vector data", "vector file", "vector layer" and "vector map" never count.
- `plan_query`: "reconcile" and "rapprochement" count only within 60 characters of a vector, a
  workbook or a published table, so "reconciliation with First Nations: table of land claims"
  and "le rapprochement des partis selon les séries de sondages" no longer pick
  `statcan_tables`; "truth and reconciliation" and "bank reconciliation" never count.
- `plan_query`: "CSV", "bulk download", "bulk data" and "téléchargement en bloc" count only
  within 60 characters of a word that names StatCan (StatCan, Statistics Canada, CANSIM, WDS,
  a cube, a vector), so "CSV download of Toronto building permits" and "bulk data on Calgary
  property assessments" no longer get a plan for StatCan tables.
- `plan_query`: a table number must be a real StatCan one (subject 10 to 46 or 98, product
  type 10, sequence not a year), so dates such as 15-01-2024 or 10-10-2023 no longer match.
  New cues: a vector ID on its own ("v41690973", which also puts `wds_get_series_info` first),
  a bare productId next to the word "table" ("table 14100287", "table 3610022201"), and the
  French plurals "tableaux complets" and "télécharger les tableaux". `matched_terms` names the
  cue word ("reconcile"), not the whole stretch of the question around it, and the full-table
  step says that `product_id` is the table number.
- Discovery in French: "estimations de population par province" now starts with
  `wds_search_cubes`, as its English twin already did. The PUMF tabulation tool's French
  keywords still said "estimation de population"; they now say "total pondéré", matching the
  English "weighted total".
- Chat demo: the page can no longer be framed by another site (`frame-ancestors 'none'`,
  `X-Frame-Options: DENY`), and a `?q=` link sends its question by itself only when it comes
  from the website; from anywhere else it fills the box and waits for a click. Each question
  is a billed model call, so a page that embedded or linked the demo could otherwise spend
  its daily limit through its own visitors' browsers. A question that fails is put back in
  the box, so trying again does not mean retyping it. Every website page now states its
  referrer policy (`strict-origin-when-cross-origin`), so the demo can tell a visitor came
  from the website without relying on a host header or browser default, and a test checks
  that the origin the demo trusts is the website's.
- Chat demo image: `chat/Dockerfile` installs from `chat/uv.lock` with `--locked`, as the
  server's image does, instead of resolving the newest versions at build time. It now uses
  the server image's base, `python:3.14-slim` pinned by digest, instead of an unpinned
  `python:3.12-slim`, and Dependabot bumps both digests in one pull request.
- `plan_query`: a vector ID beside the word "vector" ("vector v41690973") counts as one
  `statcan_tables` cue, not two; the ID counted once as itself and again as the word's
  neighbour.
- Chat demo: a request that fails after a billed model call stays counted against the
  hourly and daily limits (only a failure before any call is refunded), and the failure
  log names the HTTP status.
- Logs: failed resource reads and prompt renders no longer log their arguments or
  tracebacks, as failed tool calls already did not.
- `reproduce_workbook`: the attribution line names the licence's own jurisdiction
  (Yukon, Newfoundland and Labrador, Northwest Territories and others), not only
  Canada, Alberta, British Columbia and Ontario.
- `reproduce_code`: a request body that is neither JSON nor form fields now gives no
  script, with a note, instead of a script that silently drops the body; a missing
  response field is an upstream error, not invalid input.
- `cra_charities`: each tool uses the newest list that has the table it reads, business
  numbers accept ASCII digits only, and a truncated directors list says so.
- Smoke scripts: an upstream outage skips only the checks after it, so earlier failures
  still fail the run.
- Downloads stop at their byte cap instead of reading the whole file first and rejecting
  it afterwards: `csv_files` (CER, GC InfoBase, CDC, election results), `remote_zip` (a
  host that stops honouring `Range` no longer makes the server buffer a multi-gigabyte
  archive), and the file readers in bc_lobbyists, recalls, cgc, ircc_monthly, nfd,
  finance_canada, phac_infobase, elections_provincial, cfia, ised_clean_growth, isq,
  nl_stats, cihi, pmra, nrcan_minerals and pmprb. A central directory larger than 64 MB
  is refused.
- A page whose expected content is missing is now an upstream error instead of an empty
  result cached as a success: `cmhc_list_categories` and `cmhc_list_provinces` (24 h),
  CIHI's indicator library (7 days), NL Stats topic pages (6 h), and an Earthquakes
  Canada 404 (which read as "no earthquakes").
- `statcan_surveys_get_survey_metadata`: a 5xx answer is no longer cached for a day.
- `sdmx_get_structure` and `sdmx_get_key_for_dimension`: when the SDMX structure document
  is empty and the dimensions are rebuilt from WDS, every member is read (paged at 2,000),
  not the first 100; a geography or NAICS dimension with more than 100 members used to be
  silently truncated and its OR key incomplete.
- `plan_query`: the French word for gold ("or") no longer matches the English conjunction
  and sends questions to the minerals tools; "yield" and "dollar" alone no longer put the
  Bank of Canada first for "canola yield" or "a million dollar question"; duplicate plural
  terms no longer double-count a topic; "minéraux critiques" and "tps/tvh" match again;
  "London, England" and "Victoria, Australia" are out of scope instead of Ontario or BC.
- `electricity` (Hydro-Québec): the recent-generation and trade queries share the 5-minute
  cache again; the cutoff time was written to the second into the cache key.
- `boc`: a Valet payload missing `seriesDetails`, `groupDetails` or a date column is an
  upstream error naming the field, not a `KeyError`.
- `oeb_get_dataset_file`: a numeric `file` position counts within the chosen release; "0"
  and positions past the end are invalid input. Zero-padded codes stay strings.
- `reproduce_code("reproduce_workbook", ...)` is invalid input and no longer writes a
  workbook as a side effect; `reproduce_workbook` writes header cells as text, so a series
  name starting with "=" cannot become a formula; the Julia POST body is escaped once, so
  a "$" in it yields valid JSON.
- Typed errors where a bare exception or the wrong class escaped: PUMF tabulation
  (DuckDB errors, a missing replicate id variable, cache eviction on Windows), Delta CSV
  rows, CIMT province codes, WDS failed-envelope links and code sets, SDMX 400/403,
  AER daily well licences (a 404 was "did not respond"), DriveBC protocol errors,
  Health Canada non-JSON answers, BC election results, Borealis searches (Solr operators
  in the query are now literal, a 400 is invalid input), CKAN organization lists,
  ECCC coverage 406/409 answers, Competition Bureau weekly rows, CRA charities null
  totals, NRCan Geonames bounding boxes (validated before the request), the arcgis_hub
  download-format probe, and IRCC monthly totals (an unreadable cell is counted and
  noted instead of failing the table).
- French: `transit` stop-time errors, the `_example` template's `lang`, and the CMHC,
  Finance Canada and ISED clean-growth number parsers (a French decimal comma was read
  as a thousands separator or the reverse). Notes in `ab_opendata`, `bc_environment`,
  `bc_lobbyists`, `boc`, `crea`, `eccc_datamart`, `represent` and `transit` now agree in
  gender and number ("lectures limitées") and address the reader as "vous" ("Ne supposez pas",
  "vérifiez"); `bc_lobbyists` says "lobbyisme", and the locked-data message names Statistique
  Canada, not StatCan.
- Website: the home page's chat card no longer widens past its column on phones, and its
  example questions open the chat demo with the question asked instead of doing nothing. The
  chat page asks a `?q=` question on arrival, scrolls to the start of an answer, shows a focus
  ring, and explains a non-JSON gateway error while the host wakes instead of printing a JSON
  parse error.
- `/stats`: `reproduce_code` and `reproduce_workbook` call the server again in-process, and
  that inner call counted as a second call by the caller; it no longer does.
- A response that does not fit a tool's model is an upstream error ("the source answered in a
  shape this tool does not expect"), no longer reported as invalid arguments, and the error
  does not echo the values.
- Retries read `Retry-After` as whole seconds or an HTTP date, the same as the rate-limit
  handling; a header made of non-ASCII digits (such as "²") no longer raises.
- `MAPLE_TRANSPORT` accepts only `stdio` or `http` and `MAPLE_PORT` must be an integer;
  a typo used to start an HTTP server while the client waited on stdin, or bind 8000
  while the health check probed the typo. Other numeric variables warn once when ignored.
- `uvicorn maplestats_mcp.asgi:app` now applies the `MAPLE_REQUIRE_AUTH` refusal and the
  external-bind warning, which only `python -m maplestats_mcp` did before.
- `maplestats-mcp --version` prints the version, as SECURITY.md asks reporters to run.
- A subdomain wildcard in `MAPLE_ALLOWED_ORIGINS` matches an origin with a port.
- CI runs the tests that execute the generated R and Julia scripts on the 3.12 leg; they
  skipped on every run because the runner had neither. `setup-uv` is pinned to the
  Dockerfiles' uv version, every workflow declares `permissions`, Dependabot covers
  `chat/uv.lock`, and `server.json` lists the hosted Streamable HTTP endpoint.
- Docs: the README environment table lists `MAPLE_USAGE_STATS`, the LODE cache variables
  and `MAPLE_EXPORT_DIR`; four broken relative links in `docs/`; the roadmap's release
  and monitoring rows; the connect page's volume count.

### Security

- `reproduce_code`: the tool name is validated against the registry and sanitised before it
  is written into the Stata `log using` line; a crafted name used to inject a `shell` line
  into the generated do-file. The PUMF builder checks the ZIP URL against StatCan's host
  the way the PUMF tools do, instead of emitting a script that downloads and unzips any
  URL it was given.
- `isq`: a table URL is accepted only when its host is exactly `statistique.quebec.ca`;
  a string-prefix check let `statistique.quebec.ca.example.net` and
  `statistique.quebec.ca@example.net` through (server-side request forgery).
- `csv_files` and `nfd` re-check the host allow-list on every redirect hop; the chat demo's
  `/api/chat` requires `Content-Type: application/json` (a cross-site "simple" POST from
  any web page could spend the model budget) and trusts `X-Forwarded-For` only on Render
  or when `CHAT_TRUST_PROXY_HEADERS=1`; its CDN scripts carry integrity hashes and
  DOMPurify is 3.4.17; the Smithery publish step installs from a lockfile with integrity
  checks instead of `npx`; a repeated `X-Forwarded-For` header line can no longer choose
  its own rate-limit bucket.
- `reproduce_code` refuses a redirect, on a request it replays, to anywhere other than the
  request's own site or a file host (never an IP address, localhost or plain http), the rule
  `remote_zip` already applied.

## [0.3.0] - 2026-10-10

### Added

- Issue reporting: a `docs://report-issue` resource and server instructions
  for drafting a bug report when a tool misbehaves. The client shows the final
  text and files it only after the user approves that exact text.
- Prompts follow `lang`, with French bodies, and the eight `docs://` resources
  have French twins.
- Planner: a taxation topic (CRA T1, TFSA, GST/HST, charities) and routes for
  bc_environment, eccc_datamart, health_products and oeb.
- Earthquakes: each result carries a `lookup_id` (the UTC minute the service
  accepts as `eventid`).
- Website: "See it in action" section linking a chat demo, and Claude and
  ChatGPT custom-connector steps on the Connect page.
- Website: touch icon, favicon fallback and web manifest; sitemap `lastmod`.
- Website: a privacy page. Server error logs keep only the exception type, not
  tool arguments or error text.
- Security policy, code of conduct and this changelog. Dependabot keeps the
  pinned actions, Docker base image and Python dependencies current.

### Changed

- Website: moved to <https://maplestats.danielstats.io/>. The old GitHub Pages
  address redirects there, and the hosted server accepts browser calls from
  the new domain only (plus localhost).
- Website: the FAQ's "last updated" date and the About page's "checked in"
  month come from the build date.
- StatCan census notes point `census_tables` users to the 2021 profile.

### Fixed

- Hosted server: rate limits read `X-Forwarded-For` from the right
  (`MAPLE_TRUSTED_PROXY_HOPS`) and apply before the token check; timed-out
  calls count in `/stats`.
- Upstream XML is parsed with defusedxml (Borealis, StatCan Daily, WFS,
  electricity). Bulk downloads and unpacked ZIP members are capped at the
  cache size, and failed unpacking raises typed errors and cleans up.
- Earthquakes: catalogue ids are refused with a message naming the accepted
  minute form. EPCOR: `as_of` is the newest day with a value. Transit: exo's
  moved GTFS feeds.

## [0.2.0] - 2026-10-04

### Added

- 358 tools in 69 modules.

### Changed

- French throughout: errors, notes, provenance, limits and licences of every
  module, the planner's plans and `reproduce_code`'s notes, and the French
  website pages.
- Search: more French function words as stop words, with a parity test for
  the in-page search.
- README: current tool and module counts, every module in the coverage table.
- FAQ: sources not built or removed, and new sources' reuse conditions.

## [0.1.1] - 2026-09-28

### Added

- Case-study pages ("Demos") and release notes on the website.
- Issue templates for bug reports and source requests.
- Registry and listing badges (PyPI, MCP Registry, Smithery, Glama, M8ven).

### Changed

- Near-duplicate Statistics Canada, RDaaS, Bank of Canada and CKAN tools
  merged.
- The three visible tools' descriptions sharpened; English tool discovery
  tested against 98 realistic questions.
- Bank of Canada list tools accept `limit` without a query.

### Fixed

- CDC price CSV with French headers is accepted; an empty Edmonton Police
  Service load-date table now raises a clear "reload in progress" error.

## [0.1.0] - 2026-09-27

First public release: one MCP server for Canadian open data, with
`plan_query`, `search_tools` and `call_tool` in front of every module,
published to PyPI and the MCP Registry.

### Added

- Statistics Canada, Bank of Canada, CMHC, federal agency, provincial,
  territorial and municipal modules, and the CKAN, ArcGIS Hub and Socrata
  portal modules.
- Read-only annotations on every tool.
- PMPRB and Parliamentary Budget Officer modules.
- The bilingual website, generated from the running server.

### Fixed

- Statistics Canada WDS observation release times are read as Eastern time.

[Unreleased]: https://github.com/dsanchezp18/maplestats-mcp/compare/v0.5.0...HEAD
[0.5.0]: https://github.com/dsanchezp18/maplestats-mcp/compare/v0.4.8...v0.5.0
[0.4.8]: https://github.com/dsanchezp18/maplestats-mcp/compare/v0.4.7...v0.4.8
[0.4.7]: https://github.com/dsanchezp18/maplestats-mcp/compare/v0.4.6...v0.4.7
[0.4.6]: https://github.com/dsanchezp18/maplestats-mcp/compare/v0.4.5...v0.4.6
[0.4.5]: https://github.com/dsanchezp18/maplestats-mcp/compare/v0.4.4...v0.4.5
[0.4.4]: https://github.com/dsanchezp18/maplestats-mcp/compare/v0.4.3...v0.4.4
[0.4.3]: https://github.com/dsanchezp18/maplestats-mcp/compare/v0.4.2...v0.4.3
[0.4.2]: https://github.com/dsanchezp18/maplestats-mcp/compare/v0.4.0...v0.4.2
[0.4.0]: https://github.com/dsanchezp18/maplestats-mcp/compare/v0.3.0...v0.4.0
[0.3.0]: https://github.com/dsanchezp18/maplestats-mcp/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/dsanchezp18/maplestats-mcp/compare/v0.1.1...v0.2.0
[0.1.1]: https://github.com/dsanchezp18/maplestats-mcp/compare/v0.1.0...v0.1.1
[0.1.0]: https://github.com/dsanchezp18/maplestats-mcp/releases/tag/v0.1.0
