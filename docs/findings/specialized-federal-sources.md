# Census and specialized federal sources

Findings moved from [`ROADMAP.md`](../ROADMAP.md) on 2026-09-25. Each section
records what was checked, against which live responses, and what the
module does about it. Dates are when a finding was confirmed; the
status in `ROADMAP.md` is the current one.

## Census (StatCan Census Program / Census Profile)

**Status:** Shipped.

Investigated and shipped 2026-09-20. The public Census Profile search tool
(www12.statcan.gc.ca/census-recensement/...) is a legacy server-rendered
ColdFusion (.cfm) app with no JSON API of its own -- confirmed live via
network-request inspection of both its search and profile-table pages, every
one a plain HTML GET. The real access path is a separate, genuinely
documented "2021 Census Profile Web Data Service" -- a standards-compliant
SDMX 2.1 REST API at
`api.statcan.gc.ca/census-recensement/profile/sdmx/rest/`, distinct from
`modules/statcan/sdmx` (a different host, www150.statcan.gc.ca, XML-only,
for generic table/vector data) and from `modules/statcan/wds`/`rdaas`.

New module `modules/statcan/census_profile/` (`statcan_census_profile_*`, 3
tools: search_geography, search_characteristic, get_data) covers 14
geography levels (provinces/territories, census
divisions/subdivisions/tracts, dissemination areas, forward sortation areas,
health/economic regions, federal electoral districts, population centres,
designated places, dissolved CSDs), each with its own geography codelist
(`CL_GEO_<suffix>`, confirmed live for every level), crossed against 2,631
named characteristics (`CL_CHARACTERISTIC`, shared across all levels) and
gender/statistic breakdowns.

Confirmed live end-to-end: Ontario's 2021 population (14,223,942) via
`get_data`, and geography name search for both a province and a census
subdivision (Toronto). Four real quirks handled:

1. `codelist`/`dataflow` metadata resources only return JSON via HTTP
   content negotiation (`Accept:
   application/vnd.sdmx.structure+json;version=1.0`) -- the documented
   `format=jsondata` query parameter only affects the `data` resource;
2. SDMX-JSON here is self-describing but positionally indexed -- a series
   key like "0:0:0:0:0" indexes into each dimension's own per-response
   `values` list, not a global codelist, and attributes (GEO_DESC, TOPIC,
   FLAG, CI_LOW/HIGH, RELEASE_DATE) decode the same positional way, in two
   different embedded-value shapes (coded `{id,name}` vs. plain scalar
   `{value}`) that the client handles generically;
3. the `data` resource is genuinely slow -- confirmed live and reproducible
   across multiple distinct queries at 45-48 seconds via a raw `curl`
   bypassing this client entirely, well past `shared/http.py`'s default
   30-second timeout, so `get_data` passes an explicit 60-second timeout;
4. French output is real and correct but is selected via an
   `Accept-Language` header, not a `lang`/`locale` query parameter
   (`lang=fr` is rejected outright with "Unknown query parameter", confirmed
   live) -- handled internally, so `lang: en\|fr` still works normally from
   the tool's perspective.

Also investigated per a direct request: CensusMapper (the API behind the R
`cancensus` package, referenced in this repository's own `R Code
Conventions.md`) is a third-party (not StatCan) wrapper that requires a free
registered API key for programmatic access -- a real friction point for a
zero-config MCP server that the official SDMX API above does not have. Its
main value-add over the official API is pre-built boundary geometries
(GeoJSON) and unified access to 1996-2021; cross-checking `cancensus`'s own
current source (`R/wds.R`) confirmed it hits this exact same official API
for 2021 data, and only falls back to the keyed CensusMapper API for earlier
years -- a genuine, independent validation of this module's approach.

That same cross-check surfaced one free improvement folded into this module:
the characteristic codelist response already carries a `parent` field for
hierarchical characteristics (e.g. "0 to 4 years" -> parent "0 to 14 years"
-> parent "Total - Age groups of the population"), confirmed live and now
exposed as `CharacteristicMatch.parent_code` at zero extra API cost -- this
was not previously captured. Earlier censuses were investigated as an
explicit follow-up and found to have no equivalent live query API at all:
the full Census Profile SDMX dataflow list contains only 2021-labelled
dataflows (confirmed by listing all 15 the API serves), and `cancensus`'s
own code confirms it needs a registered API key for any year before 2021.

Rather than adopt that key-gated dependency, new module
`modules/statcan/census_profile_archive/`
(`statcan_census_profile_archive_*`, 2 tools: list_geography_levels,
get_download_link) resolves each older year's own official, unauthenticated
bulk-download resolver instead: 2016 uses
`GetFile.cfm?Lang=E&FILETYPE={fmt}&GEONO={code}` (34 geography-level
groupings, confirmed live for the aggregate-dissemination-areas GEONO
despite a real quirk where that response's `Content-Type` header reads
`application/unknown` instead of `application/zip` --
`Content-Disposition`'s attachment filename is the reliable signal there,
not `Content-Type`); 2001/2006/2011 share one resolver,
`comp_download.cfm?CTLG={catalogue}&FMT={fmt}{level_code}`, with the same
query shape and only the catalogue number and available level codes
differing per year (14 levels for 2011, 5 each for 2006 and 2001 -- coverage
genuinely narrows going back in time, confirmed against each year's own
download page).

Live-verified end to end for all four years by actually streaming each
resolved URL and confirming a real file is served. IVT/XML formats for the
older years use a separate catalogue number and numeric scheme from CSV/TAB
(confirmed live) and are not covered -- CSV/TAB already cover the useful,
non-proprietary case. 1996 has no equivalent bulk-download page under the
`census-recensement/<year>/dp-pd/prof/...` URL scheme used by 2001-2016
(confirmed: 404) and was not further investigated.

PUMFs (Public Use Microdata Files) were not pursued in this pass -- they are
individual-record microdata files distributed separately from Census Profile
aggregates and would need their own investigation.

The public Census Profile search tool
(www12.statcan.gc.ca/census-recensement/...) is a legacy server-rendered
ColdFusion (.cfm) app with no JSON API of its own -- confirmed live via
network-request …

## StatCan catalogues, The Daily, Indicators, Delta File, and other documentation

**Status:** Shipped.

Investigated 2026-09-20 per a direct request. The Daily (StatCan's official
release bulletin, www150.statcan.gc.ca/n1/dai-quo/) has no JSON API behind
its own search/calendar pages -- confirmed live, plain server-rendered HTML
-- but StatCan publishes a genuine, documented, unauthenticated Atom feed
family for it at www150.statcan.gc.ca/eng/sc/rss: one feed per subject (30
subjects) plus an "all" feed, each carrying the last 100 days of releases.
New module `modules/statcan/daily/` (`statcan_daily_*`, 1 tool:
get_releases) covers this, confirmed live in both English and French (the fr
feed uses a `-fra.atom` suffix, confirmed live).

One real quirk handled: a feed entry's title/summary are XHTML divs that can
hold inline markup (e.g. a reference period wrapped in its own `<span>`
inside the title, confirmed live), so the client joins all text within the
div rather than only its direct text. Follow-up investigated the same day
per a direct question ("is there a way to get the full historical archive of
the Daily?"): yes -- the release-schedule calendar page
(`n1/dai-quo/cal3-eng.htm`) renders a much deeper history client-side, and
its raw (pre-JavaScript) HTML reveals the actual source via an inline
`eventsjson:` config pointing at
`n1/dai-quo/ssi/homepage/schedule-previous_releases-{eng,fra}.json` -- a
single JSON array, no pagination, confirmed live with 18,222 entries from
2012-03-14 onward (StatCan's own calendar UI separately claims "since April
2012," about three weeks later than the JSON's actual earliest entry).

Added `statcan_daily_search_archive` to the same module, filtering by
title/reference-period keyword and/or a date range; its own `date` field
carries an artificial time-of-day used only to order same-day entries, not a
real timestamp, so the client keeps only the date component. Investigated
further the same day per a direct request to go deeper on catalogues and
documentation. StatCan's individual Catalogue-number resolver (e.g.
catalogue number 11-621-M resolves via a `cgi-bin/IPS/display?cat_num=...`
redirect to a plain HTML landing page at `n1/en/catalogue/{cat_num}`,
confirmed live) has no structured/JSON metadata API of its own -- a Daily
feed entry already carries the resolved catalogue link directly when
relevant, so no separate single-document resolver tool was added.

The real find was StatCan's central "Reference resources" catalogue at
`www150.statcan.gc.ca/n1/en/type/reference` -- the actual home of
"Definitions, data sources and methods" (DSDM) content: 2,031 documents
(technical reference guides, survey documentation, geographic file
specifications), each with a catalogue number, category, description, and
release date, behind a faceted keyword/subject/survey search. It is a plain
Drupal 10 view with no JSON API, but genuinely scrapeable, so it was built:
new module `modules/statcan/reference/` (`statcan_reference_*`, 1 tool:
search_documents).

Two real quirks handled, both confirmed live and reproduced with a bare
`curl`:

1. the search view silently ignores its own `text`/`texte` query parameter
   -- rendering all 2,031 documents unfiltered -- unless the requesting
   session already visited the unparameterized base page first and carries
   the session cookie it sets; this client keeps a dedicated
   `httpx.AsyncClient` (not `shared/http.py`'s shared one) with
   `follow_redirects=True` and warms up each language's session once per
   process before its first real search.
2. The results page renders the same paginated list more than once: one
   combined section holding the actual requested page, immediately followed
   by several more sections that re-list the identical items grouped by
   category -- parsing the whole page naively returned 3x the requested
   `count` in testing (30 items back for a `count=10` request) before this
   was scoped to only the first section. French uses a different URL path
   (plural `type/references`) and a different query parameter name (`texte`,
   not `text`), both confirmed live. General StatCan/Canada.ca site search
   was also checked and is plain HTML with no JSON API of its own (the
   site-search form posts to a shared Government of Canada search results
   page, not a StatCan-specific endpoint) -- not pursued, since the
   Reference resources catalogue above already covers the
   documentation-discovery need directly. Investigated a fourth time per an
   explicit "we cannot leave any StatCan out" request: read StatCan's own
   official "Developers" hub (statcan.gc.ca/en/developers) directly rather
   than continuing to guess at what might exist, and it names its own
   complete API list -- closing four real, confirmed-live gaps this pass.
3. The "Analysis" catalogue (10,841+ analytical articles, "Stats in brief",
   journals and periodicals, at `n1/en/type/analysis`) turned out to be the
   exact same Drupal 10 search engine as Reference resources -- same
   session-cookie quirk, same duplicate-`<details>` quirk, same HTML
   structure, only the path (`analysis`/`analyses`) and query param differ
   -- so `modules/statcan/reference/` was generalized (a shared
   `_search(catalogue, ...)` internal helper, warm-up cache keyed by
   `(catalogue, lang)` instead of just `lang`) and a new
   `statcan_reference_search_analysis` tool added, at effectively zero new
   parsing code.
4. The 2016 Census Profile has its own genuinely separate, live,
   unauthenticated JSON REST API (CPR2016 for data, CR2016Geo for
   geography/DGUID lookup, at
   `www12.statcan.gc.ca/rest/census-recensement/`) -- distinct from the
   SDMX-based 2021 service and from `census_profile_archive`'s 2016
   bulk-download-only coverage, confirmed live end-to-end (Canada's 2016
   population, 35,151,728, matches the known published figure). New module
   `modules/statcan/census_profile_2016/` (2 tools: list_geographies,
   get_data; module since removed) covered all 12 geography levels and 14 topics, with separate
   total/male/female values and suppression symbols preserved. Removed
   2026-10-10 (see the census data tables section below): www12 now answers
   automated clients with a bot challenge, 503 errors or timeouts.
5. The Delta File (`www150.statcan.gc.ca/delta/{YYYYMMDD}.zip`, StatCan's
   own "preferred mechanism ... for large updates") is a deterministic daily
   bulk-update archive containing every table/vector data and metadata
   update released that business day; new module `modules/statcan/delta/` (1
   tool: get_file_link) resolves the URL for a given date and confirms
   existence via a HEAD request rather than downloading the file just to
   check -- files only exist for business days with a release, confirmed
   live (a Sunday 404s cleanly). This module keeps its own small httpx
   client with `http2=True` and `follow_redirects=True`, since the delta
   path 301-redirects to a canonical URL and `www150.statcan.gc.ca` needs
   HTTP/2 offered in the TLS handshake (the same host-level quirk
   `shared/http.py`'s own docstring documents for a different endpoint).
6. StatCan's official Indicators JSON feeds
   (`ind-all.json`/`ind-econ.json`/`ind-hp.json`, the same feeds powering My
   StatCan, StatCan's own home page, and The Daily's indicator widgets) are
   genuine, documented, unauthenticated current-value feeds for named
   indicators (population, CPI, GDP, trade, unemployment, etc.) with growth
   rates and a link back to the releasing Daily article; new module
   `modules/statcan/indicators/` (1 tool: get_indicators) covers all three
   curated datasets, confirmed live (2,362 indicators in "all"), resolving
   each entry's bilingual `{"en", "fr"}` fields to the requested language
   rather than exposing them raw.

Two more items from the same Developers page were checked and found to need
no new code: the 19 "Real-time data tables" (revision-history vintages for
key economic/social series) are ordinary StatCan tables with their own
productIds (e.g. `12-10-0165` for real-time merchandise trade), already
fully reachable through the existing `wds_`/`sdmx_` tools. The "Results and
documentation of surveys and statistical programs" A-Z directory
(`n1/en/type/surveys`, `n1/fr/type/enquetes`, ~899 surveys confirmed live,
active and inactive) was initially deferred as a genuinely different
alphabetical-directory shape (no `#ndm-results`, confirmed live) -- closed
in a later pass triggered by noticing its per-survey detail page
(`n1/en/surveys/{id}`) links to a "Related information" source at
`www23.statcan.gc.ca/imdb/`.

That turned out to be IMDB (Integrated Metadata Base), a genuinely separate,
older Perl-CGI system (`p2SV.pl` for English, `p2SV_f.pl` for French -- a
`lang=fr` query parameter has no effect, confirmed live) holding the actual
"Definitions, data sources and methods" content for every survey: status,
frequency, description, target population, sampling, data sources, data
accuracy, and subjects. Confirmed live that the directory's numeric ID is
exactly IMDB's own "Record number" for the same survey (id 5108 resolves to
"Aboriginal Children's Survey" on both systems), so the directory is the
correct way to discover IDs.

New module `modules/statcan/surveys/` (2 tools: search_surveys,
get_survey_metadata) covers both; the survey directory listing needs the
same session-cookie warm-up as Reference/Analysis, while IMDB itself needs
none. Full methodology sections are linked via `detail_url` rather than
parsed, since they are long prose better read directly than flattened into
fields. One real quirk caught by the live smoke test: an unknown survey ID
redirects through StatCan's own dedicated error page
(`.../error-erreur/stc_srvmsg404.html`), which itself answers HTTP 500 due
to a broken redirect chain on their end (302 -> 301 -> 500, reproduced
identically with a raw curl) -- this is IMDB's deterministic "no such
survey" signal, not a generic failure, and had to be special-cased (matched
on the final redirected URL) to surface as NotFound rather than
UpstreamError.

2026-09-25: `statcan_reference_get_document_formats` (a catalogue number's
HTML/PDF links) was removed, since the server serves data, not documents;
PUMF downloads come from `statcan_pumf_list_files`. The Daily (StatCan's
official release bulletin, www150.statcan.gc.ca/n1/dai-quo/) has no JSON API
behind its own search/calendar pages -- confirmed live, plain
server-rendered HTML -- but …

## NRCan National Burned Area Composite (NBAC)

**Status:** Removed 2026-12-01. NRCan took the `public:nbac` layer off the
CWFIS GeoServer (its WFS capabilities no longer list it, and a `GetFeature`
for it answers "Feature type public:nbac unknown"). The composite is now
published only as rasters and a summary workbook under
`cwfis.cfs.nrcan.gc.ca/downloads/nbac/`, so `nrcan_nbac_query_fires` was
removed. Area burned by province and year is in `nfd_query_table` (table
3.2.1). The notes below record what was built.

Investigated and shipped 2026-09-20 in response to a direct request (BC
wildfire polygons/dates/adjusted burned area, 2017-2024, for a
school-district-level analysis). Confirmed live this is served by the
Canadian Wildland Fire Information System's GeoServer instance
(cwfis.cfs.nrcan.gc.ca/geoserver, layer `public:nbac`) via standard OGC WFS
2.0 -- the first WFS-platform source in this codebase, so a new
`shared/wfs.py` adaptor was built rather than forcing it into the
ArcGIS/CKAN/Socrata/Opendatasoft shape.

`nrcan_nbac_query_fires`, 1 tool, filters with a standard CQL expression
against NBAC's own fields (e.g. `admin_area = 'BC' AND year >= 2017 AND year
<= 2024`, confirmed live: exactly 3,066 matching BC fire records). Two real
quirks handled: every WFS error (a malformed `CQL_FILTER`, an unknown layer)
answers HTTP 400 with an OGC XML `ExceptionReport`, not JSON, regardless of
the requested `outputFormat` -- `shared/wfs.py` parses the XML to surface a
real message instead of failing to decode it as JSON; and NBAC's date fields
(`hs_sdate`, `ag_sdate`, `capdate`, etc.) carry a trailing literal "Z" on a
plain calendar date (e.g. "2024-08-12Z"), which `date.fromisoformat` rejects
unless stripped first.

`include_geometry` defaults to false (NBAC's full polygon shapefile export
exceeds 1GB) and reprojects to plain lat/lon (EPSG:4326) when a caller does
request geometry, using WFS's own `propertyName`/`srsName` parameters rather
than a client-side filter.

## ISED Office of the Superintendent of Bankruptcy (individual bankruptcy records)

**Status:** Blocked.

Investigated 2026-09-20 per a direct request: the OSB's Bankruptcy and
Insolvency Records Search (ised-isde.canada.ca) requires an account and
charges a minimum $8 per search, confirmed via its own documentation --
paywalled and authentication-gated, not open data, and this project will not
automate account creation or payment. See the ISED row above for the free,
open, aggregate insolvency statistics that remain available instead.

Investigated 2026-09-20 per a direct request: the OSB's Bankruptcy and
Insolvency Records Search (ised-isde.canada.ca) requires an account and
charges a minimum $8 per search, confirmed via its own documentation --
paywalled and …

## Health Canada (public health CKAN data)

**Status:** Shipped (via `ckan_*`).

Investigated 2026-09-21 to correct an over-broad reading of this roadmap's
federal-scope note (see the Federal section intro above). Confirmed live
`hc-sc` publishes 2,983 datasets on the federal CKAN catalogue, already
reachable via `ckan_search_datasets(fq="organization:hc-sc")` -- same
pattern as CRTC/CRA/OSFI/Elections Canada. Spot-checked live: recent titles
skew public-health-surveillance rather than individual medical records --
airborne radionuclide monitoring, cannabis compliance/enforcement and
inspection data, new-psychoactive-substance and illicit-drug-landscape
reports (ketamine, benzodiazepines, medetomidine/xylazine trend analyses),
ice-arena air quality studies, a bilingual labelling lexicon, pesticide
product information.

The narrower exclusion this roadmap's Federal section still means stands:
Health Canada's Drug Product Database, the per-record recalls/safety-alerts
lookup tool, and the nutrient file are record-lookup-shaped products outside
CKAN's dataset model (and, per the original 2026-09-14 scoping call, out of
scope regardless) -- not a reason to treat the rest of `hc-sc`'s CKAN
catalogue as unavailable. PHAC (`phac-aspc`, 761 datasets) is reachable the
same way and was not investigated further in this pass. (The
recalls/safety-alerts site was later shipped as `recalls_*` on 2026-09-26;
see [its section](#government-of-canada-recalls-and-safety-alerts).)

## PHAC Health Infobase

**Status:** Shipped.

Checked and shipped 2026-09-26 as `modules/phac_infobase/`
(`phac_infobase_list_datasets`, `phac_infobase_describe_dataset`,
`phac_infobase_query`).

The site lists its 211 products in `/src/json/articles.json`. Each of
the 130 non-blog product pages and its local scripts was fetched and
searched for `.csv`, `.json` and `.zip` references (mostly `d3.csv(...)`
calls and "Download data" links). The module reads a curated catalogue
of 78 files with stable names, 9 of them also in French: respiratory
viruses (RVDSS laboratory detections, FluWatch+ outbreaks, FluWatchers,
severe outcomes, SPRINT-KIDS, CNISP sentinel hospitals), wastewater
(weekly, daily, latest trends), opioid and stimulant harms, supervised
consumption sites, CSUS, CPADS and CSADS survey indicators, tobacco
sales, measles, mpox, tuberculosis, emerging respiratory pathogens,
enteric outbreaks, notifiable diseases 1924-2016, hepatitis C treatment,
vaccine adverse events, cancer statistics, Health of People in Canada,
the risk factor atlas, the 2018 CCDI, PASS and congenital anomalies
snapshots, positive mental health, archived COVID-19 cases, testing,
hospital capacity and vaccination (last updated 2023-2024), and report
figures added 2026-11-19 (see below).

Overlap with `ckan_*`: open.canada.ca lists 68 resources on
health-infobase.canada.ca. Of the catalogued files, only the COVID-19
download, hospital capacity and vaccination coverage files, the COVID-19
wastewater archive, the 2018 snapshots, the opioid ZIPs and the
notifiable disease extract are there. The current respiratory,
wastewater, measles, mpox, tuberculosis, CNISP, vaccine safety and
substance use survey files are not.

Quirks, all covered by mocked tests:

- A missing file answers HTTP 302 to `/404.html` (HTTP 200 HTML), never 404.
- Encodings: UTF-8 with and without a BOM; Windows-1252 for the French
  opioid ZIP, the 2018 snapshots and the enteric outbreak list; DOS code
  page 850 for the French congenital anomalies file.
- Suppression and missing markers: `Suppr.` and `n/a` (opioid harms),
  `Mas.` (masqué, 4,543 cells) and `n.d.` (its French file), `X` (vaccine
  safety), `N/A`, `-` and `>=99` (COVID-19). They are returned as
  published and listed with their meaning.
- French 2018 snapshots use decimal commas (`12,2`); other French files
  use points.
- Headers: an empty first column of R row numbers (tuberculosis),
  hundreds of empty trailing columns (the French positive mental health
  file is 16 MB because of them), a misspelled `Mesure_Spéficique` in
  the French opioid file, accents in ZIP member names
  (`DonnéesMéfaitsSubstances.csv`) and `Copy of HoPiC 2025_...` member
  names in the Health of People in Canada ZIP.
- Periods: week-ending dates, `2026 Q1` (`2026 T1` in the French opioid
  file), `2026 (Jan to Mar)`, `2015-2018`, school and survey years
  (`2024-2025`).
- The French opioid file mixes apostrophes within a column (`Visites au
  service d’urgence`, `Services médicaux d'urgence (SMU)`) and writes
  `Terre-Neuve et Labrador`; filters ignore apostrophe style and province
  names ignore hyphens and spaces. Rechecked 2026-09-26 with `lang="fr"`:
  before these fixes, quarter bounds, `geography="NL"` and a filter typed
  with a straight apostrophe all returned no rows.
- Dashboards publish one-line "update date" files; the HTTP
  Last-Modified header carries the same information and is used instead.

`reproduce_code` (added 2026-09-27) writes scripts that reapply what
`phac_infobase_query` does, instead of only downloading the file: the
same catalogue file (EN or FR, the ZIP member, or the CNISP JSON route),
decoded with the encoding the tool used, read as text with the same header
and blank-row rules, then the same exact-value filters (folded for case,
accents and apostrophes), province match, date bounds, most-recent-rows
limit and column choice. Markers stay as published and are listed with
their meaning; numbers are converted afterwards, with decimal commas for
the French 2018 snapshots. `phac_infobase_describe_dataset` gets the whole
file and its summary; `phac_infobase_list_datasets` gets no script (it
reads the catalogue) and lists the file URLs. Checked live on 12 calls
(English and French CSVs, both opioid ZIPs, a CNISP table, Windows-1252,
code page 850, decimal commas, `2025 T2` bounds, rows without dates, the
16,384-column French file): the Python script, Stata's Python block run
line by line, R 4.3 and Julia 1.11 each returned the tool's rows, value
for value. Two fixes came from those runs: R reads the ZIP through
`unz()` and writes non-ASCII names as `\u` escapes, because under a
non-UTF-8 locale it could not find the French member or its accented
columns; Julia uses ZipArchives because ZipFile rejects the French
archive's non-UTF-8 member name. Stata itself was not run.

The site also has a documented API (`/api/`, quick-start page in beta)
over four databases: `opioids`, `cnisp-vri`, `wastewater` and `CYPC`.
`/api/<db>` returns the table list and `updatedAt`, and
`/api/<db>/table/<table>` returns a whole table as JSON (nulls for empty
cells). Only the small CNISP viral respiratory infection tables are read
this way. The CYPC cancer tables are 140-230 MB and the opioid table 36
MB (the 178 KB ZIPs carry the dashboard's data in English and French),
so they are not used. The API
also exposes a free-form SQL route and a cache-reset route; the module
uses neither.

Dashboards with no downloadable data:

- Canadian Chronic Disease Surveillance System data tool: ASP.NET
  WebForms postbacks rendered with JSCharting; open.canada.ca has only
  its case definitions (XLSX).
- The current CCDI, perinatal health indicators, positive mental health,
  suicide surveillance indicator framework, health inequalities and
  congenital anomalies data tools: the same platform. CCDI, PASS,
  positive mental health and congenital anomalies have 2018-2019
  snapshots under `/open/` (catalogued).
- STBBI surveillance dashboard: HTML tables only.
- Notifiable Diseases Online (diseases.canada.ca/notifiable): data to
  2023 is embedded in its page scripts (`ndc_ppd_en.min.js`, about 490
  KB) and the CSV is built in the browser. The 1924-2016 CNDSS extract on
  health.canada.ca is the latest file (catalogued).
- Drug Analysis Service and CIPARS: date-stamped file names
  (`YearlyCounts_20260105.csv`, `Figure_1_CIPARS_R_Combine_12_02_2025.csv`)
  that change with each update; not catalogued. CIPARS ZIP downloads were
  not checked.
- `/oral-health/` answered HTTP 403.

Three catalogued files carry a year in their name and will move with the
next release (`TB_incidence_by_PT_2015-2024.csv`,
`reformatted_data_2025.csv`, `HoPiC-data-2026.zip`); the live smoke test
reports them as NotFound when that happens.

Report figures, added 2026-11-19 after reading each file live: 23 small
English CSVs (French labels in their own columns) that the interactive
reports load with `d3.csv`. Trends in perinatal health during the
COVID-19 pandemic: `covid_phi_fig1` to `fig6` and `fig2b` (live births,
admissions, length of stay, c-sections, inductions, hypertension and
diabetes, infant outcomes; `Period` is a March-to-February year and is
filtered as a value). Cold-related injuries: deaths, hospitalizations and
ED visits per 1,000,000. PTSD's impact on Canada's workforce: the four
AWCBC lost time claim files (`ptsd-awcbc/`). CARSS antimicrobial
resistance: nine of the report's figure files (MRSA incidence and
resistance, VRE, CPE, E. coli and K. pneumoniae urine isolates,
C. difficile, gonorrhoea, TB drug resistance, S. pneumoniae). Left out:
`covid_phi_fig7.csv` (commented out in the page script, answers with the
404 page); the PTSD data tool's `PTSD.csv`, `prevalence*.csv` and
`population*.csv` (all answer with the 404 page); the PTSD survey tables
(`PTSD_tables_SMHSE_ENG.zip` holds an XLSX, which the reader does not
parse); the other 60-odd CARSS figure files (AMU and the remaining AMR
figures repeat these shapes; `graph-metadata.csv` lists them); the
GASP and ESAG pages (no data file found in their scripts).

Checked values: apparent opioid toxicity deaths in Canada in 2023 are
8,083 in the 2026-09-22 file; tuberculosis incidence in Nunavut in 2024
is 87.5 per 100,000 (36 cases); the measles file of 2026-09-21 counts 311
cases in Alberta this year.

Terms: Health Infobase pages link the Canada.ca terms and conditions;
the files also listed on open.canada.ca carry the Open Government
Licence - Canada.

## ESDC (Employment and Social Development Canada)

**Status:** Shipped (via `ckan_*`).

Investigated 2026-09-21 for the same reason as the Health Canada row above.
Confirmed live `esdc-edsc` publishes 266 datasets on the federal CKAN
catalogue, already reachable via
`ckan_search_datasets(fq="organization:esdc-edsc")`. Spot-checked live: Job
Postings Advertised on Canada's National Job Bank Website, Canada Education
Savings Grant (CESG) beneficiary/payment statistics by province and Forward
Sortation Area, RESP contribution/withdrawal statistics by Forward Sortation
Area, historical minimum wage rates, Old Age Security (OAS) benefit-amount
tables, Canada Pension Plan (CPP) benefit counts by place of residence and
type, and Temporary Foreign Worker Program (TFWP) Labour Market Impact
Assessment statistics including a Negative-LMIA employers list back to 2014.

None of the TFWP/CPP/CESG resources checked are DataStore-active (bulk
CSV/XLSX/XLS only, confirmed live across the full quarterly TFWP series), so
`ckan_get_dataset` remains the access path for these, same as ISED's and
CRA's other bulk statistical exports.

## CMHC

**Status:** Shipped.

Housing Market Information Portal (HMIP, www03.cmhc-schl.gc.ca/hmip-pimh), a
legacy ASP.NET MVC/Kendo UI portal with no JSON API: `cmhc_*`, 5 tools (list
categories, get table options, list provinces, list metropolitan areas, get
table data) covering
Rental Market Survey vacancy rates/rents, new housing starts/completions,
secondary rental market, seniors' rental housing, and
population/core-housing-need indicators, for Canada, by province and by
metropolitan area, as a time series or current cross-tab.

No hardcoded table catalogue — categories and their valid breakdowns are
discovered live from HMIP's own navigation, and each table's `TableId` is
resolved live from an embedded JSON blob rather than a hand-built lookup (the
`mountainMath/cmhc` R package, read as the "existing community access pattern"
this row asked to investigate, keeps a hand-built table registry instead).
Verified live 2026-09-19: an unresolvable category/geography/TableId returns
HTTP 500 with an ASP.NET error page, not a clean 404; the CSV export is cp1252
(Windows-1252) encoded, not UTF-8 or strict latin-1 (confirmed against a real
em-dash byte); a cell can hold a suppressed ("**") or not-applicable ("++")
marker instead of a number;
`lang` genuinely changes category names (not just prose) since HMIP's
`/en/`/`/fr/` categories are different strings per language.

City level (2026-11-03): the province breadcrumb (`POST
/Navigation/Breadcrumb` with `id` and `geographyType`) links each level's
"expand" list, which led to `/Navigation/MetsByProvince/{province id}`: a
province's metropolitan major areas as `a[data-type="MetropolitanMajorArea"]`
anchors (225 across Canada, 65 in Ontario, Toronto = 2270, Barrie = "0120"
with its leading zero). HMIP's geography type name is `MetropolitanMajorArea`
(code 3); `"CMA"`, `"Cma"`, `"Centre"` and `"Metro"` answer HTTP 500 ("Enum
value '0' is invalid for type ... GeographyType"), so the module translates
those names. Found after the chat demo's model failed the Toronto rent
question by passing `geography_type="CMA"`, `geography_id="Toronto"` and
`column_field="Bedroom Type"`; all three are now accepted.

The separate `www.cmhc-schl.gc.ca` "Data Tables" Sitecore document catalogue
is now also shipped (added 2026-09-19) as `cmhc_dt_*`, 3 more tools (list
tables, get table detail, resolve a download link) covering Rental Market
Survey and Household Characteristics official per-edition Excel publications
(72 tables listed across the two categories; Canadian Housing Survey tables
are not yet mapped). Two page templates exist: 20 tables have geography and
edition selects, and 52 are single-file report pages (a hidden document id,
resolved through `api/Sitecore/PubsAndReports/GetReportFileUrl`). Until
2026-10-03 only the first template was read, so those 52 failed; all 72
resolved a download link in a live check that day. Discovery reads geography/edition options and a
table's default download link directly from static HTML (Sitecore item
GUIDs, a different id scheme from HMIP's small integers); resolving any
historical edition's download link uses the site's own resolver API
(`api/Sitecore/PubsAndReports/GetFileDetails`), found via live
network-request inspection of the rendered page rather than documentation —
confirmed live this was necessary: guessing a filename from the current
pattern works for recent editions but fails for at least one older one whose
filename omits a suffix later editions have.

Audited 2026-09-19 against the reference `mountainMath/cmhc` R package's own
source (not just its docs) and found/fixed a **critical CSV-parsing bug**:
the earlier parser assumed every table's CSV export doubles each value
column with a trailing quality-flag column (`header[1::2]`) — true for
statistically-sampled Rental Market Survey tables, but a census-style
administrative table (Starts and Completions Survey, which counts every
issued permit rather than sampling) has no flag columns at all, and the
blind pairing silently misaligned and corrupted every value from the second
column onward (confirmed live against a real Starts-by-CMA table: Barrie's
"Row" starts read as 0 with flag "60" instead of the correct 60 with no
flag).

Replaced with a per-column header walk that only pairs a value column with a
flag when the following header cell is genuinely empty. Also fixed two
related parsing gaps found the same way: values ≥1,000 use a thousands-comma
inside a quoted CSV field (`"1,013"`) which `float()` rejects unless
stripped, and a bare `"-"` is CMHC's own notation for a real, counted zero,
not a suppressed value — both confirmed against the reference package's own
`parse_numeric()` helper and re-verified live.

Also added `"n/a"` to the suppressed-value tokens (`"**"`/`"++"`) on the
same cross-check. Added a genuine capability gap the audit surfaced:
`cmhc_get_table_data` now accepts an optional `filters` dict (e.g.
`{"dwelling_type_desc_en": "Row"}`, `{"season": "April"}`), validated
against and passed through to HMIP's own `AppliedFilters[i].Key`/`.Value`
POST params — confirmed live these genuinely change returned values
(national rental vacancy rate for "Row" dwellings differs from "Apartment"
for the same period), a capability the reference R package exposes but this
module previously did not. |

## CRTC

**Status:** Shipped (via `ckan_*`).

Investigated 2026-09-19: CRTC's Communications Monitoring Report data
(telecom/broadcasting sector revenue and subscriber counts, wholesale/retail
pricing, mobile and broadband availability) is not a separate platform -- it
is already published as 95 ordinary datasets under the `crtc` organization
on the existing federal open.canada.ca CKAN catalogue, confirmed live
end-to-end through this codebase's own `ckan_federal` client (not just a raw
API check): `search_datasets(fq="organization:crtc")` returns real packages
(e.g. "Telecommunications Sector – CMR", "Current Trends in Communications
Industry, Quarterly Results – CMR") each carrying genuine downloadable
CSV/XLSX/DOCX/PDF resources under an Open Government Licence.

No dedicated module needed -- same pattern as IRCC's non-Express-Entry
datasets, already documented above. (A dataset title appearing to contain a
corrupted character while debugging this was a false alarm: `ord()` on the
in-memory string confirmed the correct codepoint U+2013 -- the apparent
corruption was this session's Windows cp1252 terminal failing to print an en
dash, not a real decoding bug in the client or the source data.)
Cross-checked directly against crtc.gc.ca/eng/industr/stats.htm (the CRTC's
own "Surveys and statistics" landing page): its own "Find a CRTC dataset on
Open Data" link points straight at `search.open.canada.ca` filtered to CRTC,
confirming the CRTC itself treats that CKAN catalogue as canonical for
public data -- not a gap this session found by accident.

That page also links to several HTML report pages hosted on crtc.gc.ca
itself (Broadcasting financial summaries at `/eng/industr/fin.htm`,
Aggregate annual returns at `/eng/industr/ann.htm`, Video-on-demand
aggregate statistical data at `/eng/industr/video.htm`, Production reports
by large ownership groups, annual/monthly broadcasting reports) that are not
mirrored on CKAN -- but crtc.gc.ca itself sits behind a Cloudflare Turnstile
challenge that re-triggers on every navigation and did not reliably clear
even in an interactive, real-browser session (it passed once, then
re-blocked the very next page load) -- the same "genuinely blocking
automated access" category as gov.nu.ca (see the Nunavut row above), not a
source a deployed client could hit reliably.

Not pursued further for that reason.

Investigated 2026-09-19: CRTC's Communications Monitoring Report data
(telecom/broadcasting sector revenue and subscriber counts, wholesale/retail
pricing, mobile and broadband availability) is not a separate platform -- it
is already …

## CRTC telecom prices and market indicators (telecom_prices)

**Status:** Shipped (`modules/telecom_prices/`, 5 `telecom_` tools).

Investigated 2026-10-27 for the backlog item on mobile and Internet plan
prices, data allowances, revenue per GB, usage, subscribers, competition and
low-cost plans. Question used to judge it: "how have mobile plan prices
changed since 2020?"

What exists and how it is published (all checked live):

- **CRTC year-end price survey** (open.canada.ca dataset
  `8bde476f-49e1-455d-9705-77e6ffab72ca`, "Year-End Monthly Reported Prices
  for Internet and Mobile services - CMR (2016-2022)", although the workbook
  now runs 2016-2025, version 11 of 2026-05-14). One bilingual XLSX: every
  reported price by provider, community and plan (35,000 rows), and average
  sheets for mobile (by data allowance, talk-only to 200 GB, and by 3G, LTE,
  5G or "lowest price") and Internet (by speed tier, 5/1 to 2,500/15 Mbps),
  by province or territory, urban, rural and national. Method (data
  dictionary PDF; the English resource links to the French PDF): providers
  report the lowest non-promotional price meeting each basket in 24 urban
  centres and 55 rural communities; national = mean of urban and rural
  averages. Baskets changed: before 2019 the 1 GB basket required 450
  minutes and 300 texts; 10 GB was added in 2019, 20 and 50 GB in 2020, 75
  and 100 GB in 2024, 150 and 200 GB in 2025; 5G prices start in 2020. Labels are
  inconsistent ("Urbain / Urban" against "Urban" for 2025; "Forfait voix"
  against "Plan voix"); missing averages are "--". National 5 GB "lowest
  price" average: $46.91 (2020), $43.81, $46.05, $43.80, $27.18, $30.08
  (2025).
- **City (CMA) prices, "Prix-Prices" sheet** of the same workbook (checked
  2026-10-27): 35,361 rows, 2016-2025, columns Year, Entity, Region, Census
  metropolitan area, Province, Forfait, Plan, Reported monthly price, Brand,
  Speed, Channels. One row per provider, brand and (for mobile) network,
  3G, LTE or 5G, in the Speed column; Internet plans are speeds; 1,843 TV
  rows (IPTV, DTH, Cable). The "census metropolitan area" column holds the
  24 urban CMAs on urban rows and one of 55 rural communities (101 in 2017)
  on rural rows; no name is in both. 2016-2023 have all 24 CMAs; 2024 and
  2025 only 13, one per province or territory (Calgary, Vancouver,
  Saskatoon, Ottawa-Gatineau, Montréal, Hamilton, London, Kitchener-Waterloo,
  Oshawa, Windsor and St Catharines - Niagara are gone). Entity is blank in
  every 2016 row; 164 rows have no price (55 urban TV rows in 2020 among
  them). Mobile plan labels alternate between "50GB Plan" and "50GB".
  The CRTC publishes no city averages. `telecom_get_city_plan_prices`
  computes them: `average_price` is the plain mean of the rows (every
  brand and network once), which reproduces a government analyst's figures
  exactly (50 GB in 2024: Edmonton 36.75, Toronto 36.75, Winnipeg 35.57,
  Regina 40.20, Victoria 36.75, Québec 37.67; 2022: Calgary 84.17,
  Ottawa-Gatineau 72.50). `lowest_per_provider_average` keeps each
  provider's lowest price first, which is how the CRTC computes its
  "lowest price" averages: Edmonton's 2024 value (37.00) equals the CRTC's
  Alberta urban average, as Calgary's 2022 value (83.75) does, and the
  CRTC's LTE average for Alberta in 2024 (34.33) is the per-provider mean of
  the LTE rows. When a CMA has no rows for a year the tool says so in its
  notes and points to the province's urban average in
  `telecom_get_plan_prices`, which since 2024 rests on that one CMA.
  Rural communities and TV prices are not served by a tool.
- **Retail Mobile Sector** and **Retail Fixed Internet Sector** (datasets
  `09a45d61-...` and `8a80c08b-...`, titles say 2013-2022, data run to
  2024): one workbook per language, a contents sheet and one tab per
  infographic, figure, table and supplementary table. Mobile revenue per GB
  (MB-S3: $8.73 in 2020, $4.49 in 2024), ARPU (MB-F12), data usage (MB-F15),
  subscribers (MB-S5), market shares of Bell, TELUS, Rogers and others
  (MB-S1, MB-F2), distribution of subscribers by plan size (MB-F7), churn;
  Internet revenue per GB (N-S4), revenues, usage, overage fees, speeds.
  Years from 2020 are marked "(MP)" ("(TM)" in French): the CRTC counts
  mobile phone services only from then. Shares are stored as fractions.
  French figure tabs are "G" (MB-G12) where English ones are "F".
- **Current Trends, quarterly** (dataset `cb02d3b1-...`, version 17 of
  2026-08-21, 2014 Q1 to 2026 Q1): one bilingual workbook (mobile, Internet,
  wireline voice, TV distribution); rows unsorted; revenues, subscribers,
  lines, minutes, wireless data traffic (GB). The survey covers the entities
  with the top 90% of revenues (dataset description).
- **StatCan CPI**: table 18-10-0004-01, "Cellular services (2017=100)",
  Canada vector **v1212387935** (87.1 in January 2020, 48.1 in September
  2026); Internet access services v41693216; telephone services v41691070;
  communications v41691069. The table also lists "Cellular services
  (202304=100)" (member 381), but WDS has no Canada series for it (checked
  2026-10-27). Reachable with `wds_get_data_from_vectors`.
- **ISED price comparison studies** (annual; the 2025 edition is the 18th,
  ised-isde.canada.ca/site/strategic-policy-sector/...): HTML report with 68
  tables (Canadian prices by region and basket level 2020-2025, and
  international comparisons) plus a PDF. Basket levels are redefined between
  editions (the 2025 edition's Level 2 averages five levels of the 2023
  edition for 2020-2022), cells carry typos
  ("202 4") and row spans. ISED's terms allow non-commercial reproduction
  with attribution and do not forbid automated access, but a parser would
  be brittle and the CRTC and StatCan data answer the same question, so it
  is cited in the planner caveats, not read by a tool.
- **Government of Canada 2 to 6 GB price tracking** (ISED "Telecom services
  price tracking" page): quarterly prices of Fido, Koodo and Virgin 2, 4 and
  6 GB plans against the early-2020 benchmark ($50, $55, $60), February 2020
  to March 2022, one 34 KB XLSX (last updated 2022-04-29). The 25% target was
  met in December 2021 and tracking ended; StatCan's cellular CPI continues
  it. Not built: a finished, three-brand series.
- **Low-cost and occasional-use plans** (Telecom Regulatory Policy CRTC
  2021-130; Bell, Rogers, TELUS and SaskTel report semi-annually on them):
  the CRTC's pages (crtc.gc.ca/eng/phone/mobile/occa.htm and the reports)
  answer HTTP 403 with a Cloudflare "Security Check" page to every automated
  request, as recorded in the CRTC section above. Out: not reachable for
  automated access. The CRTC's open.canada.ca datasets hold no low-cost plan
  data (searched "low-cost", "occasional use").

Why a module and not only routing: before it, `search_tools` sent "cell
phone plan prices", "average revenue per GB of mobile data" and "prix des
forfaits de téléphonie mobile" to the Ontario electricity rates and dairy
butter price tools, because no tool's docstring named telecom. The generic
CKAN reader does read the XLSX resources (the "CSV" resources are ZIPs it
refuses), but returns the "Source:" and note lines as data rows, the wide
year tables with "2020 (MP)" headers and Growth/CAGR columns as they are,
the quarterly rows unsorted, and the price labels unreconciled. The module
gives one call per answer with the method and the comparability breaks
stated (`telecom_get_plan_prices` takes several provinces at once, and
`telecom_get_city_plan_prices` several CMAs, for comparisons); `plan_query` has a telecom topic (English and French) that starts
with `telecom_get_plan_prices` and adds the CPI vector.

Terms: the four CRTC datasets are under the Open Government Licence -
Canada (`ca-ogl-lgo`); applications.crtc.gc.ca serves the files without the
challenge that blocks crtc.gc.ca; its robots.txt disallows only internal
paths.

## CER (Canada Energy Regulator)

**Status:** Shipped.

Shipped 2026-09-23: `modules/cer/` (2 tools). The CER has no query API; it
publishes bilingual CSVs under cer-rec.gc.ca/open/ and /ouvert/, catalogued
as open.canada.ca's `cer-rec` organization (84 datasets).
`cer_list_datasets` finds datasets through the federal CKAN client and
returns their CSV URLs in the requested language; `cer_query_file` reads any
CER CSV with exact column filters, a Date/Year range, column selection and
most-recent-N rows (pipeline throughput and capacity, exports, tolls,
incidents, refinery runs, Energy Future).

Quirks: French files are Windows-1252 while English ones are UTF-8 with a
BOM; some headers carry trailing spaces; a mistyped path returns HTTP 200
with an HTML page; legacy neb-one.gc.ca links 301 to cer-rec.gc.ca.

## CRA (Canada Revenue Agency)

**Status:** Shipped (via `ckan_*` + new `ckan_datastore_search`).

Investigated 2026-09-20, then investigated again in more depth after an
initial pass under-scoped this row: CRA's tax-filer statistics (333 datasets
under the `cra-arc` organization -- T1/T2 filing compliance, GST/HST
statistics, Canada Child Benefits, TFSA statistics, trust statistics, annual
lists of registered charities back to 2010) are ordinary datasets reachable
via `ckan_search_datasets(fq="organization:cra-arc")`, as first found. The
deeper pass found something the first one missed: several of these datasets
carry **DataStore-active** resources -- confirmed live that the "2024 List
of charities" package alone has 19 such resources, including a 569,000+ row
charity directors/officers table, genuinely queryable row-by-row (not just
downloadable as one CSV) via CKAN's own `datastore_search` action.

This capability did not exist anywhere in this codebase before this session
-- no CKAN module here, federal or provincial, had a
`datastore_search`-backed tool, only a `datastore_active` metadata flag on
some of them. Added `ckan_datastore_search` to the federal module
(`ckan_federal/{schemas,client,tools}.py`, plus a `datastore_active` field
now on every `ResourceInfo`) so a caller can filter a charity's directors by
business number directly, confirmed live end-to-end.

Two real quirks handled: `filters` (exact-match, JSON-encoded) works at any
resource size, but this deployment rejects full-text `q` search with HTTP
409 for a resource over 100,000 rows (`shared/ckan.py`'s existing
non-404-4xx-is-InvalidInput mapping already covers this, no new
error-handling code needed); and the server silently caps `limit` at 32,000
rather than erroring on a larger request (confirmed live against a 569k-row
resource), so `DATASTORE_ROWS_MAX` is set far below that for the same
agent-facing-compactness reason `SEARCH_ROWS_MAX` already was.

Also confirmed live that CRA's own GST/HST "Confirm a GST/HST account
number" registry and Charities Listing search UI are separate,
publicly-billed/agreement-gated verification services (CRA's own
documentation directs API access requests to a business-enquiries phone
line, not a public endpoint) -- out of scope as a result, distinct from the
open dataset-level data covered above. Re-investigated 2026-09-21 per a
direct "there has got to be more" request, checking every lead the first two
passes might have missed.

Confirmed dead ends first, so they are not re-investigated again: the old
`cra-arc.api.canada.ca` "GC API Store" subdomain referenced in third-party
documentation no longer resolves at all (DNS failure, confirmed live with a
direct fetch) -- consistent with StatCan's own developers page statement,
already recorded on this roadmap under the Census/specialized-agencies
StatCan row, that the original GC API Store "closed permanently at 12:00 EDT
on September 29th, 2023"; its replacement
`api.canada.ca`/`dev.api.canada.ca` also fail to resolve.

One genuine new capability was found: CRA's public registry of digital
economy businesses (cross-border digital products/services, platform-based
short-term accommodation) registered for the simplified GST/HST is disclosed
under the Excise Tax Act at a plain canada.ca URL, confirmed live to NOT be
a CKAN dataset (a `package_search` for its own title/topic under `cra-arc`
returns nothing). Confirmed live the entire registry (2,347 rows the day
this was built, refreshed at least daily per the page's own "updated on"
date) is server-rendered in one plain unauthenticated GET -- diffed the raw
response body against the live, JS-paginated DOM to confirm the jQuery
DataTables widget only paginates what is *displayed*, not what is fetched.

New module `modules/cra_digital_economy_registry/`
(`cra_digital_economy_registry_search`, 1 tool) covers it: legal name, trade
name, business number, and registration/de-registration dates, filterable by
name or business number. One real quirk handled: an absent trade name or
de-registration date is marked with a WET-BOEW `<span
class="wb-inv">-</span>` screen-reader-only placeholder rather than an empty
cell, parsed to `None` here. A second, more consequential quirk: this ~470KB
page reliably fails with an HTTP/2 `RemoteProtocolError` (`StreamReset ...
remote_reset:True`) over `shared/http.py`'s shared `http2=True` client --
reproduced consistently across repeated attempts, not a one-off -- while a
plain `curl --http1.1` and a standalone `httpx.AsyncClient(http2=False)`
both fetch the identical URL cleanly; this is the mirror image of the ALPN
quirk AGENTS.md documents for StatCan (which *needs* HTTP/2 offered), so
this module keeps its own dedicated `http2=False` client with its own retry
wrapper rather than touching the shared client's StatCan-motivated setting.

Note for future verification: after roughly a dozen manual fetches of this
exact URL within one session (browser, curl, and repeated client test runs
while building this module), the page began consistently timing out even
under the http2=False fix and the added retry wrapper, while a fresh,
isolated fetch earlier in the same session succeeded in ~2 seconds with the
full 2,347-row payload -- consistent with canada.ca throttling/delaying a
client that has hit the same page many times in quick succession, not a
defect in the http2=False fix itself (which was confirmed working before the
throttling pattern set in).

Re-verify end-to-end after a cooldown period before relying on this module
in a fresh session. Everything else re-checked came back confirming the
existing coverage rather than finding a gap: CRA's full statistical-report
hub (canada.ca's "Income Statistics and GST/HST Statistics" page -- T1 Final
Statistics, ITSA, ITSTB, T1 filing compliance, TFSA, CCB, CWB, DTC, GST/HST
credit, T2 Corporate, Trust statistics, hard-to-reach-populations
participation) is entirely published on CKAN under `cra-arc`, spot-checked
live for "T2 Corporate Statistics" specifically.

Investigated 2026-09-20, then investigated again in more depth after an
initial pass under-scoped this row: CRA's tax-filer statistics (333 datasets
under the `cra-arc` organization -- T1/T2 filing compliance, GST/HST
statistics, Canada …

## Proactive Disclosure (government-wide)

**Status:** Shipped (`disclosure_*` for contracts, grants and contributions,
travel, hospitality, completed access to information requests, briefing note
titles and Question Period notes; the other tables via `ckan_datastore_search`).

**Access requests and briefing notes, added 2026-12-31.** Two more tables
(`records.py`), both OGL - Canada, already readable through
`ckan_datastore_search` but not found by `search_tools`: Completed Access to
Information Request Summaries (`0797e893-751e-4695-8229-a5066e4fe43c` /
`19383ca2-b01a-487d-88f7-e1ffbc7d39c2`, 208,224 rows) and Briefing Note Titles
and Numbers (`ee9bd7e8-90a5-45db-9287-85c8cf3589b6` /
`299a2e26-5103-4a49-ac3a-53db9fcc06c7`, 164,585 rows). Codes come from the
packages' recombinant schemas. Read live that day:

- Access requests have no date, only `year` and `month`, and `month` is unpadded
  text: "month desc" puts 9 before 12. The module reads October to December and
  January to September as separate groups. No row has a blank year or month.
- Four briefing notes are dated after that day (up to 2029-11-09) and one
  1900-01-02. They are kept as published, and `date_after_today` marks the former.
- `umd_number` in the access table is not in its schema, so it is left out.

**Question Period notes, added 2027-01-01.** Package
`ecd1a913-47da-47fc-8f96-2432be420986`, resource
`c55a2862-7ec4-462c-a844-22acab664812`: 7,686 rows, 92 MB, because every row holds the
whole note in both languages (question, suggested response, background). A search
returns the start of each response; `reference_number` returns the whole note. The
minister is a code (about 130 in the schema), returned as published. The newest row was
dated 2026-12-14, and one 2026 note is dated 2016.

**Dedicated module, 2026-11-03.** `modules/proactive_disclosure/` (6 tools,
prefix `disclosure_`) reads the four government-wide DataStore tables that
every department reports into: contracts over $10,000 (package
`d8f85d91-7dec-4fd1-8055-483b77225d8b`, resource
`fac950c0-00d5-4ec1-a4d3-9cbebf98a305`, 1,335,858 rows), grants and
contributions (`432527ab-7aac-45b5-81d6-7597107a7013` /
`1d15a62f-5656-49ad-8c88-f40ce689d831`, 1,382,940), travel expenses
(`009f9a49-c2d9-4d29-a6d4-1a228da335ce` /
`8282db2a-878f-475c-af10-ad56aa8fa72c`, 157,101) and hospitality expenses
(`b9f51ef4-4605-4ef2-8231-62a2edda1b54` /
`7b301f1a-2a7a-48bd-9ea9-e0ac4a5313ed`, 68,679), all OGL - Canada. The ids
were first noted from the MIT-licensed OpenCanadaPublicDataMCP project and
verified live with `package_show` and `datastore_search`; no code was taken
from it. Confirmed live that day:

- `datastore_search_sql` is not enabled ("Action name not known"), and
  `datastore_search` now returns at most 1,000 rows per call (it was 32,000
  in September). Totals are therefore summed by the module from a scan of
  the matching rows' needed columns only, capped at 100,000 rows (one
  fiscal year of contracts for all departments, 87,236 rows, took 40-70 s
  eight pages at a time; twelve at a time drew enough timeouts to open the
  shared circuit breaker).
- Every column is `text`, amounts included, so value ranges and value sorts
  are applied after a narrow scan; ISO dates sort correctly as text.
- `q` as a `{column: words}` object is a per-column full-text match that
  works on these 1.3-million-row tables (a plain-string `q` does not); a
  POST with a JSON body takes a filter list of thousands of values, so a
  date range is sent as the exact list of its days.
- `distinct=true` returns an incomplete set (2 of the 3 disclosure groups).
- Amendments are separate rows restating the agreement's whole value
  (contracts share `procurement_id`, grants `ref_number`); summing every
  contract row for PSPC in 2024-2025 gives $28.2B over 7,086 rows against
  $14.9B over 6,000 contracts at their latest value.
- Data quality seen in passing: a `reporting_period` of `"1"`, grant start
  dates of 1899-12-30 (a spreadsheet's zero date), contract dates in the
  future, and one person's name written "Last, First" and "First Last" in
  the same department.

Requested directly 2026-09-20. Government of Canada proactive-disclosure
publications (contracts over $10,000, travel and hospitality expenses,
grants and contributions, position reclassifications, departmental audit
committees, briefing notes, question period notes, acts of founded
wrongdoing, use of administrative aircraft) are published per-department as
~219 ordinary datasets on the federal CKAN catalogue -- confirmed live via
`ckan_search_datasets("proactive disclosure contracts")`.

The public-facing aggregator UI at `search.open.canada.ca/contracts/`
(linked from Canada.ca's own "Proactive disclosure" page) is a
server-rendered HTML search with no distinct JSON API behind it (confirmed
by inspecting its network requests: a search reissues the same page with
`?search_text=...` query parameters, no XHR call) -- not a source to build a
client against. Instead, most of the individual proactive-disclosure
datasets checked have **DataStore-active** resources (Contracts, Position
Reclassification, Hospitality Expenses, Travel Expenses, Grants and
Contributions, Departmental Audit Committees, Question Period Notes, Acts of
Founded Wrongdoing, Use of Administrative Aircraft, Briefing Note Titles,
Annual Travel/Hospitality Expenditures -- confirmed live across 11 of the
first 15 matches), so the new `ckan_datastore_search` tool (see the CRA row
above) already covers filtering these by department, vendor, amount, date,
or any other real column, not just downloading a per-department CSV.

Government of Canada proactive-disclosure publications (contracts over
$10,000, travel and hospitality expenses, grants and contributions, position
reclassifications, departmental audit committees, briefing …

## ISED (Innovation, Science and Economic Development Canada)

**Status:** Shipped.

Five submodules, one per source, split like CMHC's dual-platform pattern
(`modules/ised/{corporations,spectrum,cipo,ip_horizons,clean_growth}/`):

1. Corporations Canada's federal corporation lookup API
   (`ised_corporations_*`, 1 tool) -- a single-record lookup by numeric
   corporation id or 9-digit business number, confirmed live against
   `ised-isde.canada.ca/cc/lgcy/api/corporations/<id>.json` (the officially
   documented `www.ic.gc.ca` host now 301-redirects here). Two real quirks
   handled: an unmatched id/business number still answers HTTP 200 with a
   two-string-element error body instead of a 404, and the upstream's own
   address field is genuinely spelled `adresses`, not `addresses`. There is
   no documented search-by-name endpoint.
2. The Spectrum Management System's licence site data (`ised_spectrum_*`, 1
   tool) -- a single Esri-hosted ArcGIS FeatureServer with ~840,000 wireless
   spectrum licence records (licensee, service, frequencies, tower
   location/height, antenna specs), refreshed monthly, confirmed live; this
   reuses `shared/arcgis.py`'s existing generic `query_layer` function
   directly against one fixed known service url, with no Hub Search
   catalogue involved, since there is exactly one dataset here.
3. The Canadian Trademarks Database (CIPO)'s search API (`ised_cipo_*`, 1
   tool), added 2026-09-20 per a direct request to investigate CIPO:
   `ised_cipo_search_trademarks` searches over 2 million trademark records
   by owner name, mark text, goods/services text, application/registration
   number, Nice classification, or Vienna design code, confirmed live
   against `ised-isde.canada.ca/cipo/trademark-search/srch`.

This endpoint is not documented as a public API anywhere -- found by
intercepting the search UI's own `fetch`/`XHR` calls with an in-page hook,
not from any published spec -- but reproduces cleanly outside the browser as
a plain unauthenticated JSON POST (no session cookie, CSRF token, or API key
needed). Two real quirks confirmed live: `searchfield1` accepts only the
exact internal dropdown codes (`all`, `tm`, `ownname`, `wares`, `services`,
`appnum`, `regnum`, `intrnlRegNum`, `nice_for_search`, `viennaCode`, etc. --
any other value returns HTTP 500 with no detail body, not a 400); and there
is no pagination at all -- `start`, `startRow`, `offset`, `page`, and
`pageNum` were each tried live and silently ignored (identical response
every time), so `max_return` (capped at 500 here) only controls how many
top-ranked matches come back in one call, with results beyond that count
genuinely unreachable through this endpoint.

The full trademark register is separately also available as bulk "IP
Horizons" CSV/TXT exports -- confirmed live as the "Trademark Data" CKAN
dataset (`4bf74760-7ae7-4c83-ace8-b84a3b9aea8d`, 29 zipped resources hosted
on `opic-cipo.ca`, covering applications filed 1865-08-16 to 2023-08-16 as
of the 2024-08-20 refresh) under the same `ic` organization, alongside
sibling "Patent data" and "Industrial Design Data" datasets -- none of these
bulk exports are DataStore-active, so
`ckan_get_dataset`/`ckan_search_datasets` (already shipped) are the only
access path for them, exactly like ISED's other bulk statistical datasets
below; no new module needed for bulk download.

ISED's bulk statistical datasets (Financial Performance Data, historical
insolvency statistics, a bulk CSV export of the federal-corporations
register) are separately already ordinary CKAN datasets under the `ic`
organization (97 datasets, confirmed live), reachable via
`ckan_search_datasets(fq="organization:ic")` -- checked specifically for
DataStore-active resources during the deeper CRA-driven pass and found none
among them, so bulk download via `ckan_get_dataset` remains the only access
path for these particular ones, not `ckan_datastore_search`.

A further, related capability was investigated and found genuinely out of
scope: ISED's Office of the Superintendent of Bankruptcy runs a separate
*individual*-debtor Bankruptcy and Insolvency Records Search
(`ised-isde.canada.ca`) that requires an account and charges a minimum $8
per search -- confirmed live via its own documentation, not assumed -- a
paywalled, authentication-gated service this project will not automate (no
account creation, no payment).

ISED's free, open, *aggregate* insolvency statistics (monthly/annual
bankruptcy and receivership counts by NAICS industry or Forward Sortation
Area) remain covered above via the `ic` organization's CKAN datasets; since
2026-10-02 `ckan_read_resource` reads their workbooks (the yearly Insolvency
Statistics in Canada .xlsx files have four comparable sheets, so a `sheet` is
named after `ckan_describe_resource` lists them).
Re-checked 2026-09-21 per a direct "check again" request. Found and
confirmed one more account-gated capability, correctly out of scope for the
same reason as OSB above: ISED's own "Director information now available on
API store" article describes a *second*, separate access path for
Corporations Canada beyond the free `ised_corporations_*` endpoint already
shipped -- an actual list of a corporation's directors (names), reachable
only through the Government of Canada's "API Store," which requires "login
or create an account." Confirmed live the free unauthenticated endpoint
already shipped does NOT carry director names -- a real lookup against
corporation id 1007 returns `directorLimits` (a min/max count only, e.g.

`{"minimum": 3, "maximum": 30}`), not a director list -- so this is a
genuine, distinct capability, not already covered under a different name.
Also confirmed the "API Store" itself is dead: `cra-arc.api.canada.ca`,
`api.canada.ca`, and `dev.api.canada.ca` all fail DNS resolution outright
(see the CRA row above for the same dead-platform finding), consistent with
the "closed permanently ... September 29th, 2023" GC API Store shutdown
StatCan's own developers page documents -- so even setting the
account-creation exclusion aside, there is currently no live host to reach
for this capability regardless.

Five submodules, one per source, split like CMHC's dual-platform pattern
(`modules/ised/{corporations,spectrum,cipo,ip_horizons,clean_growth}/`): (1) Corporations Canada's
federal corporation lookup API (`ised_corporations_*`, 1 tool) -- a
single-record lookup by numeric …

## Government of Canada `open-data` GitHub org / `ckanext-canada` / `ckanext-recombinant`

**Status:** Investigated, no capability change.

Investigated 2026-09-20 per a direct request to check the federal open-data
GitHub presence for anything not already covered. `github.com/open-data`
hosts Canada's custom CKAN extensions, `ckanext-canada` and
`ckanext-recombinant`. `ckanext-canada` registers a
`canada_datastore_search` action that chains/overrides the stock
`datastore_search` specifically to enforce the 100,000-row full-text-search
cap this codebase had already discovered empirically and documented on the
CRA row above -- reading its source confirmed that limit is deliberate
upstream policy, not a bug this client needs to work around further.

`ckanext-recombinant` defines a
`recombinant_show`/`recombinant_package_show`/`recombinant_resource_show`/`recombinant_datastore_search`
family of actions for the ~19 standardized Proactive Disclosure table types
(`contracts`, `grants`, `travelq`, `travela`, `hospitalityq`,
`reclassification`, `wrongdoing`, `ati`, `briefingt`, `qpnotes`,
`inventory`, `consultations`, `service`, `dac`, `nap5`, `nap6`,
`experiment`, `adminaircraft`, `aistrategy`, and more).

These actions are genuinely registered and callable on the live
`open.canada.ca` API (confirmed via direct `POST` requests, not just reading
the source), but every (dataset_type, owner_org) combination tried returned
no match, and `package_search?fq=type:contracts` (querying by the
recombinant package type directly) returned 0 results -- confirming these
per-department recombinant-typed packages exist only on an internal,
non-public "Registry" system that feeds the public portal, not on
`open.canada.ca` itself.

No capability gap results from this: the Proactive Disclosure row above
already covers the same data (Contracts, Travel, Hospitality, Grants,
Reclassification, Wrongdoing, etc.) through the ordinary per-department CKAN
datasets and `ckan_datastore_search`, which is the only path that is
actually publicly reachable.

## OSFI (Office of the Superintendent of Financial Institutions)

**Update 2026-12-30: `modules/osfi/` shipped.** The eight industry datasets (70 returns)
are all DataStore-active. Quarterly returns carry only fiscal year and quarter.
`distinct=true` returns incomplete sets, so data points are listed from one period of an
industry total. No data dictionary, manual or dataset description states a unit, and
www.osfi-bsif.gc.ca answered the filing-instruction pages with HTTP 403. On that date the
Total All Banks assets for 2026-11 were 0.5% of 2026-10, because most large banks had not
reported. The notes below are the earlier investigation.

**Status:** Shipped (via `ckan_*` + new `ckan_datastore_search`).

Investigated 2026-09-20, then investigated again in more depth alongside
CRA: OSFI's regulated-entity data (36 datasets under the `osfi-bsif`
organization -- "Banks", "Trust companies", "Loan companies", "Foreign bank
branches", "Life insurance companies", and more) is reachable via
`ckan_search_datasets(fq="organization:osfi-bsif")`, as first found; the
"Banks" dataset alone has 14 resources including a data dictionary and a
step-by-step API-usage guide.

The deeper pass confirmed live what that guide was actually pointing at:
several of these resources are genuinely **DataStore-active** and queryable
with the new `ckan_datastore_search` tool (see the CRA row above for what
that unlocked codebase-wide) -- confirmed live against the Banks dataset's
M4 Consolidated Balance Sheet resource, returning real regulatory-return
line items (calendar year/month, industry group, return title, data-point
address and label, measure value) filterable by any of those fields, not
just a downloadable CSV.

This is the "regulatory/balance-sheet statistics" this row originally called
for, now genuinely queryable rather than only bulk-downloadable. Re-checked
2026-09-21 per a direct "check again" request. Confirmed one thing correctly
stays out of scope: `osfi.beyond2020.com` ("Detailed Historical OSFI Data,"
insurance-company filings 2000-present in Beyond 20/20 format) is free but
requires self-registration/account creation, confirmed live by its own page
copy ("you must self register to gain access to the site") -- the same
account-creation exclusion already applied to the ISED/OSB
bankruptcy-records row below, and its own banner states it is being retired
("Effective June 10, 2026, this website will be retired," still live as of
this re-check).

Confirmed the "Who we regulate" register (~400 financial institutions
updated monthly, ~1,200 private pension plans updated daily, per OSFI's own
copy) is not a gap either: it is the `Who we regulate` package already among
the 36 `osfi-bsif` datasets counted above, confirmed live to carry four
DataStore-active CSV resources (financial institutions and private pension
plans, in both English and French) -- already reachable via the existing
`ckan_datastore_search`, nothing new needed.

OSFI's own "Modernizing how we collect data from institutions" page names a
forthcoming **Regulatory Data Hub (RDH)**, stated to go live "late fall
2026" (after this re-check) -- noted here as a future watch item, not yet a
live source to investigate.

Investigated 2026-09-20, then investigated again in more depth alongside
CRA: OSFI's regulated-entity data (36 datasets under the `osfi-bsif`
organization -- "Banks", "Trust companies", "Loan companies", "Foreign bank
branches", "Life …

## Transport Canada + CTA (Canadian Transportation Agency)

**Status:** Shipped (recalls).

Shipped 2026-09-23: `modules/tc_recalls/` (2 tools) on Transport Canada's
Motor Vehicle Safety Recalls Database API
(data.tc.gc.ca/v1.3/api/{eng,fra}/vehicle-recall-database): search by make,
model and model-year range, and a bilingual recall summary with affected
vehicles. Quirks: 25 rows by default, oldest first, with `limit` and 1-based
`page`; search columns are labelled in the request language, so rows are
read by position; no match is an empty ResultSet, not a 404.

Transport Canada's other data (NCDB collisions, aviation, rail) and the
CTA's are ordinary open.canada.ca datasets reachable through `ckan_*`
(portal="federal").

Shipped 2026-09-23: `modules/tc_recalls/` (2 tools) on Transport Canada's
Motor Vehicle Safety Recalls Database API
(data.tc.gc.ca/v1.3/api/{eng,fra}/vehicle-recall-database): search by make,
model and model-year range, and a bilingual …

## Government of Canada Recalls and Safety Alerts

**Status:** Shipped.

Shipped 2026-09-26: `modules/recalls/` with `recalls_search`,
`recalls_summarize` and `recalls_get`, covering recalls-rappels.canada.ca
(Health Canada drugs, natural health products, medical devices, consumer
products and cannabis; CFIA food; Transport Canada vehicle notices).
Health Canada's Drug Product Database stays out of scope.

Access paths checked live 2026-09-26:

- **Open-data dump (chosen).** The federal CKAN dataset "Recalls and
  Safety Alerts" (d38de914-c94c-429b-8ab1-8776c31643e3, `hc-sc`) links one
  JSON and one CSV file per language under
  recalls-rappels.canada.ca/sites/default/files/opendata-donneesouvertes/:
  `HCRSAMOpenData.json` (about 15.7 MB) and `SCRSAMDonneesOuvertes.json`
  (about 20.8 MB), not gzip-compressed, regenerated daily (Last-Modified
  around 02:19 UTC). Each holds the same 34,131 NIDs, 1991 to date,
  14,444 of them archived. English keys: NID, Title, URL, Organization,
  Product, Issue, "What you should do", Category, "Recall class",
  "Last updated", Archived; the French file uses Titre, Produit,
  Problème, "Ce que vous devriez faire", Catégorie, "Classe de rappel",
  "Dernière mise à jour", Archivé.
- **Recall pages.** `/{lang}/node/{nid}` answers 302 to the notice's page,
  404 for an unknown id. Current pages expose Drupal fields with the same
  class names in both languages (product, issue type, full category path,
  hazard type, recall date, distribution, companies, agency id such as
  the Transport Canada recall number, affected products table). Notices
  migrated from the old site use a legacy layout: a `<dl>` header and free
  HTML. A notice untranslated into French is served at /fr/ in English.
- **Not used.** The site's search (`/en/search/site`) is HTML and shows
  only non-archived notices: its total (19,690) and per-year facets match
  the dump's non-archived rows by "Last updated" year, so the dump is a
  superset. The old healthycanadians.gc.ca `recall-alert-rappel-avis/api/`
  JSON API still answers but stops at October 2021. The RSS feeds carry
  only the last few notices per feed. Older CFIA-only CKAN datasets
  (Class I recalls 2018-2021) are narrower and remain reachable through
  `ckan_*`.

Quirks handled: over 22,000 titles have leading or trailing spaces;
Product is null on 18,762 rows; Last updated is null on 2,717 Transport
Canada rows; "What you should do" is flattened HTML with `&nbsp;` and run-on
paragraphs; zero-width spaces in some titles; recall class is "" or "--"
when absent and can be a range ("Type I - Type II"); a few URLs point to
the other language's page. The dump's Organization is a publishing unit
(nine values, such as "Medical devices" or "Communications and Public
Affairs Branch"), so agency is derived from it. The dump has no top-level
product type, so `product_types` is derived from the unit and category
leaves; for non-archived notices it matched the site's facet counts
within 1% (vehicle 9,895 vs 9,889, health products 6,283 vs 6,285,
consumer products 2,256 vs 2,244, food 1,263 vs 1,272). Cannabis counts
as a consumer product, as on the site. Dates in search and counts are
last-updated dates; recall and first-published dates exist only on the
page.

## Elections Canada

**Status:** Shipped (via `ckan_*` + new `elections_financial_returns` module).

Investigated and shipped 2026-09-21. Elections Canada publishes 54 datasets
under the `elections` organization (`organization_autocomplete` confirmed
the real org slug is `elections`, not `elections-canada`) on the existing
federal CKAN catalogue, reachable via
`ckan_search_datasets(fq="organization:elections")` -- no dedicated module
needed for these, same pattern as CRTC/CRA/OSFI above. This already covers
poll-by-poll official voting results, turnout, electoral boundary files
(FED/polling division/advance polling district, 2003-2025), and bulk
donor-contribution exports back to 1993.

Confirmed live several of these have **DataStore-active** resources: the
42nd-44th general elections' "Official Voting Results" packages each expose
8-11 of their 13 tables (electors/turnout/valid-votes/riding-level
results/candidate lists/returning officers) as genuinely queryable rows via
the existing `ckan_datastore_search`, not just downloadable CSVs (confirmed
live against Table 11 "Voting results by electoral district" for the 44th
GE, 338 rows).

One real quirk: CKAN's DataStore truncates a field id at some length limit
when the source CSV header itself is bilingual and long, e.g. "Percentage of
Rejected Ballots /Pourcentage des bulletins rejet" -- a pre-existing
DataStore behavior, not something specific to this dataset. The donor-level
"Contribution to ... political entities" datasets are bulk-CSV-only
(`datastore_active: false` on every resource, confirmed live), so
`ckan_get_dataset` remains the only path for those, same as ISED's bulk
statistical exports.

Separately investigated Elections Canada's own Political Financing portal
(`www.elections.ca/WPAPPS/WPF/`) -- a distinct, non-CKAN platform not
discoverable from open.canada.ca at all -- which turned out to hold
something CKAN does not: each candidate's full official campaign financial
return (13 line-item statements: declaration, contributions received, loans,
expenses, transfers, bank reconciliation), not just the summary tables
above. New module `modules/elections_financial_returns/` (3 tools:
`list_elections`, `search_candidates`, `get_financial_return_part`), scoped
to the "Candidates" political entity only -- the portal's other four entity
types (leadership/nomination contestants, registered associations/parties)
use a visibly different search-form shape (confirmed live: selecting
"Registered parties" skips the election-period picker entirely and asks for
Annual/Quarterly/General-election-expenses returns instead), not mapped in
this pass.

This is a legacy, session-bound ASP.NET MVC app with no documented API,
reverse-engineered from live network-request inspection (both in-browser and
with a raw `curl` cookie jar, confirmed independent of any browser-specific
behavior): a candidate search POST and a "select candidates" POST together
produce a server-side `queryId`, which a `CC/Download?...&downloadFormat=3`
GET then resolves to genuine, well-formed JSON for any of the 13 report
parts -- confirmed live end-to-end for a real PEI candidate across three
parts (Declaration, Statement of Expenses with 193 real transaction rows,
Bank Reconciliation).

Four real quirks handled:

1. a bare POST with no prior GET on the exact same URL silently returns the
   empty search form rather than erroring -- this deployment needs a warm-up
   GET first to establish its session cookie, the same category of quirk
   already documented for `modules/statcan/reference/`;
2. the "select candidates" POST's 302 redirect carries the `queryId`, but
   the `Download` endpoint only serves data after that redirect's own
   `DetailedReport` target has been fetched with a GET at least once --
   confirmed live that skipping this step redirects `Download` back to the
   search form even with a struct-valid `queryId`;
3. the downloaded JSON's row-data key genuinely varies by part --
   `DETAIL_DATA` alone, `GROUP_DATA`+`DETAIL_DATA`+`TOTAL_DATA`, or
   `SUMMARY_DATA` plus two more arrays for the bank-reconciliation part --
   confirmed live across five parts, so the response schema keeps every
   list-valued key present rather than assuming one fixed shape;
4. `returnStatus=2` ("Data as amended") actually serves Elections Canada's
   own *reviewed* data, confirmed live by its `RETURN_STATUS` field reading
   `Data_as_reviewed_by_Elections_Canada` even for a candidate with no filed
   amendment -- not literally "has this candidate amended their return." The
   4 "Select Time Period" Canada Elections Act windows and the "Candidates"
   report-type list are hardcoded (fixed legislative/portal vocabulary,
   confirmed live), while the election/by-election list is discovered live
   via `list_elections` since new by-elections are added over time (a
   2026-04-13 by-election was already listed as upcoming when this was
   built).

Elections Canada publishes 54 datasets under the `elections` organization
(`organization_autocomplete` confirmed the real org slug is `elections`, not
`elections-canada`) on the existing federal CKAN …

## CanadaBuys (PSPC procurement)

**Status:** Removed.

`modules/canadabuys/` (5 tools: tender notices, award notices, contract
history, one notice by reference number, and the bulk-file links) was built
2026-09-22 on the daily open-data CSVs under canadabuys.canada.ca and
removed 2026-10-03: the source is not available for automated access under
its terms. See git history if this is revisited.

**Excluded from the CKAN tools too (2026-11-24).** The federal portal's
`*.canada.ca` file rule still let `ckan_read_resource` download the CanadaBuys
files listed on open.canada.ca, and canadabuys.canada.ca's robots.txt reads
`User-agent: *` / `Disallow: /` (only Googlebot and bingbot have rules of their
own). On the owner's decision, `ckan_` now leaves CanadaBuys out entirely
(`modules/ckan/constants.py`, `EXCLUDED_HOSTS` and `EXCLUDED_DATASETS`):

- canadabuys.canada.ca, achatscanada.canada.ca and their subdomains are never
  read, not even as a redirect target, and their resources are left out of every
  dataset's resource and document lists;
- the federal portal's six CanadaBuys datasets (contract history, award notices,
  tender notices, the two archived files and Standing Offers and Supply
  Arrangements) are left out of searches and refused by id, their copies on
  donnees-data.tpsgc-pwgsc.gc.ca included. The goods and services classification
  datasets (GSIN, UNSPSC) stay.

Federal contracts over $10,000 remain in `disclosure_search_contracts`.

How CanadaBuys contract history and award notices overlap with the
proactive disclosure of contracts (`disclosure_*`), and why their totals must
not be added, is in [Federal contracts](federal-contracts-overlap.md)
(2026-11-24, issue #253).

## House of Commons (OpenParliament.ca)

**Status:** Removed.

`modules/openparliament/` (12 `parliament_` tools: bills, House votes, MPs,
Hansard and speeches, and committees) was built 2026-09-24 on
api.openparliament.ca, an unofficial API, and removed 2026-10-03: the source
is not available for automated access under its terms. Official member data
(MPs, roles, party standings, Cabinet) remains in `ourcommons_`, and Senate
votes in `senate_`.

## OpenParliament committees

**Status:** Removed.

The four committee tools added 2026-09-26 to `modules/openparliament/` were
removed with that module on 2026-10-03 (see above).

## Senate of Canada votes

**Status:** Shipped.

Shipped 2026-09-24: `modules/senate/` (2 tools) parsing sencanada.ca's vote
pages, since the Senate publishes no votes API: `senate_list_votes` (a
session's votes from 42-1 on, with totals, related bill and result; EN and
FR pages) and `senate_get_vote` (each senator's group, province and
Yea/Nay/Abstention, read from the column marked `data-order="aaa"`).
Per-vote totals are counted from the senator table and matched the list
page's totals when checked live.

Outage seen 2027-01-01 (UTC): every votes page, and the journals and order papers, answered a
303 to `/statuscodes/500.html` ("Unexpected error") while the home page worked. The site never
sends the 500 itself, so the client reads the status from that address and reports the source
as down.

Shipped 2026-09-24: `modules/senate/` (2 tools) parsing sencanada.ca's vote
pages, since the Senate publishes no votes API: `senate_list_votes` (a
session's votes from 42-1 on, with totals, related bill and result; EN and
FR pages) and …

## GC InfoBase (Treasury Board, government spending and results)

**Status:** Shipped.

Shipped 2026-09-23: `modules/gc_infobase/` (2 tools) over the official "GC
InfoBase - Open Datasets" package on open.canada.ca (52 bilingual CSVs:
Estimates, Public Accounts by vote/standard object/transfer payment, planned
and actual spending and FTEs by program, results indicators, federal
organizations). Files are addressed by resource id; `gc_infobase_query`
filters by organization substring, fiscal year (matched on start year across
the files' "2011-12"/"2020-2021"/"FY 2011-12" spellings) and exact column
values.

The InfoBase web app's GraphQL API was checked and not used: introspection
is disabled and its URL embeds the deployment hash. Downloads 302-redirect
to signed Azure blob URLs; `shared/csv_files.py` (now shared with `cer`)
follows https redirects.

Shipped 2026-09-23: `modules/gc_infobase/` (2 tools) over the official "GC
InfoBase - Open Datasets" package on open.canada.ca (52 bilingual CSVs:
Estimates, Public Accounts by vote/standard object/transfer payment, planned
and actual …

## Canada Gazette (regulatory notices)

**Status:** Shipped.

Shipped 2026-09-23: `modules/gazette/` (3 tools). Issues come from the
official RSS feeds (`/rss/p1-eng.xml`, 435 issues; `/rss/p2-eng.xml`, 232;
no Part III feed); `gazette_get_issue` parses an issue's index page into
notices with section, organization and act (Part I) or SOR/SI instruments
(Part II); `gazette_get_notice` extracts one notice's text, from its anchor
to the next anchored heading on Part I section pages, or the whole
instrument page for Part II.

English and French use the same paths with `-eng`/`-fra`.

Issues come from the official RSS feeds (`/rss/p1-eng.xml`, 435 issues;
`/rss/p2-eng.xml`, 232; no Part III feed); `gazette_get_issue` parses an
issue's index page into notices with …

## US Federal Register

**Status:** Shipped.

Shipped 2026-12-23: `modules/us_register/` (2 tools) over
`https://www.federalregister.gov/api/v1`, no key. Checked live that day:

- `conditions[term]` searches the full text and stems words. A phrase in
  double quotes must appear as written: `"products of Canada" duties` matched
  23 presidential documents, the same words unquoted 92.
- The total stops at 10,000, and no match past the 10,000th can be read. A
  search with no match has no `results` key.
- An agency is a slug (`trade-representative-office-of-united-states`); any
  other value answers 400. 464 of the 474 slugs are the agency's name in lower
  case with hyphens, so the tool accepts names and a few short names (USTR, CBP).
- `disposition_notes` ("Amended by: EO 14226, March 2, 2025") lags. Proclamation
  11065 (2026-18839) had no note although Proclamation 11076 had since modified
  the scope again, so an empty note never means "not amended".
- `excerpts` are passages of the legal text and are not requested. The scope is
  metadata, abstracts and links (owner decision 2026-12-23).

Access: robots.txt disallows `/documents/search`, not `/api/`. The site's web
pages, document pages included, answered this project's requests with a redirect
to `unblock.federalregister.gov`; the API did not. If the API starts to, the
tools report the refusal and do not work around it. The official PDFs are on
govinfo.gov, which answered normally.

Terms: "Any person may reproduce or republish, without restriction, any material
appearing in any regular or special edition of the Federal Register" (1 CFR 2.6).
The National Archives'
[page on the Federal Register](https://www.archives.gov/federal-register/the-federal-register/about.html)
says the same and calls federalregister.gov "our unofficial version".

## CIHI (Canadian Institute for Health Information)

**Status:** Shipped.

Shipped 2026-09-23: `modules/cihi/` (3 tools). CIHI retired Your Health
System and the Health Indicators Interactive Tool (the old URLs now redirect
to a "Modernizing how we deliver data" page) in favour of the Indicator
Library, whose interactive tables are embedded Qlik Sense (websocket engine,
not a usable API). Each of ~196 indicator pages links an XLSX data table in
English and French (~2 MB, via `<link hreflang>`), which this module parses
with openpyxl: `cihi_search_indicators` (reads the library's 10 pages,
cached 7 days), `cihi_get_indicator` (description, data updated,
availability, frequency, topics), `cihi_get_indicator_data` (place substring
and exact column filters).

The all-indicators XLSX (~98 MB, at Excel's row limit) is not used. Adds the
`openpyxl` dependency.

**Health workforce data tables (added 2026-11-17, issue #252).** CIHI's
"Health workforce: Data tables" page (cihi.ca/en/topics/health-workforce/
data-tables, five pages of ten, French twin under /fr/sujets/main-doeuvre-de-
la-sante/) lists 45 downloads: 43 anonymous `.xlsx` workbooks and 2 `.zip`
archives of 2023 releases. `modules/cihi/workforce/` (4 tools,
`cihi_workforce_*`) lists them from that page (a workbook is read only if the
page names it), reads their tables sheet by sheet and returns rows by
jurisdiction, profession, specialty, year or age. The earlier probe missed the
nursing workbook because it read the first listing page only: *Nursing in
Canada, 2025* is on page 1. Read in both languages: the current physician
supply, distribution and migration workbook (30 tables, 1.6 MB), its 2001-2024
and 1971-2000 histories (27.5 MB and 4.9 MB), the National Physician Database
2024-2025 utilization and payments tables, the historical utilization (2015-2024,
24.9 MB, 204,000 rows on one sheet) and payments (1999-2024) workbooks, and the
2025 nursing, pharmacist, physiotherapist, occupational therapist and Alberta
personal support worker workbooks. Read since 2026-11-24 (issue #252, the files the
first release left out; every layout checked on the downloaded files first):

- Quick Stats 2022-2024: its tabs are drop-downs over hidden data sheets (a row of
  column numbers over an "ID, Year, ..." header: DirectCareData, Supply_WF_Flow,
  NursProfileData, VacancyData, ...). Those sheets are read as tables, named after the
  sheet; the tabs and the figure helpers are skipped. Alberta's 2024 registered nurse
  supply in Supply_WF_Flow is 42,694, as in Nursing in Canada Table 3a.
- Hidden flat tables behind drop-downs: the physician workbook's `Supply` sheet (behind
  Table B; Alberta 2025: 12,494, as in Table A). The NPDB D.x drop-down tabs read pivot
  caches of Tables 1 and 2, whose rows are already read (D.3.1's 899 reciprocal billing
  services, 2014-2015, P.E.I. host and N.L. patients, is a Table 2 row). Hidden totals
  checks, drop-down lists and the payments workbook's "Percent Change" working tables
  stay out.
- COVID-19 health care workers, COVID-19 intervention scans, the three virtual care
  workbooks, the 2016-2020 health care providers and the Commonwealth Fund 2019 and 2022
  survey tables and quick stats: "Table N" titles after all, with a banner row over the
  header (skipped; the header repeats its words), "Table 1A" ids, zero-width spaces in
  cells ("1,067" followed by U+200B), and survey questions as titles ("Q68", one table per caption and
  header, "Q87.2"). Cross-checks: providers Table 9, Alberta pharmacists 2020 = 5,575 =
  Pharmacists Table 3a; Commonwealth Fund Q68 (Canada) = its quick stats Table 3.
- The two `.zip` archives (NPDB 2022, 63.3 MB; physicians 2023, 28.9 MB): their seven
  workbooks are listed one by one and each is read by HTTP range requests, never the
  whole archive. 2023 physicians Table 1.0, Alberta, all physicians = 11,275 = the 2025
  workbook's Supply sheet for 2023; NPDB 2022 payments Table A.2.1, Alberta =
  $4,356,297.55 thousand = the 1999-2024 history's 4,356,297,550.37.
- The NPDB historical utilization 1996-2014 (40.3 MB): read by parts within the 30 MiB
  cap (its own ZIP parts fetched by range and rebuilt without the pivot caches). Tables
  2 and 3 and the notes are read.

Still not read, with the reason in the tool's output: the 1996-2014 workbook's Table 1
(418,139 rows; 29.5 MB compressed with the parts it needs, the sheet alone fills the cap;
239 MB of XML that takes 76 s to iterate here against the 60 s parse budget), and the
NPDB 1996-2012 utilization workbook inside the 2022 archive (34.7 MB, deflated as one
member, so its sheets cannot be reached by parts). The years both cover (1996-1997 to
2014-2015 for Table 1) are in no smaller CIHI file. Archived 2023 physician Tables 7.0
and 7.1 have a two-row header (Count / Percentage under each place of graduation): the
percentage columns come back as `column_3`, `column_5`, ...; the 2025 release has one row.

Layout (checked on all of the above): a title row "Table 3a  ..." in column A,
a header row, vertically merged label cells (blank under their first row in
read-only mode), "—" (no data or not reported), "n/a", "x" (suppressed) and
"n/r" marks, percentage-formatted cells that store a fraction, footer notes
that define the marks and say what is missing (in the 2025 physician tables the
Ontario column and the Canada total are "—", and the note says only that the
data release was delayed), several tables on one tab, a
header repeated per group (NPDB), and Excel's "Column1" ... "Column16384"
junk headers. Tables from the HWDB family (nursing, pharmacists, physiotherapists,
occupational therapists, PSWs) share one layout. Terms: CIHI's Terms of Use limit
commercial use and use inside software applications without its written
authorization; the owner approved building the tools on 2026-11-17 knowing
that, so every result carries the terms in `provenance.caveats`.

CIHI retired Your Health System and the Health Indicators Interactive Tool
(the old URLs now redirect to a "Modernizing how we deliver data" page) in
favour of the Indicator Library, whose …

## NRCan energy use (Office of Energy Efficiency, National Energy Use Database)

**Status:** Shipped.

Shipped 2026-09-23: `modules/nrcan_energy_use/` (3 tools) over
oee.nrcan.gc.ca, which has no JSON API: product list (11 survey editions:
SHEU 2019/2015 and by CMA, multi-unit residential 2018, SCIEU
2019/2014/2009, arenas 2014, ICE 2000-2020, appliance shipments 2021; plus
51 Comprehensive Energy Use Database sector/jurisdiction menus discovered
from its list page), table listing per product, and any table parsed from
HTML in English or French (same `showTable.cfm` parameters under both
roots).

Quirks: HTML parsers decode `&sect` in `&sector=` to `§`; survey tables
follow each value with an A/M/U quality letter, captured with the legend in
`notes`.

Rechecked 2026-11-07: the host answers again (it refused or timed out every
connection on 2026-09-29 and 2026-10-03, and still resets a TLS handshake now
and then). The Comprehensive Energy Use Database now runs to 2023: menu links
carry `year=2023`, page 0 of a table shows 2000 and 2018-2023 and page 1 the
years between. No year is fixed in the client, so nothing changed there; the
smoke test now reads an Alberta residential 2023 table. Comprehensive tables
leave the `h1` empty and write the title in the caption with `<br />` lines
and a footnote `<sup>`, which used to read "Residential SectorAlberta1Table
1: ..."; titles now read "Residential Sector - Alberta - Table 1: ...". An
unreachable host still fails in seconds as `[upstream_unavailable]`. The
aliases oee.rncan-nrcan.gc.ca and oee.rncan.gc.ca resolve to the same address,
so they are not used as fallbacks.

Shipped 2026-09-23: `modules/nrcan_energy_use/` (3 tools) over
oee.nrcan.gc.ca, which has no JSON API: product list (11 survey editions:
SHEU 2019/2015 and by CMA, multi-unit residential 2018, SCIEU
2019/2014/2009, arenas 2014, ICE …

## NRCan geospatial (geo.ca geolocation, CanVec, geospatial catalogue)

**Status:** Shipped.

Shipped 2026-09-23: `modules/nrcan_geo/` (2 tools). `nrcan_geo_locate` uses
the Geolocator (geolocator.api.geo.ca; the old geogratis geolocation URL now
redirects and answers HTTP 500) for places, addresses, postal codes and
FSAs. `nrcan_geo_search_names` uses the Canadian Geographical Names Database
API (text, province, feature type, point radius, bbox) with feature-type
terms from its bilingual code list; malformed parameters answer a Tomcat
HTML 404, mapped to InvalidInput.

CanVec and other NRCan datasets remain reachable through `ckan_*`
(portal="federal"); NRCan energy-use data are `nrcan_energy_use_` (row
above).

## Earthquakes Canada (NRCan)

**Status:** Shipped.

Shipped 2026-09-24: `modules/earthquakes/` (1 tool, `earthquakes_search`) on
the FDSN event web service
(earthquakescanada.nrcan.gc.ca/fdsnws/event/1/query, `format=text`): date
range (default last 30 days, up to ~5 years), magnitude, point radius (km,
converted to degrees) or bbox, or one event by ID; newest first. Built from
the FDSN standard because the host was blocked from the build environment:
columns are read by header name, and no-match HTTP 204/404 is treated as
empty.

Still to confirm live: that NRCan honours `format=text`, the exact header,
and its no-data status.

Shipped 2026-09-24: `modules/earthquakes/` (1 tool, `earthquakes_search`) on
the FDSN event web service
(earthquakescanada.nrcan.gc.ca/fdsnws/event/1/query, `format=text`): date
range (default last 30 days, up to ~5 years), magnitude …

## DFO commercial fisheries landings

Shipped 2026-11-08 as `modules/dfo_landings/`. The gap review of 2026-11-08
pointed at the dfo-mpo.gc.ca/stats HTML tables (Canada.ca terms,
non-commercial reproduction only); the same data are on open.canada.ca
under the Open Government Licence - Canada (license_id `ca-ogl-lgo`), so
the module reads those and commercial use is allowed with attribution:

- `6e16f703-9c57-46c9-9194-6573398c17e6`, sea fisheries landings: one CSV
  per language (627 kB, cp1252), 1990-2024, long format: year, province
  (Atlantic total, NL, PE, NS, NB, QC, BC, Canada), species group
  (Groundfish, Pelagics, Shellfish, Other, Grand total), species, quantity
  in kg (live weight), value in dollars. The English file has thousands
  commas and mostly rounded values; the French one unrounded decimals.
  "x" is suppressed. DFO's notes sit in the last rows. A data dictionary
  CSV is the third resource.
- `e426b11c-1dbf-4832-af6f-aa1e52bba574`, freshwater landings: one wide CSV
  per year and language, 1990-2019: a title, a units line (tonnes; thousands
  of dollars), a " Species" header with each region over a (Q, V) pair,
  then species and a Total row and footnotes. Region headers change
  (full names to 2010, "N.S."/"N.B."/"N.W.T." from 2011; French "N.-E.",
  "N._B.", "T.-N.-O."). The 2011 and 2012 files label the first two pairs
  "V, Q", but N.S. + N.B. in the first column equal the Canada quantity, so
  every pair is read as (Q, V). Thousands separators are commas or spaces;
  "-" and blank mean nothing reported; "-0" occurs. The 1991 English file
  has a bilingual title.

The files are served by DFO's data hub (`api-proxy.edh-cde.dfo-mpo.gc.ca`,
no robots.txt, HTTP 404), which kept answering while www.dfo-mpo.gc.ca was in
planned maintenance (6-8 November 2026, every /stats page redirected to the
home page). Checked: Nova Scotia lobster 2024 = 44,521,929 kg and
$961,890,880 in both the tool and an independent read of the file; the
provinces' 2024 shellfish values add up to Canada's; freshwater provinces
add up to the Canada quantity in 2011-2019 (2010 differs by 120 t in DFO's
own file).

## DFO (Fisheries and Oceans Canada) tides and water levels

**Status:** Shipped.

Shipped 2026-09-23: `modules/dfo_iwls/` (3 tools) on the IWLS API
(api-iwls.dfo-mpo.gc.ca): station search over ~1,575 stations, station
detail with datum offsets, and `wlp-hilo`/`wlp`/`wlo` series. Quirks
confirmed live: windows are capped at 7 days (HTTP 400 beyond), `resolution`
accepts ONE_MINUTE/FIVE_MINUTES/FIFTEEN_MINUTES/SIXTY_MINUTES only, and
sending any resolution with `wlp-hilo` silently returns `[]`, so it is
dropped for that series. DFO's 920 other datasets stay on `ckan_*`
(portal="federal").

## Alberta Economic Dashboard

**Status:** Shipped.

Shipped 2026-09-23, reworked the same day around the dashboard's published
API: `modules/ab_economic/` (5 tools). `ab_economic_list_indicators` (49 key
indicators in 11 topics, update times, page URLs) and
`ab_economic_get_indicator_series` read each indicator page's "API Keys"
section, the Government of Alberta's published
`api.economicdata.alberta.ca/data?table=...` links, as named series with
table + filters; `ab_economic_get_data` fetches those rows (date range, most
recent N).

`ab_economic_list_tables`/`ab_economic_get_table_fields` cover the other
~260 tables through the chart-editor routes. Quirks: 45 of 49 indicator
pages use the kebab-case indicator name as their slug; `indicator-info`
misspells `indicaorName`; unfiltered tables reach ~13 MB, so rows are
trimmed client-side. English-only.

## StatCan public use microdata files (PUMFs)

**Status:** Shipped.

Shipped 2026-09-24: `statcan_pumf_` (5 tools): search, ZIP listings,
codebooks read by HTTP range request (LFS CSV, Stata, SPSS, SAS formats;
EN/FR) and `statcan_pumf_tabulate` (weighted totals, shares and means with
DuckDB, disk cache). Standard errors from each guide's documented method for
the 2021 Census (random groups, divisor 35; reproduces the guide's examples
exactly), EICS 2024 and CSWC 2024-2025 (1,000 bootstrap weights, divisor
1,000). SHS documents no PUMF variance method, so no SE.

## Census data tables 2006-2016 (Beyond 20/20)

**Status:** Removed.

Removed 2026-10-10, together with the 2016 Census Profile service
(`statcan_census_profile_2016_*`): StatCan's www12 host answers automated
clients with a bot challenge (Cloudflare, HTTP 403), 503 errors or timeouts,
so `statcan_census_tables_*` and `statcan_census_profile_2016_*` could not be
kept working, and MapleStats does not try to get past the challenge. Nearest
alternatives: WDS tables 17100122 and 17100123 (the indicator subset of the
2016 census profile down to health regions), 2021 via `statcan_census_profile_*`
and 98-10-xxxx WDS tables, Beyond 20/20 copies via `borealis_search_ivt`, and
the bulk links in `statcan_census_profile_archive_*`. The history below
describes the removed module.

Checked 2026-09-25: StatCan has retired the 2011 Census tabulations (index
and downloads redirect to its page-not-found notice; 2011 NHS, 2006 and 2016
still work), so the tools point to the Borealis copies (27 datasets,
`borealis_search_ivt`); the theme page walk now runs 4 pages at a time with a
retry and skips (and names) a theme that never answers, after a parallel
burst made a 2006 search fail. Shipped 2026-09-24: `statcan_census_tables_`
(2 tools) over 869 tables (2016, 2011, 2011 NHS, 2006) with CSV, SDMX and
IVT links; IVT-only tables get a canivt (mountainMath) R snippet. 2021
tables are NDM tables via `wds_`.

Investigated 2026-09-25: outside StatCan, IVT files sit on Borealis (the
Canadian Dataverse): 3,347 .ivt files (~26 GB) in 108 datasets, 3,324
downloadable without a login, mostly StatCan data deposited by university
libraries (historical censuses 1665-1871, Census of Population 1996-2021
tabulations, Census of Agriculture 2001, Labour Force Historical Review
1997-2008, Canadian Business Patterns and Counts, justice surveys, HART
housing). Shipped `modules/borealis/` (`borealis_search_ivt`): dataset-title
search (file search does not index dataset titles), each dataset's .ivt
files, any CSV twin in the same dataset, and a canivt R snippet.

Open: Python IVT port only if demand appears.

Checked 2026-09-25: StatCan has retired the 2011 Census tabulations (index
and downloads redirect to its page-not-found notice; 2011 NHS, 2006 and 2016
still work), so the tools point to the Borealis copies (27 datasets …

## Cross-source planning and reproducible code

**Status:** Shipped.

Shipped 2026-09-24: `plan_query` (always visible; topic and place routing
across agencies) and `reproduce_code` (R, Python, Stata and Julia scripts
that fetch and clean the same data; cansim and canivt in R). Reworked
2026-09-25 after an audit of every tool found ~45 of 102 calls got no script
and ~35 got one that dropped the tool's filters, misread the format or sent
GET to a POST endpoint: the tool now runs once while `shared/http.py`
records its upstream requests (every parameter, POST body, Accept header),
the data request is replayed to find its format and rows, tools that filter
a downloaded file (CER, GC InfoBase, CIHI, IRCC, StatCan
indicators, IP Horizons patents) get the same filters in the script, and
scripts follow the house layout (header, numbered sections, packages in
setup).

Stata's JSON and filter steps run in its built-in Python, rewritten to
one-line statements because Stata 18 compiles `python:` blocks line by line.
Generated scripts were executed in R 4.5, Python and Stata 18; Julia is
generated but not run here. No script is returned, with the reason, for
browser-session forms (Elections Canada) and prose pages.

Added 2026-09-27: the three `phac_infobase_` tools get dedicated scripts
(`reproduce/phac_infobase.py`); see
[PHAC Health Infobase](#phac-health-infobase).
The three `cfia_` tools get dedicated scripts (`reproduce/cfia.py`); see
[CFIA](#cfia-canadian-food-inspection-agency).

## CIPO patents via IP Horizons

**Status:** Shipped.

Shipped 2026-09-25: `modules/ised/ip_horizons/` (4 tools). Record queries:
`ised_ip_horizons_get_patent` (one patent with owners, inventors,
applicants, agents, optionally IPC classes) and
`ised_ip_horizons_search_patents` (party name and type, IPC
subclass/group/subgroup, title EN/FR, filing-date range; newest first with a
total count). They download only the tables and number ranges a query needs,
convert them to Parquet with DuckDB, and cache them
(`MAPLE_IP_HORIZONS_CACHE_DIR`, cap `MAPLE_IP_HORIZONS_CACHE_MAX_GB`,
default 3): main 65 MB and party 136 MB per upper-range file; the IPC upper
file unzips to 2.6 GB of CSV and becomes 67 MB of Parquet. opic-cipo.ca is
fetched over HTTP/1.1 because a large HTTP/2 download broke off mid-stream.

Every trademark link open.canada.ca lists answered 404 on 2026-09-25, but
CIPO's server holds a newer, unlisted 2024-11-20 release with all 19
trademark tables; `ised_ip_horizons_list_files` adds it
(`constants.UNLISTED_RELEASES`). We will not contact CIPO; the module
reads the unlisted release as long as CIPO serves it.
Catalogue tools: `ised_ip_horizons_list_files` (every bulk file of the three
packages, with table, patent-number range and release read from the download
URL, since CKAN names and formats are wrong for several files; newest
release per table by default) and `ised_ip_horizons_get_dictionary` (patent
and industrial design XLSX dictionaries; none exists for trademarks).
opic-cipo.ca omits its RapidSSL intermediate certificate, so the module
bundles it (expires 2027-11-02).

Checked 2026-09-24: IP Horizons (CIPO's researcher datasets for patents,
trademarks and industrial designs, CSV/TXT; weekly XML; released quarterly
until 2024, newest open release 2024-10-11 for patents and 2024-11-20 for
trademarks as of 2026-10-03) is
published on open.canada.ca as "Patent data", "Trademark Data" and
"Industrial Design Data", so `ckan_*` (portal="federal") already finds and
downloads it, and `plan_query` routes IP questions there. Open: abstracts,
claims and disclosures (full text, several GB) are not queryable; industrial
design records are listed but not queryable.

IP Horizons does not cover PMPRB or Business Number validation (separate
rows).

Record queries: `ised_ip_horizons_get_patent` (one patent with owners,
inventors, applicants, agents, optionally IPC classes) and
`ised_ip_horizons_search_patents` (party name and …

## Clean Technology Data Strategy (NRCan, ISED, StatCan; Clean Growth Hub)

**Status:** Partly covered.

Checked 2026-09-24: its statistics are StatCan's Environmental and Clean
Technology Products Economic Account (tables 36-10-0366, -0370, -0371,
-0372, -0411, -0627 and more, via `wds_`) plus open.canada.ca datasets on
clean-technology use and adoption (via `ckan_*`); `plan_query` has a
clean-technology topic. Investigated 2026-09-25, no adaptor needed: every
CTDS dashboard on the Clean Growth Hub embeds a StatCan data visualization
over tables `wds_` already reaches (e.g. 36-10-0632, -0645, -0681); federal
clean-technology investment 2016-2024 (57 programs, 22 organizations) is
published only as an HTML summary and a PDF infographic, so
`ised/clean_growth` (`ised_clean_growth_get_federal_investment`, shipped
2026-09-25) reads that page's three tables and headline prose into numbers
(EN/FR) and points to the proactive-disclosure grants and contributions
DataStore (1.3 million records) the projects were identified from; the
closest machine-readable data are TBS's Horizontal Innovation and Clean
Technology Review tables (2007-2016 CSVs on open.canada.ca, via `ckan_*`);
NRCan's cleantech-companies page is one small HTML table (2,470 companies by
industry and province, June 2025) plus Power BI, and the 2025 Cleantech
Industry Survey is a PDF plus Power BI.

Program-level investment data are not published; we will not request them.

Checked 2026-09-24: its statistics are StatCan's Environmental and Clean
Technology Products Economic Account (tables 36-10-0366, -0370, -0371,
-0372, -0411, -0627 and more, via `wds_`) plus open.canada.ca datasets on
clean-technology use …

## PMPRB (Patented Medicine Prices Review Board)

**Status:** Shipped 2026-09-27 (annual report tables and patented
medicines lists).

Checked 2026-09-26. Nothing machine-readable is published on a regular
schedule, so no module was built then. Revisited 2026-09-27 on request:
the HTML tables turned out regular enough for one generic reader.

**Shipped 2026-09-27:** `modules/pmprb/` with `pmprb_list_report_tables`,
`pmprb_get_report_table` and `pmprb_search_patented_medicines`. Checked
live in English and French:

- The annual reports index (canada.ca .../services/annual-reports.html,
  French .../rapports-annuels.html) links HTML reports for 2018 to 2024
  (2018 sits under /reports-studies/) and HTML medicines lists for 2020
  and 2021; 2017 and earlier link to the retired pmprb-cepmb.gc.ca site,
  so links are read from the index and only canada.ca pages kept.
- 382 tables across the seven reports (31 in 2023, up to 63 in
  2020-2022), 380 of them with a title. Most charts carry their numbers in
  a "Figure description" `<details>` table after the image, so the chart
  data are covered too. Titles are a `<b>` or `<strong>` before the table
  (an `<h3>` for Figure 5 in 2019-2022); a `<p>` that starts "Figure 1
  illustrates" (2018) is prose and is skipped. Two 2021 tables carry
  their real title as `<caption>`, which wins. One title can own several
  tables (a chart drawn from two, or Table 2's three captioned
  sub-tables); `pmprb_get_report_table` returns all of them.
- Two-row headers with colspan and rowspan (2024 Table 5) are laid out on
  a grid and named "Patented medicine - Sales ($billions)".
- Numbers: "$17,093,674", "10.9%" in English; "1 294,8 $", "2,2 %" with
  no-break (U+00A0) or narrow (U+202F) spaces in French, and once no space
  at all ("1 294,8$"). "$" and "%" are dropped, so units come from the
  column name or title.
- Medicines lists: one table per company (103 both years), captioned
  with the company; 1,289 rows in 2020 and 1,177 in 2021. Columns are read
  by position because French headers differ between tables
  ("Appellation commerciale" or "Nom de marque"). Empty comments read
  "blank". Status spellings vary ("Does not Trigger", "NOH" in 2021,
  "Notice of Hearing" in 2020, "ECV" in French) and map to seven codes.

Not covered: NPDUIS studies (CompassRx and others, HTML and PDF per
edition, one spreadsheet), and the reports before 2018 (PDF on the old
site).

Earlier findings (2026-09-26):

- **Federal CKAN:** the organization is `pmprb-cepmb`
  (`organization_autocomplete?q=patent`). Its 16 records are departmental
  plans, results reports, sustainability strategies, annual reports 2022
  to 2024, accessibility plans and a transition binder: HTML links or
  PDFs, none DataStore-active. A full-text search for "NPDUIS" finds
  nothing.
- **Annual reports** (canada.ca/en/patented-medicine-prices-review/
  services/annual-reports.html): 2018 to 2024 as HTML and PDF. The 2024
  page has 42 HTML tables (sales, price trends, international price
  comparisons, R&D ratios), mostly without captions, so each would need
  its own parser, once a year.
- **List of patented medicines:** HTML for 2020 and 2021 (the 2021 page
  has 103 tables, one per company), PDF for 2015 to 2019, and no list
  after 2021.
- **NPDUIS studies** (CompassRx, Meds Entry Watch, Meds Pipeline Monitor,
  market intelligence reports, chartbooks): HTML pages with tables and
  PDFs. The only spreadsheet found is the CompassRx 10th edition "data
  companion file" (`Datacompanion-CompassRx10thEdition.xlsx`, 88 KB):
  an overview sheet and five top-50 tables (top-selling medicines,
  patented medicines, multi-source generics, single-source non-patented
  medicines and manufacturers by drug cost, public plans 2022/23). The
  9th edition, Meds Entry Watch 9th edition and the 2026 Meds Pipeline
  Monitor pages link no data files.
- The old site (`www.pmprb-cepmb.gc.ca`), which older editions still
  link to, could not be checked: this session's egress allowlist refused
  the host. Its content has moved to canada.ca.
- The underlying NPDUIS database is CIHI's (prescription claims from
  public drug plans); CIHI's own releases are covered by `cihi_`.

Revisit if PMPRB publishes the annual report tables or NPDUIS data as
files, or if a user needs the annual report tables badly enough to parse
each year's HTML.

## Competition Bureau Canada

**Status:** Shipped.

Shipped 2026-09-25: `modules/competition_bureau/`
(`competition_bureau_search_mergers`) over both merger-review reports (2,554
reviews). Checked 2026-09-25: the merger-review reports are full HTML tables
(about 830 reviews since Nov 2023, weekly; about 1,725 from 2015-2023) with
parties, dates, NAICS and outcome; the Tribunal's decisions site refuses
automated requests, and enforcement and market studies are PDFs.
[Details](competition-bureau.md)

## Financial Consumer Agency of Canada (FCAC)

**Status:** Shipped.

Checked and shipped 2026-09-26 as `modules/fcac/`
(`fcac_search_credit_cards`, `fcac_get_credit_card`,
`fcac_search_bank_accounts`, `fcac_get_bank_account`).

What FCAC publishes:

- **Federal CKAN:** the organization is `fcac-acfc`. Its 36 records are
  annual reports, fees reports, access to information and privacy
  reports, accessibility plans and committee briefing books, all HTML
  links, none DataStore-active. Full-text searches for bank fees, credit
  card comparison and financial literacy find nothing from FCAC.
- **Research and Data Exchange** (fcac-research-recherche-acfc.canada.ca,
  a Power Pages site): a catalogue of three survey datasets (Monthly
  Financial Well-being Monitor, 63,412 responses from August 2020 to
  December 2025; Canadian Financial Capability Survey; 2018 Financial
  Well-being Survey). Each is released only through a data-sharing
  request form. The well-being dashboard is a Power BI "publish to web"
  embed, not an API.
- **Complaints and compliance:** the 2024-2025 annual report is one HTML
  page (9 tables, complaints discussed in the text). Commissioner's
  decisions and summaries of proceedings (penalties since 2012, e.g. a
  $4.25M penalty paid by RBC in April 2026) are prose on one HTML page.
  No data files.
- **Comparison tools** (itools-ioutils.fcac-acfc.gc.ca): the Credit Card
  Comparison Tool (`/CCCT-OCCC/`) and the Account Comparison Tool
  (`/ACT-OCC/`). Financial institutions supply and update the products.
  This is the one regularly updated, product-level data FCAC publishes,
  and it exists nowhere else, so the module reads it.

How the tools work (confirmed with plain HTTP requests, English and
French):

- They are ASP.NET WebForms pages with no JSON and no export (the "Print
  or save as PDF" button prints the page). A search is a GET of
  `SearchFilter-{eng|fra}.aspx` for the session cookie and view state,
  then a POST of the filters, answered by a 302 to
  `SearchResult-{lang}.aspx`. Results are ten per page behind
  `__doPostBack` pager links, including "..." links to the next block of
  five pages. A product's detail page opens only by posting its "View
  details" button from the result page it is on; product ids (GUIDs in a
  hidden field, the same in both languages) have no URL of their own. A
  fresh-session GET of the detail page redirects to
  `SessionExpired-eng.aspx`.
- Form values: provinces are numeric and differ between the two tools
  (Ontario is 7 for cards and 16 for accounts; posting "ON" redirects to
  `Error.aspx`). Currencies are CAD, USD and other. The card form hides
  "student" and "secured card" behind a "Show more optional filters"
  postback; student adds 6 student cards to Ontario's 95, secured returns
  the 25 secured cards. "Carry a balance" left the Ontario list at 95.
  The account form takes chequing or savings and nine customer groups
  (senior, GIS recipient, RDSP beneficiary, youth, student, newcomer,
  Indigenous, social assistance, Disability Tax Credit); a group adds its
  accounts (Ontario chequing: 61, 69 with senior, 72 with student).
- Counts seen: credit cards 95 in Ontario, 84 in Quebec, 119 in British
  Columbia, 5 in USD (Ontario), none in "other" currency; accounts 61
  chequing and 38 savings in Ontario, 42 savings in British Columbia, 6
  USD savings in Alberta. Walking the 10 pages of Ontario cards takes
  about 2 seconds.
- Card rows give name, institution, annual fee, purchase rate (sometimes
  a range, e.g. 21.90% to 29.90%), currency and reward categories.
  Chequing rows give the monthly fee, included transactions and the
  low-cost/no-cost flag; savings rows give an interest rate instead and
  name their button `btnViewItemDetailSavings`.
- Detail pages are grey title blocks whose element ids name the section
  (`lblAnnualFeeTitle`, `lblInteresrRateTitle` with the site's typo,
  `lblNSFFeesTitle`, `Label1` for account history), with labelled items
  as `<strong>Label: </strong>value`. The module keys sections by those
  ids, so keys are the same in both languages. Savings interest rates
  come as balance tiers.
- French pages write "30,95 $", "6 000,00 $" (non-breaking spaces) and
  "10,9000 %", and French result order can differ from English for equal
  fees. No-fee wording varies: "No annual fee", "No fee", "None",
  "Aucun frais annuel", "Sans frais", "Aucun".

The module walks the full result list once per province and option set
(cached six hours), filters, sorts and limits locally, and checks the
number of products read against the page's own count, so a short walk
raises instead of being cached. Each call runs in its own cookie jar; a
session-expired or error page is retried once in a new session. Terms:
Canada.ca terms apply. The tools state that the information is provided
by financial institutions and that additional fees may apply.

## CAPP Statistics Handbook (Canadian Association of Petroleum Producers)

**Status:** Not built.

Checked 2026-09-25: 76 Excel tables (reserves, production by field, value of
producer sales from 1947, expenditures, demand), updated each December;
industry copyright, use allowed with attribution. Re-checked 2026-10-02: the
site Terms of Use do not permit automated access, so
it is not built without written permission from CAPP. See
`docs/findings/capp-statistics-handbook.md`.

## Office of the Commissioner of Lobbying (Registry of Lobbyists)

**Status:** Blocked.

Checked 2026-09-25. Two datasets under `ocl-cal` on the federal CKAN
catalogue, both updated weekly (licence `ca-odla-aldg`, the
Commissioner's own open data licence agreement, not the OGL): "Lobbying
Registrations" and "Monthly Communication Reports". Each is one bilingual
zip of CSVs plus an XLSX data dictionary. Neither is DataStore-active.

The zips live on lobbycanada.gc.ca, which answers HTTP 403 with a
Cloudflare challenge page to automated requests (with or without a browser
user agent), and so does the guest search of the registry. The catalogue
metadata is reachable through `ckan_*`, but the data files are not.
Revisit if the files move to open.canada.ca storage or the challenge is
lifted.

## Canadian Grain Commission

**Status:** Shipped.

Checked and shipped 2026-09-26 as `modules/cgc/` (`cgc_weekly_describe`,
`cgc_weekly_query`, `cgc_exports_describe`, `cgc_exports_query`).

**Move to canada.ca (checked 2026-12-25).** The statistics pages are now under
`https://www.canada.ca/en/grain-commission/services/statistics.html`, and the
files under `/content/dam/cgc-ccg/documents/statistiques-statistics/`.
grainscanada.gc.ca kept answering with old copies (weekly file of 2026-10-09,
week 9; exports of 2026-09-29), so nothing failed while our figures stood still
until December. canada.ca links the weekly files of 2018-19 on; those of 2018-19
to 2022-23 are byte for byte the old ones, in both languages. File names change
in 2025-26, and the French names are not translations of the English ones (see
`client.weekly_url`). A missing file is a plain HTTP 404. The French 2026-27
file answered 302 once and 200 to the next requests. The rest of this section
describes the old site, which the module still reads for 2013-14 to 2017-18.

**Federal CKAN.** `organization_autocomplete?q=grain` gives the slug
`cgc-ccg`: 13 datasets, none with a DataStore resource. The useful ones
(Grain Statistics Weekly, Canadian grain exports, Grain deliveries at
prairie points, Producer cars statistics) list per-crop-year CSVs on
grainscanada.gc.ca, but the records were last updated in October 2024 and
stop at crop year 2024-25; 2025-26 and the current 2026-27 are not listed.
"Exports of Canadian grain and wheat flour" points to
`/exports-grain-wheat-flour/csv/exports.csv`, which now answers HTTP 200
with the site's "Error 404" page. So `ckan_*` does not reach current CGC
data, which is why a module was built.

**Reaching grainscanada.gc.ca.** A plain `curl` from the sandbox fails in
the TLS handshake with `SSL_ERROR_SYSCALL`, as reported, but not every
time and not because of ALPN: curl offers `h2,http/1.1` in every case, and
the same URL succeeded with `--http2` and mostly with `--http1.1` in the
same minute. With httpx and fresh connections to the bare host, 3 of 15
failed with `http2=False` and 2 of 5 (on the 25 MB file) with
`http2=True`; the `www.` host passed 30 of 30 in one run and failed once
in a later curl run. The failures are intermittent handshake drops on the
server side, unlike StatCan's fixed ALPN block. The module uses
`www.grainscanada.gc.ca` (the site's own links do) through the shared
client (`http2=True`) and retries connection failures up to 9 times in
all (3 passes over the shared client's 3 attempts). No failure reached
the tools in the live runs.

**Grain Statistics Weekly.** The landing page links the current crop
year's CSV (`/en/grain-research/statistics/grain-statistics-weekly/2026-27/gsw-shg-en.csv`,
2.7 MB and 24,507 rows after 7 weeks; the page still says "15.0 mb")
plus one Excel file per week; an archive page lists 2017-18 to 2025-26
and the CKAN record adds 2013-14 to 2016-17. All 14 English files were
downloaded and parsed:

- Long format: crop year, grain week, week-ending date, worksheet,
  metric, period (`Current Week` or `Crop Year` to date), grain, grade,
  region, Ktonnes (thousands of tonnes). The same 12 worksheets every
  year: Primary, Process, Primary Shipment Distribution, Producer Cars,
  Feed Grains, Feed Grains Shipment Distribution, Terminal Receipts,
  Terminal Exports, Terminal Stocks, Terminal Disposition, Imported
  Grains, Summary.
- A full crop year is 131,000 to 219,000 rows and 12 to 25 MB (2024-25:
  219,182 rows, 24.7 MB).
- The header changes: `crop_year,grain_week,...` to 2016-17,
  `grain_week,crop_year,...` from 2017-18 to 2023-24, and quoted Title
  Case (`"Crop Year","Grain Week",...`) from 2024-25. English files up to
  2017-18 sit in a `csv/` subfolder.
- Week-ending dates are day/month/year, zero-padded or not
  (`09/08/2026`, `11/8/2013`). Week 52 can end on July 31 rather than a
  Sunday. Some years skip a week number (2018-19 starts at week 2).
- Values carry thousands separators to 2023-24 (`1,191.10`), negative
  adjustments in brackets (`(0.4)`), and blank cells as `""` or `.`.
- Rows with no region are national totals (Process worksheet).
- The 2025-26 file does not keep week order (its first rows are
  `Crop Year` rows of week 1).
- `All grades combined` is used for grains not reported by grade (peas):
  in the 2026-27 file it never overlaps per-grade rows, so summing over
  grades does not double count.

French files (`/fr/recherche-donnees/statistiques/statistique-hebdomadaire/26-27/gsw-shg-fr.csv`,
two-digit crop years) are Windows-1252 with French headers and labels
("Silos primaires", "Livraisons", "Blé", "Semaine en cours"). Since
2025-26 the accented letters are missing from the header ("Silo Agr",
"Activit"); the 2014-15 file writes dates as `10AUG2014`. Row counts
differ slightly from the English file (2025-26: 218,434 French rows,
218,374 English), and the French Summary worksheet has a "La semaine
précédente" period the English one lacks. French names are not spelled
consistently: the weekly files write "Colombie britannique" and "Saint
Laurent", the exports file "Saint-Laurent", and the French exports file
splits Vietnam across "Viet-Nam" (2013) and "Vietnam" and Côte d'Ivoire
across "Cote-d'Ivoire" and "Côte d'Ivoire"; China is "R.P. de Chine".
Filters therefore ignore hyphens, spaces and apostrophe style, and an
unknown value lists the names that contain it ("Chine" suggests "R.P. de
Chine").

Checked values: week 7 of 2026-27 (ending 2026-09-20) gives canola
deliveries to primary elevators of 55.1, 217.7, 91.8 and 2.6 thousand
tonnes in Manitoba, Saskatchewan, Alberta and British Columbia, 367.2 in
total, the same as the CGC's week 7 Excel report. The file for that week
has Last-Modified Thursday 2026-09-24.

**Monthly exports.** "Exports of grain from licensed facilities"
(`/en/grain-research/statistics/exports-grain-licensed-facilities/csv/exports.csv`,
French `/fr/recherche-donnees/statistiques/exportations/csv/exportation.csv`):
50,397 rows, January 2013 to July 2026 (Last-Modified 2026-08-24), with
year, month name, grain (42 names, including imported and "US" grains),
grade (`--` when ungraded), Ktonnes, elevator type (PRIMARY, TERMINALS,
CONTAINER), port region, world region (blank for "Not Specified") and
destination (156 countries). The English file is Windows-1252
("Türkiye"). The CSV lags the monthly Excel files by about a month.
Canola exports to China P.R. in calendar 2025 sum to 2,125.7 thousand
tonnes.

**What was built.** Describe tools list the weeks, worksheets and their
metrics, periods, grains, regions and grades (or the export dimensions);
query tools filter (ignoring case, accents, hyphens, spaces and
apostrophe style; one value or a list),
bound weeks or years, and either return published rows or sum per week
(or per month, calendar year or crop year for exports) over the columns
not kept in `group_by`. Summing weekly rows refuses to mix metrics or
periods. Weekly tables are held column-wise so a full crop year costs a
few MB of memory. `lang="fr"` reads the French files.

Not covered: grain deliveries at prairie points (annual), producer car
allocations (a separate weekly CSV; the weekly file's Producer Cars
worksheet has the shipments), elevator charge summaries, varieties by
acreage insured, grain quality data, and the Excel-only weekly reports.

## National Forestry Database

**Status:** Shipped.

Checked and shipped 2026-10-02 as `modules/nfd/` (`nfd_list_tables`,
`nfd_describe_table`, `nfd_query_table`, `nfd_table_comments`). The
Canadian Council of Forest Ministers' National Forestry Database
(nfdp.ccfm.org, with the Canadian Forest Service) pairs with `cwfis_` and
`nrcan_nbac_`. Federal CKAN only links a Zenodo record, not these files.

**Terms.** `terms.php`: "made available for public use under the Open
Government Licence - Canada version 2.0".

**Reaching it.** Port 80 answers; port 443 timed out on every attempt from
the build machine (curl and httpx, several minutes apart), although the
brief gave https URLs. The site's own pages link its files as
`http://nfdp.ccfm.org/...`, so the module uses http and follows a redirect
if the host later moves to https. Re-test https before treating this as
permanent.

**Catalogue.** The Download page (`/en/download.php`, `/fr/download.php`) has
25 tables, not 37 (25 CSV, 25 XLSX, 25 dictionaries, 19 comments files;
the 6 fire tables 3.1.1 to 3.2.3 have no comments, HTTP 404). Table
numbers are the NFD's own: 2, 3.1.1 to 3.1.3, 3.2.1 to 3.2.3, 3.3, 4, 5.1,
5.2, 6.1 to 6.6, 7, 8.1.1 to 8.1.4, 8.2.1 to 8.2.3. File names contain
spaces, commas and parentheses and must be percent-encoded. One table's
dictionary link is single-quoted in the HTML; the French page is
Windows-1252 with HTML entities.

**Files.** One bilingual CSV per table (UTF-8 with BOM, CRLF): English and
French columns for year, jurisdiction, each category and the value. Last
modified 2026-07-30 on all; the dictionaries are dated 2026-04-17 to
2026-06-19. Years: 1940 to 2024 for harvest, 1970 for property losses,
1975 for regeneration and insects, 1988 or 1992 for pest control, 1990 for
wood supply, fires (to 2025) and revenues. All 25 tables were downloaded
and parsed; the module was run against every one (describe, a BC query,
comments).

- Property losses (3.3) has six columns with a combined `Year / Année`
  heading and no category pairs; every other table has the same
  `Year, Année, ISO, Jurisdiction, Juridiction, <pairs>, <value>, qualifier,
  <valeur>, qualifier` shape (the two value columns matched in the files
  compared).
- Values are blank where the agency gave none; the qualifier then says why.
  Nine codes, identical in all dictionaries and case-sensitive (`E` is
  estimated by Statistics Canada or the CFS, `e` by the provincial agency;
  `U` is not available and large, `u` not available and very small): `a`
  actual, `p` preliminary, `r` revised, `n` not applicable, `s` too small.
  One harvest row has a value and no code.
- Labels carry footnote markers (`Prescribed burning*b`, `Fuelwood*b and
  firewood*c`); the text is in the comments workbook (sheets `21_EN` and
  `21_FR`, with ISO, jurisdiction, year, comment, footnotes; property
  losses adds Protection Zone).
- Yukon is `YK` in table 6.2 and `YT` elsewhere; wood supply has `GC`
  ("Canada", the federal government, 59 rows); property losses has `NP`
  (national parks); Nunavut appears only in some tables.
- Keys repeat: 110 groups in wood supply, 10 in roundwood harvest, 3 or 4
  in each fire table and 1 in property losses (for example Prince Edward
  Island 2007 human-caused fires: two rows, 0.02 and 18 ha; New Brunswick
  2005 other roundwood, federal land: one `u` row and one `E` row of
  30,009 m3). They are kept as published.
- 8.1.4 and 8.2.3 put rates (kg/ha, BIU/ha, PIB/ha) and totals in one value
  column, told apart by `Unit of Measure`; summing across them is wrong, so
  the tool refuses a `group_by` that would.
- Spelling slips in the files: `Renenues` (table 7 heading), `Valuer (en
  dollar)`, `julliet` in a dictionary, `Douglas-Fir` and `Douglas-fir` in
  6.5, an untranslated `Other` in a French treatment column, French month
  names in both capitalizations in 3.2.2, and `2 Billion Trees` with an
  empty French label.

**Checks.** Area burned 2023 summed over causes and the 12 reporting
jurisdictions: 17.6 million ha; British Columbia 2.84 million ha.

**Not built.** The XLSX copies (same data as the CSV) and the NFD profile
and glossary pages.

## Agriculture and Agri-Food Canada (AAFC)

**Status:** Covered (via `ckan_*`).

Checked 2026-09-26. `organization_autocomplete?q=agriculture` gives
`aafc-aac`: 399 datasets, all under the Open Government Licence. Most are
geospatial (Annual Crop Inventory, soil surveys and Soil Landscapes of
Canada, agroclimate indicators, Canadian Drought Monitor, crop spatial
density, grain elevator locations), served as GeoTIFF, file geodatabase,
GeoJSON and ESRI REST.

The market information is a set of bulk files on `od-do.agr.gc.ca`, each
a CSV, JSON and XML with bilingual columns and an HTML data dictionary:

| Dataset | File | Latest data on 2026-09-26 |
|---|---|---|
| Weekly Red Meat Slaughter | `WeeklyRedMeatSlaughter_AbattageAnimauxViandeRougeHebdomadaire.csv` | week ending 2026-09-19 |
| Monthly Red Meat Slaughter | `MonthlyRedMeatSlaughter_AbattageAnimauxViandeRougeMensuelle.csv` | 2026-09-26 (month to date) |
| Weekly Poultry Slaughter | `WeeklyPoultrySlaughter_AbattageVolailleHebdomadaire.csv` | 2026-09-19 |
| Imports and exports of poultry and red meat | `MeatImportExport_ImportationExportationViande.csv` | 2026-09-19 |
| Imports and exports of eggs and egg products | `Egg_ImEx_ImEx_Oeufs.csv` | 2026-09-26 |
| Poultry and egg products in storage | `PoultryEggStorage_StockageVolaillesOeufs.csv` | 2026-09-01 |
| Dairy statistics and market information (Canadian Dairy Commission data) | `CDC_CCL.csv` | 2026-07-31 |
| Daily Wholesale Prices Report (last 55 weeks, 42 MB; archives by 5-year zip) | `DailyWholesalePrices_PrixDeGrossistesQuotidiens.csv` | 2026-09-23 |
| Weekly Wholesale Prices (last 55 weeks) | `WeeklyWholesalePrices_PrixDeGrossistesHebdomadaires55.csv` | regenerated nightly |
| Horticulture Monthly Storage Reports | `MonthlyStorageReports_RapportsMensuelsEntreposage.csv` | timed out once; not read |
| Weekly FOB Market prices | `WeeklyFOBMarketPrices_PrixDeMarcheFABHebdomadaire.csv` | 2014-05-23 (discontinued) |

Every file had Last-Modified 2026-09-26 02:57 GMT: they are regenerated
nightly, even though the CKAN records were last edited in 2023-2025.
Their DataStore copies are not usable: twelve market resources are
flagged `datastore_active`, but `datastore_search` answers "Resource not
found" for eleven of them (Meat Imports Exports, both FOB price files,
Horticulture storage, the seven Daily Wholesale Prices archive zips), and
the one that answers (Daily Wholesale Prices, 55 weeks, 197,291 rows)
stops at 2025-12-05.
`ckan_get_dataset` returns the current file URLs; `ckan_datastore_search`
should not be used for AAFC market data.

AAFC's own site (agriculture.canada.ca) has no separate data portal or
JSON API: the red meat and livestock market information pages link to
these open.canada.ca records and to AIMIS (`aimis-simia.agr.gc.ca`), an
interactive report generator built from HTML forms. A module would add
typed columns and filters over files that are already current and
reachable, so none was built. The Canadian Dairy Commission's own data
has a separate roadmap row.

## CFIA (Canadian Food Inspection Agency)

**Status:** Shipped 2026-09-26: `modules/cfia/` (3 tools) for the
inspection.canada.ca animal disease tables; the rest through `ckan_*`.

### CKAN (`cfia-acia`)

Checked 2026-09-26. `organization_autocomplete?q=inspection` gives
`cfia-acia`: 267 datasets, mostly food testing results:

- Animal Rabies Cases in Canada: 2011-2013, 2014-2018, 2019-2021, 2022
  and 2023 as separate datasets, all DataStore-active (monthly counts by
  province and species; 156 to 780 rows each).
- Federally Reportable Aquatic Animal Diseases in Canada 2010-2025: two
  DataStore-active CSVs (295 and 157 rows, including blank rows).
- Federally Reportable Diseases for Terrestrial Animals in Canada
  (2010-2021): one bulk CSV, not DataStore-active, not updated since
  2021.
- CFIA National Microbiological Monitoring Program data by fiscal year
  (2015/2016 to 2024/2025), Food Safety Action Plan targeted surveys,
  chemical residue monitoring, authenticity surveys (honey, oils, fish
  and meat species substitution), plant pest surveillance (emerald ash
  borer and others to 2020), Class I recalls with public warnings
  (2018-2021), many DataStore-active.

Recalls are a separate roadmap row (Government of Canada Recalls and
Safety Alerts).

### inspection.canada.ca tables (`cfia_`)

Verified live on 2026-09-26 in English and French.

Access and terms: the pages link the Canada.ca terms,
which allow non-commercial reproduction with the title, author and a
note that it copies the version at the source URL; every result carries
the page URL and its "Date modified" in its provenance. Retired URLs
answer HTTP 410 (the yearly `...-canada-2025` pages and the old CFIA
terms page), which the module reports as a layout change. The client
sends at most one request per second. None of the tables has a JSON or
CSV file behind it: the pages load only the WET toolkit, Adobe
analytics and Font Awesome, and the premises table is sorted and
filtered client-side by wet-boew attributes over the inline HTML. The
HPAI dashboards page embeds Power BI, which was not used.

Pages used (French equivalents under `/fr/sante-animaux/animaux-terrestres/maladies/declaration-obligatoire/`):

- `/en/animal-health/terrestrial-animals/diseases/reportable/canada`
  ("Federally reportable diseases for terrestrial animals in Canada").
  Sixteen Disease/Total tables, one per year from 2011 to 2026, under an
  `<h2>` holding the year. They are **yearly totals**, not monthly
  counts: each total links to a per-disease "data by month" page. The
  page states "Current as of: 2026-08-31" and was modified 2026-09-10.
  Spot values: 2026 avian influenza 19, chronic wasting disease 7,
  equine infectious anemia 7; 2022 avian influenza 279; 2013 equine
  infectious anemia 36. The French page lists diseases in French
  alphabetical order and spells scrapie "Tremblante du mouton" in 2019
  and "Tremblante" elsewhere; avian influenza is "Notifiable avian
  influenza" for 2014-2016. Keyed by disease, the French counts equal
  the English ones for every year. Anaplasmosis (2011, 2013) and anthrax
  (2011, 2012) carry table notes: anaplasmosis left the list on April 1,
  2014, and the CFIA no longer reports anthrax detections.
- The per-disease pages with one row per confirmation (Year, Date
  confirmed, Location, Animal type infected; BSE adds Age of animal):
  chronic wasting disease (`cwd/herds-infected`, 101 rows 2011-2026,
  modified 2026-09-10, plus a separate 1996-2010 yearly table that is not
  read), scrapie (48 rows 2011-2019, three marked atypical), bovine
  tuberculosis (6), cysticercosis (5), BSE (3), trichinellosis (1) and
  avian influenza before 2021 (17 flocks 2014-2016). Some rows stand for
  several herds ("Elk (3 herds)", "Wapiti (3 troupeaux)"); counting
  those, the detection rows add up exactly to the yearly totals for all
  42 disease-year pairs. One bovine TB row's location is "Alberta and
  Saskatchewan". Equine infectious anemia's page is one table per
  province and year, stops at 2019 and was modified 2023-09-18, so only
  its yearly totals are served; Newcastle disease links to a control
  zone map.
- `.../avian-influenza/latest-bird-flu-situation/investigations-and-orders`:
  one row per infected premises since December 2021 (662 rows: Date
  detected with a `data-order="YYYYMMDD"` sort key, premises id and
  municipality, province, premises type, WOAH classification, primary
  control zone, status of the order). A current premises has a hidden
  "quarantine" span, a released one a "*" table-note link. On
  2026-09-26: 12 current (Manitoba 6, Alberta 3, Saskatchewan 3) and 650
  released, which matches the status-by-province table province by
  province; by year of detection 1 (2021), 280 (2022), 132 (2023), 102
  (2024), 121 (2025), 26 (2026). The newest was AB-IP116, County of
  Vermilion River, detected 2026-09-26 in PCZ-337.
- `.../latest-bird-flu-situation/status-province`: current and released
  premises and estimated birds impacted by province (modified
  2026-09-25; birds column "Updated: 2026-09-04"; totals 12, 650 and
  17,561,900 birds; New Brunswick "Under 100").

Quirks handled (each covered by a fixture test):

- The French pages hold data errors the English ones do not: the French
  scrapie page dates a 2019 flock "21 huin", the French avian influenza
  page writes "9 décembre" for a flock the English page dates December
  19, 2014, and the French premises table gives six premises another
  detection date (AB-IP116 on September 25 against 26, ON-IP58 on
  February 12 against 21, BC-IP196 to 199 on November 16 against 17) and
  malformed sort keys to twelve more ("202411222", "2022061er"). Dates,
  counts and statuses always come from the English page; `lang="fr"`
  takes the labels (municipality, animal type, control zone "ZCP-...",
  published date text) from the French page, joined by premises id, or
  by row for detection pages only when every row's year lines up.
- Premises ids hide a sort padding digit (`BC-IP<span class="wb-inv">0</span>99`
  displays as BC-IP99). The released marker is usually inside `<sup>`
  but not on QC-IP65, and on AB-IP84 the English page uses the French
  label "Note de bas de page". On the French page AB-IP104's location
  sits inside the `<sup>`.
- Cell spellings: "Non-commercial", "captive wild" (untranslated on the
  French page too), "non- commerciale"; "N/A - LPAI" (sometimes with a
  no-break space) for four 2024 low pathogenic premises; N/A written
  "s.o.", "S.O", "o.s."; two orders in one cell ("Revoked" then "PCZ-239
  Revoked"); "Released" or "Zone libérée" for 2022 premises without a
  zone. The French status table writes "`0" for British Columbia's
  current premises and groups thousands with spaces; the French premises
  table spells Prince Edward Island "Île-Prince-Édouard".
- A missing table, renamed column, table outside a year heading or
  unreadable count raises `UpstreamError` instead of returning partial
  figures.

Yearly totals and premises counts are maintained separately and differ
slightly for avian influenza (2022: 279 flocks against 280 premises;
2025: 119 against 121); both are returned as published, with a note.

`reproduce_code` (added 2026-09-27) used to fall back to the generic HTML
path for these tools, which read one table (the 2011 one for the yearly
counts) and none of the tool's steps. `reproduce/cfia.py` now writes
scripts that parse the pages as `cfia/client.py` does (BeautifulSoup in
Python and in Stata's Python block, rvest/xml2 in R, Gumbo/Cascadia in
Julia) and repeat each tool's steps: every year table, the year range,
the disease match with its aliases and the totals; the detection rows
with herd counts, dates, provinces and BSE ages, the filters (English or
French animal names) and the counts; the premises with their markers,
labels, filters, counts and limit, plus the status-by-province table.
With `lang="fr"` the scripts read data from the English pages and labels
from the French ones, joined as the tool joins them. They stop, as the
tool raises `UpstreamError`, when a page loses the structure the client
checks for. Header names, vocabularies, patterns, URLs and province and
disease names come from `cfia/constants.py` and the client, and each
script's header names the pages, the query, each page's "Date modified"
and the credit line the Canada.ca terms ask for. Checked live on
2026-09-27 on 10 calls (all three tools, English and French): the R,
Python and Julia scripts and the Stata script's Python block, run line
by line, returned the tool's rows and totals or counts in every case.

## Job Bank labour market information (ESDC)

**Status:** Covered (via `ckan_*`).

Checked 2026-09-25. Three ESDC datasets on the federal CKAN catalogue:

- **Wages** (`adad580f-...`): one CSV per year, 2018 to 2025, all
  DataStore-active. The 2025 file has 44,376 rows: NOC 2021 occupation by
  province and economic region, with low, quartile, median, average and
  high wages, data source, reference period, annual-wage flag and share
  of employees with non-wage benefits. Wages are strings in the
  DataStore.
- **Job Postings Advertised on Canada's National Job Bank Website**
  (`ea639e28-...`): monthly CSVs (English and French), 88 resources;
  English months are DataStore-active only sometimes (August and June
  2026 yes, July and May no). August 2026 has 53,799 postings with NOC,
  NAICS, location, vacancy count, salary range, hours and benefit flags.
- **3-Year Employment Outlooks** (`b0e112e9-...`): 28 CSV/XLSX files, from
  2013-2015 to 2025-2027 (NOC 2021), none DataStore-active.

`ckan_datastore_search` already queries Wages and the active posting
months; the rest are bulk downloads via `ckan_get_dataset`. A dedicated
module would add little beyond typed wage columns and picking the
DataStore-active month, so none was built.

## IRCC monthly updates (permanent and temporary residents, asylum)

**Status:** Shipped.

Checked 2026-09-25 and shipped 2026-09-26 as `modules/ircc/monthly/`
(`ircc_monthly_list_tables`, `ircc_monthly_describe_table`,
`ircc_monthly_query`).

IRCC publishes 12 "Monthly IRCC Updates" datasets on the federal CKAN
catalogue. Their organization is `cic`, not `ircc`: `organization:ircc`
matches nothing, and the server's routing hints said `ircc` until this
check. The 12 datasets list 96 CSV resources, 67 of them in current
(non-archived) datasets: permanent residents, French-speaking permanent
residents, Express Entry admissions and invited candidates, study
permit holders (including by designated learning institution), TFWP,
IMP and post-graduation work permit holders, temporary-to-permanent
transitions, asylum claimants, and the archived Syrian, Afghan and
resettled refugee series. None is DataStore-active.

The files are served from
`www.ircc.canada.ca/opendata-donneesouvertes/data/ODP-*.csv` without a
challenge. What all 96 turned out to need:

- 94 are tab-separated despite the extension; two archived files
  (`ODP-Afghan-AgeGroup`, `ODP-Syrian_Refugees-Admissions-SkillLevel`)
  are comma-separated and repeat every column as `Copy of <name>`.
- Long format: time columns (`EN_YEAR`, `EN_QUARTER`, `EN_MONTH` as
  `Jan`...`Dec`), then dimensions as English/French column pairs, then
  `TOTAL`. Express Entry candidate tables and secondary-migration
  asylum data are yearly only; the archived refugee tables have no time
  at all; asylum by office type has a month but no quarter. In the
  study permit DLI files `TOTAL` comes right after the time columns and
  the institution-name column has no French pair (one header spells it
  `INSTITUION`).
- Monthly coverage is January 2015 to July 2026 on the day checked.
  Rows are not in time order.
- Counts are rounded to multiples of 5; `--` marks a suppressed count
  (1 to 4). No file has an aggregate "Total" row, so summing does not
  double count.
- `ODP-PR-FRE_SP_IMMCAT.csv` has no header row at all; the tool reports
  it as unreadable instead of guessing column names.
- The largest files are about 30 MB (`ODP-PR-PT_NOC4`, 181,340 rows;
  `ODP-TR-Work-IMP-PT_NOC4`, 159,335 rows).

Reconciliation: summing `ODP-PR-PT_IMMCAT` over all provinces and
categories gives 470,745 permanent residents for 2023 and 482,570 for
2024, against IRCC's published 471,771 and 483,640 (within 0.3%; the
gap is rounding and suppression). The live smoke test checks the 2024
figure.

What was built: a catalogue read live from open.canada.ca (cached a
day), a describe tool listing each table's dimension keys, values and
first and last period, and a query tool that filters by dimension
(English or French values), bounds years, and sums to month, quarter or
year over the dimensions kept in `group_by`, reporting how many
suppressed cells each total contains. `reproduce_code` rebuilds the
file download and filters and notes that the tool's summing is not
repeated in the script.

December 31 tables (added 2026-12-25): permits valid on December 31, 2000 to
2024, are published only as XLSX, one file per language
(`EN_ODP_annual-TR-Study-IS_PT_study_level_year_end.xlsx` and seven more in the
study and work permit datasets; two names are in lower case). Years run across
the columns, a subtotal follows its parts one label column to the left, and
"Total" rows are IRCC's own (unique persons), so they are kept instead of a sum
of rounded cells. Ontario study permits: 540,105 (2023) and 482,100 (2024);
Canada: 996,375 (2024). There is no national row by study level, program or
CMA; the 2024 sum over provinces, 984,080, is Canada's total less the 12,290
permits whose province is not stated and rounding. The CSV tables of the same
datasets count permits that became effective in a period, which is another measure.

## CRA individual tax statistics and benefit statistics

**Status:** Shipped 2026-11-19 as `modules/cra_tax_stats/` (T1 Final Basic
Tables and FSA tables); benefit statistics stay covered via `ckan_*` +
`ckan_read_resource`.

Rechecked 2026-11-19 before building: the T1 editions that still read are tax
years 2018 to 2024 (2024 adds separate English and French files and drops Table
5); every CSV link of tax years 2015, 2016 and 2017 answers 404 on www.canada.ca,
2012 too, and 2014 points to the retired cra-arc.gc.ca host. Table 1 is in
millions of dollars to 2021 and thousands from 2022; Table 3 changed in 2022 from
line items by source to sources by province. The FSA series ("Individual Tax
Statistics by Forward Sortation Area", separate from ITSA, which is by census
geography) covers tax years 2017 to 2021, in dollars to 2020 and thousands in
2021. Some resources link the wrong file (2021 Table 2 for Alberta and Quebec are
PDFs; 2024's French Nova Scotia Table 2 is the English file), so the module
matches files by name. Not built: ITSA by CMA, CD and CSD (tax years 2010 to
2024), still read with `ckan_read_resource`.

Checked 2026-09-25. Individual Income Tax Return Statistics (formerly T1
Final Statistics) appear as one dataset per tax year, 2011 to 2022, each
with 7 to 143 resources: per-table CSVs (general statement by province,
returns by income class, age and sex) plus PDFs and explanatory notes.
File names and table numbering change between editions (`t01ca.csv`,
`table1.csv`, `tbl1_ac.csv`), so a cross-year series needs a lookup table
per edition. CRA also publishes benefit statistics by forward sortation
area (Canada Child Benefit by benefit year, Canada Carbon Rebate
recipients). None is DataStore-active; `ckan_get_dataset` gives the
files, and since 2026-10-02 `ckan_read_resource` reads them (checked live:
Table 1a by FSA for the 2020 tax year, `tbl1a-en.csv`, 1,679 FSA rows, and its
French `tbl1a-fr.csv`; both under the Open Government Licence - Canada). A
dedicated module would only be worth it to harmonize T1 tables across editions.

## Parliamentary Budget Officer

**Status:** Shipped.

Checked 2026-09-25 and 2026-09-26; shipped 2026-09-26 as `modules/pbo/`
(`pbo_search_publications`, `pbo_get_publication`).

There is no data portal (`/en/data` is 404), but the website reads a
public JSON API at `https://99bank.pbo-dpb.ca/distribution/1/` (also
served as `rest-393962616e6b.pbo-dpb.ca`), found in the site's scripts:

- `/publications`: 863 publications, newest first, a fixed 15 per page
  (`per_page` and `limit` are ignored), Laravel `meta` with `total` and
  `last_page`. `types=ES,NT` filters by type code, `tags=<id>` by tag.
  Types seen: RP report, NT note, LEG legislative costing note (185),
  ES cost estimate, OA additional analysis, LIBARC archived (2008-2021).
- `/publications/<id>`: the full record, with bilingual titles and
  abstract, the website link, the PDF (`artifacts.main.<lang>.public`)
  and `pboml_document`, a base64 YAML data URL in PBO's own markup
  (PBOML 1.0.0).
- `/search?query=`: a list of `{type, score, payload}` across content
  types; the module keeps `Publication` ones.
- `/tags` (153 series and topics), `/news-releases` (93) and
  `/information-requests` (1,121 requests PBO sent to departments, with
  dates, status and summaries; exposed 2026-09-27, see below).

PBOML slices are `heading`, `markdown`, `svg` (charts, no data), `table`
(`variables` maps column ids to bilingual labels; `content` rows hold
numbers or `{en, fr}` text), `html` (a table per language, used by the
Economic and Fiscal Outlook) and `kvlist` (key/value lists; `print_only`
ones are author credits and are skipped). Of 42 sampled publications, 21
had tables: legislative costing notes since 2021 and most reports since
2025. Archived and pre-2021 reports have no PBOML and return only their
PDF link.

Checked values: RP-2627-002-S (Economic and Fiscal Outlook 2026) gives
real GDP growth of 1.7% for 2025 and 1.1% for 2026 in its first table;
ES-2627-002-M (motion M-24) gives the proposed bracket rates of 34%,
35% and 36% above $500,000.

Terms: PBO materials may be used and reproduced for personal and
non-commercial use without permission, unaltered and with attribution;
commercial use needs permission. The tools pass tables through as
published and say so in their provenance.

The interactive tools (Federal Employment Tracking Tool and others) load
static JSON with build-hashed names; they are not covered.


### Information requests (added 2026-09-27)

`pbo_search_information_requests` and `pbo_get_information_request`.
Checked live 2026-09-27:

- `/information-requests` returns all 1,121 requests (IR0001, December
  2008, to IR0959, September 2026), newest first, 40 per page over 29
  pages. It ignores every filter tried (`department`, `departments`,
  `search`, `query`, `request_status`), so the module reads the whole
  register (about 30 seconds cold, cached 6 hours) and filters locally.
  `/search?query=` does return `InformationRequest` hits, but ranked and
  capped, so it is not used.
- Values seen: status completed 1,080, pending 20, pending_correspondence
  14, canceled 6, pending_data 1; disposition all_disclosed 836,
  disclosed_in_part 160, nothing_disclosed 67, does_not_exist 28, null 30;
  108 departments (FIN 168, DND 108, CRA 84, TBS 60, ESDC 56).
- Request numbers are not uniform: 9 are `RI…` and some carry a suffix
  (`IR0080a`). The detail path takes only the numeric `id`
  (`/information-requests/IR0959` answers with the website's HTML), so the
  number is resolved through the register.
- Detail adds `files` (request letter, reply letter, other letters; 51 of
  52 sampled were PDF, one DOCX) and `contacts` (PBO staff names and
  phone numbers, not passed on). A letter's `urls` is `{en: {public},
  fr: {public}}`, or a bare `{public}` when bilingual; one language can be
  null, in which case the other is returned.

## Canadian Dairy Commission and provincial marketing boards

**Status:** Shipped (CDC); provincial boards not built.

Checked 2026-09-26; shipped the same day as `modules/cdc/` (6 tools,
prefix `cdc_`). Live smoke test: `scripts/smoke_test_cdc.py`.

### What the CDC publishes in machine-readable form

- **Special milk class component prices**: one static CSV per calendar
  year, `cdc-ccl.ca/sites/default/files/pricing/pricing_history_<year>.csv`,
  2002 to the current year (2001 and next year answer 404 with an HTML
  page). The "History of Special Milk Class Prices" form on
  `/en/pricing/history` is a Drupal POST that only sets a `file_link`
  cookie pointing at that file, so the file is read directly. Columns:
  `Milk Class`, `Effective Date` (with a time, `2025-01-01 00:00:00`),
  `Butterfat($/kg)`, `Proteins($/kg)`, `Other solids($/kg)`. Classes:
  4A, 5A, 5B, 5C from 2002; 3D from April 2013; 4M from June 2020. Rows
  are unsorted. A price the CDC does not set is `0` or blank: 4(m)
  butterfat, 4(a) butterfat before 2024, 4(a) solids-non-fat for recent
  months (posted around the 5th of the next month), and months not yet
  announced (the 2026 file already has November and December rows for
  3(d) and 4(a) butterfat). The tool returns None for these. October
  2026 5(a) is 4.6287 / 8.6652 / 1.2415 in both the CSV and the
  "Component Pricing" page. `cdc_get_component_prices`.
- **Butter support price** (node 720): one HTML table, 2010-2026, labels
  like `2024 (May)` and `2022 (Sept.)`; a plain year takes effect
  February 1. The French page writes `10, 5662`; values are read from the
  English page, and with `lang="fr"` the row labels (`2024 (mai)`,
  `2023 (fév.)`) come from the French page when its rows, dates and prices
  line up with the English ones (they did on 2026-09-26). The CDC stopped buying skim milk powder in 2017, so there
  is no powder support price. `cdc_get_butter_support_prices`.
- **National milk production target (total quota)**: one HTML page per
  year, 2017-2026, linked from node 653 (earlier years by email request).
  Layouts differ: 2017-2019 label rows `December 2019` (the English 2019
  page has `Mars 2019`), 2020 onward only the month; 2017 and January to
  July 2018 add a "% change from same month 1 year ago" column; 2018 is
  split into "Total quota before August 2018" and "since August 2018" and
  has no December; the 2023 page gives March as `34,889,4085` (kept as
  text, value None). Tables carry the placeholder caption "Caption text".
  Figures are read from the English pages; with `lang="fr"` the French
  index (node 653 in French lists the same years) supplies the French
  page linked for each year. `cdc_get_national_quota`.
- **Harmonized Milk Classification System** (node 717): five HTML tables,
  31 classes and subclasses, with a rowspan for 4(a)'s six product lines
  and footnote links in `<sup>`. `cdc_get_milk_classes`.
- **CDC market data**: `od-do.agr.gc.ca/CDC_CCL.csv` (also XML and JSON),
  the resources of the open.canada.ca dataset "Dairy statistics and market
  information" (`308a7041-413a-47a0-9604-ae1c55676693`, organization
  aafc-aac, Open Government Licence - Canada, not DataStore-active). One
  bilingual 4 MB file of 22,321 rows, regenerated daily (Last-Modified
  2026-09-26), with four datasets: Total Production - CDC (litres by
  province, January 2016 to July 2026), Provincial Sales P10 - CDC and
  Sales by Region - CDC (East/West; litres, kg and dollars of butterfat,
  protein and other solids by class and subclass, July 2020 to July 2026),
  and Farms with milk shipments (count on August 1, 2016-2025). The data
  dictionary lists which confidential classes are folded into others.
  `cdc_query_market_data`. This file is AAFC-hosted but is the CDC's own
  data; AAFC's broader dairy portal (Canadian Dairy Information Centre)
  is left to the AAFC work.

Not machine-readable: the monthly Market Updates are Articulate Rise
presentations (`share.articulate.com`), cost of production studies and
annual reports are PDFs, and butter and skim milk powder stocks are not
published by the CDC. The CDC organization `cdc-ccl` on open.canada.ca
has no datasets.

Terms: the site links the Government of Canada terms (canada.ca
transparency/terms). The module requests at most 2 per second
and caches past years for 7 days.

### Provincial boards and national agencies

| Source | Decision | Evidence (2026-09-26) |
|---|---|---|
| Dairy Farmers of Ontario (milk.org) | PDF only | Quota exchange archive: monthly `MMS-Exchange-Summary-<Month>-<Year>.pdf`; annual reports PDF; prices behind the industry login. |
| Les Producteurs de lait du Québec (lait.org) | PDF only | The statistics selector posts `action=get_statistics` to `admin-ajax.php` and returns links such as `fichiers/stats/2025/202506PF.pdf`: one PDF per month and statistic (farm prices, quota prices and transactions, sales by class, production). |
| Alberta Milk | PDF only | Monthly `quota-summary` PDFs; the quota page shows 14 months of average prices, components and quality as text only. |
| BC Milk Marketing Board (bcmilk.com) | Blocked | Every request gets HTTP 202 with `sg-captcha: challenge`. |
| Egg Farmers of Canada | Blocked (terms) | Weekly producer prices, cost of production, production, imports and industrial product declarations are Tableau Public views (workbook `ESPMarketInformationDataExternalv2`, profile `mis.eggs`); `<view>.csv?:showVizHome=no` exports CSV, but only the current fiscal year's default filter (3,344 producer price rows, weeks 202601-202638). The site's terms allow use "only for your own personal non-commercial purposes" and prohibit "reproduction, retransmission, distribution ... republication" without written permission. Cloudflare answered its "Sorry, you have been blocked" page to a request made seconds after two others. |
| Chicken Farmers of Canada | PDF only | Monthly `Market-Update-<Month>-<Year>.pdf`. |
| Turkey Farmers of Canada | PDF only | Yearly facts page and `turkey-stats-1974_2025.pdf` e-book. |
| Canadian Hatching Egg Producers (chep-poic.ca) | Blocked | TLS verification fails (unable to get local issuer certificate); plain HTTP answers 403. |
| Farm Products Council of Canada | No data | Organization `fpcc-cpac` has 0 datasets on open.canada.ca; its site reset connections. |

Alternatives, named in `cdc_list_datasets`: StatCan tables through `wds_`
(milk production and utilization 32-10-0113-01, dairy products
32-10-0112-01, milk and cream sales 32-10-0114-01, poultry meat
32-10-0117-01, eggs 32-10-0121-01 and 32-10-0119-01, chick and poult
placements 32-10-0120-01, all checked through getCubeMetadata), and Global
Affairs Canada's tariff rate quota holder lists for dairy, chicken, eggs
and turkey through `ckan_search_datasets(portal="federal",
fq="organization:dfatd-maecd")`.

## ISED Business Number (BN) validation

**Status:** Blocked.

Checked 2026-09-26. No tool built; `ised_corporations_get_corporation`
already accepts and returns business numbers for federal corporations.

- **BN Web Validation Look-Up Tool**: the Treasury Board "Data Reference
  Standard on the Business Number" (effective May 7, 2024) lists it as
  "accessible only via login". Its link goes to ISED's Keycloak sign-in
  (`sso.ised-isde.canada.ca/auth/realms/individual`, client
  `bnsearch`); the application, `ised-isde.canada.ca/app/scr/isedbnapi/
  web/searchBn-chercherNe`, answers 302 to
  `oauth2/authorization/keycloak` without a session. CRA's privacy impact
  assessment summary for the Web Validation Service says it "is only
  available to government departments who have adopted the use of the BN
  under the Terms of Use (ToU) or in the case of Provincial users a
  Memorandum of Understanding", disclosure rests on ITA 241(4)(l) and ETA
  295(5)(j) for program administration, and participants may not disclose
  the results further. No public endpoint, fields or rate limits exist.
- **CRA GST/HST Registry**: confirms one GST/HST number given the business
  name; its terms say it "is not intended to be a search engine", may be
  used "only to validate the GST/HST number of a business", and "any
  commercial reproduction of the registry results is strictly
  prohibited". It validates GST/HST accounts, not BNs in general. Not built.
- **Canada's Business Registries** (`ised-isde.canada.ca/cbr-rec/`): a
  public JSON API behind the search page
  (`/cbr/srch/api/v3/search?fq=keyword:{...}`) answers without a key and
  finds businesses by name or BN across federal and provincial registries
  (a search for 847871746 returns Shopify Inc., BN `847871746RC0001`,
  with its Alberta, Ontario and Quebec extra-provincial records). Its
  terms, shown before first use and in the FAQ, say "We don't allow the
  use of automated tools to collect data" and "You are not allowed to use
  automated tools to copy, search or scrape data". Not built.
- **ISED API Store** (`api.ised-isde.canada.ca`): the Federal Corporation
  API (`/v1/corporations/{corporation_bn9}.json`, `/v2/corporations/
  {number}/directors`) needs a `user-key` header from a plan that
  requires login (Public Plan, 60 hits per minute). The unauthenticated
  legacy endpoint the corporations submodule already uses covers the same
  lookup.

Confirmed live: `ised_corporations_get_corporation("4261607")` and
`("847871746")` both return Shopify Inc. with business number 847871746.
This covers federal corporations only; provincial corporations, sole
proprietorships and partnerships have no public BN lookup that permits
automated use.

## StatCan terms: SDMX, CORD, NDM

**Status:** Reference note.

Also clarified per a direct question ("SDMX, CORD, NDM") what three
recurring terms actually refer to, since all three appear throughout this
project's StatCan work without ever being named directly: SDMX (Statistical
Data and Metadata eXchange) is the ISO standard protocol already fully
covered by both `modules/statcan/sdmx` (generic tables, XML) and
`modules/statcan/census_profile` (2021 census, JSON) -- no separate coverage
needed. CODR (Common Output Data Repository, confirmed via the DGUID
reference document's own text) is StatCan's internal name for the data
warehouse behind ordinary tables -- WDS/SDMX are already the public
interface to it, not a separate API. "NDM" is the CSS/module namespace
(`ndm-results`, `ndm-item`, `block-ndm-plugins`, `ndm-surveys-az`) seen
across every Reference/Analysis/Data/surveys page built against this pass.

Investigated further per a follow-up request ("NDM, investigate more"):
StatCan's own public consultation pages from 2013-2014 use the URL slug
pattern `ndm-nmd-*` (French `nmd-ndm-*`), explicitly titled "New
Dissemination Model" (e.g.
`statcan.gc.ca/en/consultation/2013/ndm-nmd-nt-eng` "New Dissemination Model
– Navigation and Tables"), and the methodology publication "Statistics:
Power from Data!" (catalogue 11-634-X, chapter 4.1, "Disseminating data
through the website") independently corroborates this in prose, describing a
2012-2015 initiative to build "a new, single, mandatory output database ...
that provides a common and consistent interface for all data products" and
to modernize website navigation, taxonomy, and table structure -- exactly
the surface (catalogue/navigation pages, not the data warehouse itself)
where the `ndm-*` CSS classes appear.

This is a credible, StatCan-sourced expansion (New Dissemination Model) for
the namespace, though not a direct confirmation that today's Drupal 10
classes are literally named after that specific 2012-era project rather than
reusing its name by convention. A separate, weaker usage exists in
third-party packages (`cansim`, `statcanR`), which informally gloss "NDM" as
"New Data Model" when referring to the post-2018 CANSIM-replacement
table-numbering scheme (e.g.

`17-10-0016-01`) -- a StatCan-unconfirmed community inference about the
table-ID system, distinct from the website CSS namespace, and not conflated
with it here. Investigated a fifth time per a direct question ("catalogues,
PDFs, articles, documentation, all that?"): confirmed every
Reference/Analysis search result's catalogue number resolves to a real,
plain (no session-cookie quirk needed) detail page at
`n1/en/catalogue/{number}` listing that document's actual downloadable files
-- HTML and PDF, each a direct link, confirmed live.

Added `statcan_reference_get_document_formats` to the same module. One real
quirk found and handled: a series-level catalogue number's page (e.g.
"16-511-X") has no formats of its own -- it instead lists that series'
editions, each with its own catalogue number -- and the two page shapes are
structurally identical (same link+date row layout), distinguished only by
the table's own header text ("Format" vs "Titles"/"Titres"); an earlier
version of this parser that assumed every such table was a formats table
silently mislabelled 8 edition titles as "formats" for "16-511-X" before
this was caught via the live smoke test and fixed.

A second quirk: catalogue-number normalization is itself inconsistent --
"16-511-X" resolves with its dashes intact, but "46-28-0001202600100004"
only resolves with dashes/spaces stripped (confirmed live, both directions)
-- so the tool tries the number exactly as given first, then stripped,
before raising NotFound. Investigated a sixth time per a direct request to
check for PUMF (Public Use Microdata Files) access. Confirmed live that PUMF
data files themselves are directly downloadable with no authentication at
all: a real Census PUMF ZIP
(`n1/pub/98m0001x/2023001/cen21_ind_98m0001x_part_rec21.zip`, ~173 MB)
answers HTTP 200 with `Content-Type: application/zip` on a bare
unauthenticated request.

The open question was discoverability, not access. Reference resources only
indexes PUMF *user-guide* documentation (category "Surveys and statistical
programs – Documentation"), not the PUMF products themselves; the actual
product listings (category "Public use microdata") turned out to live in a
third catalogue on the same Drupal engine, "Data" (`n1/en/type/data`, French
`n1/fr/type/donnees`, both confirmed live, 13,342+ items) -- identical
structure and quirks to Reference/Analysis, so `CATALOGUE_CONFIG` was
extended with a third entry and a `statcan_reference_search_data` tool added
at effectively zero new parsing code, the same generalization pattern used
for Analysis.

Confirmed live: searching "Public Use Microdata Files" there returns 144
results, including real PUMF catalogue numbers (71M0001X for the Labour
Force Survey, 98M0001X for the Census) alongside ordinary table PIDs already
reachable via WDS/SDMX. A PUMF's own catalogue-number page (via the existing
`get_document_formats`) resolves one HTML link, which itself leads one hop
further to a bespoke, per-product static page (e.g.
`n1/pub/98m0001x/index-eng.htm`, listing every Census PUMF edition from
1991-2021) that is a genuinely different page shape from the Drupal engine
-- not parsed generically here, left as a link for the caller to follow, the
same design choice already used for the editions case.

Investigated a seventh time with a final "leave nothing out" exhaustiveness
pass: re-checked StatCan's GitHub org (205 repos, internal platform tooling,
nothing exposing a new public API), Trade Data Online (confirmed an ISED
product built on StatCan source data, not StatCan's own; StatCan's own
equivalent, Canadian International Merchandise Trade, has no live API
either), the Postal Code Conversion File (confirmed licensed/restricted, no
free programmatic access), My StatCan (confirmed a pure email-subscription
layer over The Daily, no separate API), the Business Register (confirmed
confidential under the Statistics Act, aggregate-only), and Research Data
Centres/Real Time Remote Access (confirmed security-screened microdata-lab
access, no API) -- all correctly out of scope, nothing new.

One genuine new surface was found: `geo.statcan.gc.ca/geo_wa/rest/services`,
a live Esri ArcGIS REST (Map/Feature Service) census-geography API -- the
first genuinely queryable (attribute- and spatially-filterable) StatCan
geography service in this codebase, distinct from every static bulk
boundary-file download already covered. Confirmed live: top-level folders
are years 2019-2025 (nothing older is served here); a census year (2021
confirmed) publishes a full suite of ~10 services (Cartographic/Digital
boundary files, Agricultural/Population ecumene boundary files, Road Network
File, each in English and French), each service one MapServer with one layer
per geography level (15 layers confirmed for 2021's Cartographic boundary
files: PR/CD/CSD/CMA/ER/FED/CCS/PC/DPL/ADA/CT/DA/DB/FSA/CAR); an intercensal
year publishes a much smaller set (CSD-level updates and the Road Network
File only, confirmed for 2019-2020, 2022-2025) -- this genuinely varies year
to year and is not hardcoded.

New module `modules/statcan/geo/` (3 tools: list_services, get_layer_detail,
query_layer) and a new shared adaptor `shared/arcgis.py` (this is the first
ArcGIS REST-platform source in this codebase; `shared/wfs.py` covers OGC WFS
2.0 instead, a different protocol used by NRCan's NBAC). Two real quirks
handled, both confirmed live:

1. every error -- an unknown year/service/layer, a malformed `where` clause
   -- comes back as HTTP 200 with a JSON `{"error": {"code", "message"}}`
   body, not a non-2xx status, so `shared/arcgis.py` inspects the decoded
   body on every call rather than relying on `raise_for_status()`;
2. this specific host is intermittently unreliable at the node level --
   roughly one in three to five otherwise-identical requests to the exact
   same URL returns a genuine transient HTTP 500 ("Application Error" or
   "This web adaptor is not configured with an ArcGIS Enterprise
   component"), reproduced repeatedly by simply retrying the same URL
   seconds later, consistent with a load-balanced backend where some nodes
   are unhealthy -- `shared/http.py`'s existing 3-attempt
   exponential-backoff retry (already used by every module) is sufficient
   mitigation and no second retry layer was added.

`query_layer` reprojects geometry from the service's native EPSG:3347
(Statistics Canada Lambert) to WGS84 lat/lon (EPSG:4326) by default when
geometry is requested (off by default -- polygon boundaries can be large),
and surfaces each layer's own `maxRecordCount` cap (6000 confirmed for
2021's Cartographic boundary layers) via an `exceeded_transfer_limit` flag
so a caller knows to page with `result_offset` rather than assuming a query
returned everything.

Investigated an eighth and final time per an explicit "last round" request,
closing the exhaustive multi-pass StatCan audit. Checked and confirmed
correctly out of scope: GeoSearch's National Address Register API is dead
(StatCan's own developers page states the GC API Store it depended on
"closed permanently at 12:00 EDT on September 29th, 2023," leaving NAR as a
static per-province PUMF CSV, catalogue 46-26-0002, not a live
address-to-DGUID lookup); StatCan's website chatbot is an in-house 2026
Census FAQ tool with no data API; legacy CANSIM table/vector IDs are already
fully covered by WDS's own `cansimId` field on cube metadata (the static
concordance CSV at `statcan.gc.ca/en/developers/concordance` is a one-time
June 2018 snapshot of the same mapping, not a new capability); a final
developers-hub and Departmental Plan sweep surfaced nothing not already
shipped.

One genuine new surface was found and shipped: StatCan's own SDG Data Hub
(`www144.statcan.gc.ca/sdg-odd/`) links to two separate "Open SDG" platform
sites -- the Canadian Indicator Framework (86 indicators) and the Global
Indicator Framework (251 indicators, Canada's reporting against the UN's own
indicator set) -- each a static site hosted on GitHub Pages, not a
StatCan-run API host. Confirmed live that both sites embed their real data
API base URL directly in their own page JavaScript
(`opensdg.remoteDataBaseUrl`) rather than publishing it as documentation,
resolving to a shared third GitHub Pages host
(`sdg-data-canada-odd-donnees.github.io`) under two different repo-path
prefixes; a discovery index at `{base}/{lang}/meta/all.json` lists every
indicator's metadata, `{base}/{lang}/meta/{code}.json` and
`{base}/{lang}/data/{code}.json` resolve one indicator's metadata and
observations respectively, all free and unauthenticated.

New module `modules/statcan/sdg/` (3 tools: search_indicators,
get_indicator_metadata, get_indicator_data). One real quirk handled: the two
frameworks use genuinely different metadata field names for the same
concepts, confirmed live -- the Canadian framework's
`sdg_goal`/`national_indicator_description`/`published` versus the Global
framework's `SDG_GOAL`/`STAT_CONC_DEF` with no `published` field at all --
normalized to the fields both frameworks share (`goal_number`,
`target_number`, `indicator_name`, `reporting_status`) plus a description
that tries the Canadian field name first, then the Global one.

Errors here are standard HTTP 404s (a plain static-file host), unlike every
other quirky embedded-error StatCan API in this module. With this addition,
StatCan's public programmatic surface is considered exhaustively covered by
this project. Investigated a ninth time, specifically to check whether other
StatCan thematic "hub" microsites follow the same pattern the SDG Data Hub
turned out to (a presentation layer over a genuinely separate,
freely-accessible backing data API): checked the Quality of Life
Hub/Framework, the Gender, Diversity and Inclusion Statistics Hub, the CPI
Inflation/Personal Inflation Calculator, and several housing dashboards
(Census Program Data Viewer, Rural Canada Housing Profiles, New Housing
Price Index dashboard).

All of these embed either a Power BI report (`dv-vd.cloud.statcan.ca`,
requiring a session-scoped Azure AD token issued server-side, not something
an external client can legitimately call) or an R Shiny application
(`dv-vd.shinyapps.io`, a stateful websocket-driven reactive session,
confirmed live via its shiny-server-client/sockjs assets) -- StatCan's
standard internal presentation layer over WDS-sourced tables (the Inflation
Calculator's math almost certainly runs against CPI table 18-10-0004-01,
already covered), not a new data-access route.

Unlike the SDG hub's Open SDG GitHub Pages platform, none of these expose a
discoverable public REST/JSON surface -- confirmed no new capability. |

## Payments Canada

Checked 2026-09-29 and not built. The organisation lives at payments.ca;
paymentscanada.ca is a parked domain listed for sale. Its statistics are one
HTML table of ACSS annual volumes and values by payment item (2021-2025,
$000) and one PDF per year for Lynx. No API, CSV, XLSX or JSON exists in the
sitemap (2,231 URLs) or on the pages. The Terms of Use (payments.ca/legal)
section 2.4(i) do not permit automated access, and
section 3.2 permits reproduction only unmodified, attributed and
non-commercial, so no module was built. Bank of Canada Valet and Statistics
Canada payment tables are the machine-readable alternatives.

## CWFIS (NRCan Canadian Wildland Fire Information System)

Shipped 2026-09-29 as `modules/cwfis/` (8 tools). The GeoServer behind
`nrcan_nbac` also serves the hotspot layer (18.5 million rows since 1994,
including US and Mexican detections, so `canada_only` defaults to true),
daily fire-weather stations with the Fire Weather Index system, SCRIBE
station forecasts, the national fire danger grid and the National Fire
Database. Quirks confirmed live: spatial CQL matches only when the CRS is
named (`BBOX(geom,x1,y1,x2,y2,'EPSG:4326')`); `DWITHIN` returned stations
hundreds of kilometres away, so radius search is a bbox plus a haversine
filter; the station layer has no primary key, so a paged query needs an
explicit `sortBy`; a descending sort on `frp` puts NULLs first; station
province codes are legacy (NF, SA) and names are space-padded; the NFDB
layer is titled 1970-2024 but runs 1980-2023; fire danger grid code 4 is
inferred as Extreme. The archive needs a date range, since an open side
would scan up to 18.5 million rows. Situation reports come from
`api.cwfif.nrcan.gc.ca/situationreports` (`limit` capped at 100, the `type`
filter ignored, nothing before 1998); their numeric totals exist for
1998-2023 only, and from 2024 the figures appear only in the narrative. No
licence statement was found in the WFS, the API or the site bundle.

## IESO electricity (Ontario)

Shipped 2026-09-29 as `modules/electricity/`. IESO's public reports
(`reports-public.ieso.ca/public`) are keyless static CSV and XML folders;
the terms grant a limited licence to reproduce content with the IESO
copyright notice. Hourly demand is one CSV per year since 2002 and
generation by fuel one XML per year since 2015; both lag the clock by about
a day. HOEP ended on 2025-05-01 with the market renewal (its folder is
empty), so prices come from the Ontario Zonal Price reports: day-ahead
files (tomorrow's appears about 12:30 EST) and 12 five-minute real-time
intervals per delivery hour. Dated files are kept about three months. All
hours are hour-ending in EST year-round, so daylight-saving days still
have 24 rows. Fuel rows carry a negative count of unavailable points, 9
fuel-hours lack a value, and a `CONTROL ACTIONS` pseudo-fuel is excluded
from shares. The undated adequacy file is the furthest-out day (34 days
ahead), not today. Other provinces, checked 2026-09-29: AESO's API needs a
key and its site terms are non-commercial only (added 2026-11-08 from the
keyless ETS reports, see below); Hydro-Québec is keyless
but CC BY-NC 4.0; BC Hydro answers 403 to automated clients; NB Power
gives no reuse permission; SaskPower and Nova Scotia Power expose no
machine-readable feed.

### AESO Alberta (added 2026-11-08)

Four `electricity_alberta_*` tools over the AESO's public Energy Trading
System reports on ets.aeso.ca (plain HTTP; HTTPS fails the handshake), not
the keyed api.aeso.ca. Terms (www.aeso.ca/legal/, which the ETS legal notice
links to): material "may be used and copied for non-commercial, personal or
educational purposes, provided that the material is not modified and that
copyright notices are not deleted"; any other use needs written permission.
Nothing in the terms on automated retrieval, and neither host has a
robots.txt (HTTP 404). Added because MapleStats is non-commercial; values
are passed through unmodified and every result carries the terms,
`commercial_use: not_allowed` and a notice. Quirks found live: the hourly
pool price servlet's `endDate` is exclusive (the daily one's is inclusive);
range errors come back as HTTP 200 HTML "Validation Error" pages (721 days
for hourly CSV, 31 days for daily); unsettled hours are `"-"` rows; the
autumn repeated hour is `"02*"`; hourly data start 1999-01-01. The Pool
Monthly Summary is one HTML page per month (`PMS_MM01YYYY.html`, 404 until
prepared) in two layouts: a "Monthly Statistics" table from about 2009 and
a daily table with a "Monthly Value" row before that (with a weighted
average column from about 2008). The Current Supply Demand page nests
tables inside rows; its CSV variant drops the names of the non-gas asset
sections, so the HTML is read. AIL equalled total net generation minus net
actual interchange on every read, so a positive interchange is an export.

### Hydro-Québec (added 2026-09-29)

Three `electricity_quebec_*` tools over Hydro-Québec's Opendatasoft open
data (Explore API v2.1, no key). All datasets are CC BY-NC 4.0 (non-commercial use only), and each response
repeats the notice.
Timestamps are UTC instants. Recent demand is 192 fifteen-minute rows from
local midnight of the previous day, with unreached slots as null rows;
recent generation and trade are 48 hourly rows whose future hours are zero
placeholders, so the client cuts off at the current time and filters nulls.
Archives are not kept current: hourly demand 2019-01-01 to 2025-01-01,
generation to 2026-01-01. `/records` caps `limit` at 100 and
`offset + limit` at 10,000, so rows come from `/exports/json` and
`/records?limit=0` supplies `total_count`. Negative per-market trade values
are net imports, and Ontario's unknown import source is spelled
`importations_sources_ontario_unknow` upstream.

## Federal election results (Elections Canada)

**Status:** Shipped 2026-09-29 as `modules/elections_results/` (2 tools).

The federal CKAN catalogue holds official voting results only for the 42nd to
44th general elections, and none for the 45th (April 28, 2025). elections.ca
publishes the same official results as numbered CSV tables for the 38th to
45th, found by reading each election's "Summary Tables" page
(`content.aspx?section=res&dir=rep/off/<n>gedata&document=summary`). The folder
differs by election (`/res/rep/off/ovrGE45/62/`, `ovr2021app/53/`, `ovr2019app/51/`,
`ovr2015app/41/`, `/scripts/OVR2011/34/`, `OVR2008/31/data/`, `OVR2006/25/`,
`OVR2004/23/data/`) and the 38th names files `table12.csv` rather than
`table_tableau12.csv`; table numbers are the same in all eight (3 turnout, 7
seats, 8 and 9 votes and share by party, 11 riding results, 12 every candidate,
13 returning officers). Files are UTF-8 with a BOM, except the 2004 and 2008
files in Windows-1252.

Checks: every table answered for all eight elections, and the rows of table 12
carrying a majority (the winner) reconcile with the seat count: 308 for the
38th to 41st, 338 for the 42nd to 44th, 343 for the 45th. The 45th's page also
links per-riding poll-by-poll files (`pollresults_resultatsbureau<riding>.csv`,
zips per province); they are not wrapped. Not built: the 36th and 37th general
elections (no data files found), earlier history and by-elections. ParlInfo at
the Library of Parliament (`lop.parl.ca`, history since 1867) answers HTTP 403
with a Cloudflare challenge, and no open.canada.ca dataset holds that history
(searches for historical federal election results returned nothing).

### Older federal results (1867 to 2015)

Searched 2026-09-30 for anything before the 38th general election. Elections
Canada has no data files for the 36th and 37th (their pages hold candidate
lists and expense limits), by-elections are web pages, ParlInfo answers HTTP
403 with a Cloudflare challenge, and open.canada.ca has no historical
dataset. What exists is a research data set on Scholars Portal Dataverse
(Borealis): Stanley L. Winer and J. Stephen Ferris (with Haizhen Mou, Derek
E. H. Olmstead and Jérôme Archambault), "Data Set on Federal Elections, With
Superconstituencies, Canada 1867 - 2015, Elections 1 - 42",
https://doi.org/10.5683/SP2/1N4Y1G, CC0 1.0, one 3.3 MB workbook (file id
86556; the download answers 303 to a signed storage URL). Its sheet "Canada
1867-2015 (raw data)" has 10,585 constituency-election rows with electors,
rejected and cast ballots, candidates, seats, an acclamation flag and up to
13 party and vote pairs (largest first); "Party Names and History" decodes
125 party mnemonics (eight small ones are unmapped). Party totals only: no
candidate names. The authors corrected vote counts where the parliamentary
site's figures disagreed with the Chief Electoral Officer's reports. Checks:
the party with the most votes in each riding reproduces the known seats of the
42nd (Lib 184, C 99, NDP 44, BQ 10), 41st (C 166, NDP 103, Lib 34, BQ 4) and
38th (Lib 135, C 99, BQ 54, NDP 19) general elections. Multi-member ridings
(seats 2) and acclamations are flagged, so the leading party is not a recorded
winner. A second Borealis set, "Federal Elections in Ontario (1867-1911)",
was not needed.

## House of Commons open data (ourcommons.ca)

**Status:** Shipped 2026-09-30 as `modules/ourcommons/` (4 tools).

Looking for what the Library of Parliament publishes: ParlInfo
(`lop.parl.ca`) answers HTTP 403 with a Cloudflare challenge, but the House
of Commons' own open data page (`www.ourcommons.ca/en/open-data`) lists XML
feeds. Confirmed live:
`/members/{en,fr}/search/xml` (337 sitting members with person id, riding,
province, party, mandate start), `/members/{en,fr}/{person id}/roles/xml`
(the bare person id works in place of "first-last(id)"; seats, caucus,
parliamentary positions, committees, 74 parliamentary associations for one
member, and the election candidate roles with results; former members work,
e.g. person 9 with 1997 and 2000 elections), `/members/{lang}/party-standings/xml`
(343 seats, 6 shown as Vacant), `/members/{lang}/ministries/xml` (38
ministers in order of precedence). The constituencies feed
(`/members/en/constituencies/xml`) is not wrapped: it repeats what the member
list gives. A bad person id answers 302 to an error page.

Not built: House votes, debates and committee evidence; and LEGISinfo's
bills JSON. Person ids are the House's own.

### Members' expenditure reports (added 2026-11-07)

The open-data page still documents
`PublicDisclosure/MemberExpenditures.aspx?Id=<dynamic document id>&...&FormatType=XML`,
which answers 404 with any id. The reports moved to proactive disclosure:
`www.ourcommons.ca/ProactiveDisclosure/en/members` (French:
`www.noscommunes.ca/ProactiveDisclosure/fr/deputes`), which lists 24 quarterly
reports, fiscal 2020-2021 Q2 to 2026-2027 Q1, as `/members/{fiscal year}/{quarter}?summaryId=<id>`
(fiscal year 2027 is 2026-2027; Q1 is April to June). Older reports are on a
separate "previous reports" page and are not read. robots.txt does not exclude
these paths.

- A quarter page answers without the summaryId. It carries a different id, the
  report id, in its CSV link `/members/<report id>/csv`: the summary, one row
  per member (Name, Constituency, Caucus, Salaries, Travel, Hospitality,
  Contracts; UTF-8 with BOM; "Aboultaif,  Ziad" with two spaces). Q1 2026-2027
  has 370 rows, $43,897,602.58 in all.
- Each member row links `/{travel,hospitality,contract}/{fy}/{q}/<member id>`.
  Member ids change from one report to the next and are the same in both
  languages; the itemized CSV is `/{kind}/<report id>/<member id>/csv` (French
  `voyage`, `accueil`, `contrat`), a title line, a header, then the lines.
  French columns are in the same order.
- A member with nothing in a category has no link for it; a member with
  nothing at all has no member id.
- Itemized lines add up to the summary: Aboultaif (Q1 2026-2027) travel
  62,251.81 over 29 lines, hospitality 349.43, contracts 14,503.00 over 38 lines;
  the same for Q4 2025-2026 in French (26,572.52, 967.09, 12,209.98) and for the
  quarter's top spender (Deschênes) in both languages. Travel lines can start
  before the quarter (late claims) and can be negative (corrections).
  Hospitality events paid to several suppliers have a line per supplier, each
  repeating the event total.
- An unknown quarter or member id answers 302 to the error page.
- Terms: the House of Commons notice used for the other feeds (reproduction
  allowed if accurate and not presented as official; not for commercial use).

Not built: the House Officers' Expenditures Report (quarterly CSVs at
`/Content/Disclosure/HouseOfficers/HOER-<from>-<to>-Q<n>-e.csv`, linked from the
Board of Internal Economy page) and House Administration disclosures.

## StatCan merchandise trade by commodity (CIMT)

**Status:** Shipped 2026-10-02 as `modules/statcan/cimt/` (7 `cimt_*` tools).

WDS has no commodity-level trade: table 12-10-0011-01 stops at principal
trading partners and sections. The Canadian International Merchandise Trade
web application (`www150.statcan.gc.ca/n1/pub/71-607-x/2021004/exp-eng.htm`
for exports, `imp-eng.htm` for imports) draws on a JSON REST service that is
not documented anywhere. Its methods were read from the page's JavaScript
(`js/cimt4.min.js`) and each was then called live: `getPeriods`,
`getReport`, `getTopPartners`, `getTopCommodities`, `getProvinces`,
`getChapterChart`, `getCommodityChart` and `getCommodity` (not wrapped: it
returns every province and partner for one commodity and month, about 5 KB
per call, without names). Code lists are static JavaScript files next to the
page: `countriesF.js` (279 entries, some repeated, with the months each was
used), `states_codr.js` (US states), `provinces.js`, `uom.js`, `chaptersF.js`,
`hs4F.js`, `hs6F_X.js` (exports) and `hs6F.js` (imports), `hs8F.js` and
`hs10F.js` (16 MB). Terms: StatCan Open Licence; the rate limit is 0.5 requests per second. The
pages carry no terms against automated use.

Path parameters, confirmed live: `getReport/(origin)/country/state/hs/hs6flag/
maxRows/tradeType/annualize/from/to`. `origin` is a parenthesised province
list, `(1)` is Canada. Country 1000 is all countries, 9 the United States;
state 100 is "no state split". `tradeType` 0 is exports, 1 imports. Rows are
`{T period, H code, C country, S state, P province, Q quantity, V value}`.
Other methods take a single month, province, country, state and an optional
2-digit chapter, and return the top 15 partners, about 25 commodities, or
every province.

Quirks, each handled in the client:

- Without a `Referer` from the 71-607-x pages every method answers HTTP 404
  with an HTML error page (`Accept` alone or `X-Requested-With` alone does not help).
- Exports are published at 8 digits and imports at 10; `hs6flag=1`
  aggregates both to 6. A code matches by prefix only at the level the flag
  selects: `27090010` with `hs6flag=1` gives no rows, and `27090010` for
  imports gives none because import codes have 10 digits. A 1-digit,
  9-digit or non-numeric code answers 406, as does an unknown trade type.
- A month after the latest answers 500; an inverted range answers 200 with
  no rows; an unmatched filter answers 200 with `{"count": 0}`.
- `maxRows` cuts silently: `count` is the full number of rows and `trade`
  holds the first rows in no order. The client reports `truncated`.
- `(1,35)` returns Canada only; `(35,24)` returns one row per province.
- Exports include re-exports. In the chart methods the flag `E` splits them:
  exports 1 domestic value, 2 re-export value, 3 domestic quantity, 4
  re-export quantity (inferred, the application never uses it); imports 1
  value, 2 quantity. The report adds domestic and re-export value together
  (HS 710812, 2026-07: 6,621,013,002 + 203,533 = 6,621,216,535).
- `countriesF.js` repeats an id (Virgin Islands) and has no plain "United
  States" (it is "United States of America"); `provinces.js` writes French
  names with en dashes; `uom.js` repeats `CCI`; the files start with a
  byte-order mark and have trailing commas, so they are parsed with a regex
  rather than as JSON. Goods without a quantity unit carry the unit `BLANK`.
- Exports are attributed to the province of origin, imports to the province
  of clearance, which StatCan says overstates provinces with ports and
  warehouses.

Country names (2026-12-25): StatCan's Cloudflare check has refused scripts
`countriesF.js` since 2026-11-17, so `country_names.py` stores names for when
it does. They were matched, not copied: `getReport/(1)/0/100/0/1/400000/...`
(country 0 splits by partner) gives every commodity and partner for a year,
and the four totals of each code (exports and imports, 2023 and 2024) were
compared with table 12-10-0171-01's bilingual partners. All 225 codes with
trade matched one partner each, to the table's rounding, with none matched
twice.

Reconciliation (live, 2026-10-02): the 4,476 HS6 export rows for 2026-07
sum to 73,175,629,507 dollars, the same as the all-partner total of
`getTopPartners` and as WDS table 12-10-0011-01 (customs basis, unadjusted,
all countries, 73,175.6 million). Imports: `getTopPartners` 71,965,730,064,
WDS 71,965.7 million. The 2025 calendar-year crude oil exports to the United
States (HS 270900) are 126,777,839,232 dollars both as the sum of twelve
monthly rows and as the annualized row. Alberta's crude to the US in 2026-07
(11,314,036,747) is the same in `getReport` and `getTopCommodities`.

Not built: HS10 export detail does not exist (exports stop at 8 digits);
the all-commodity import month has more than 5,000 HS6 rows (the cap truncated it), past the tool's
5,000-row cap, so full-month import totals come from `cimt_get_top_partners`.

## StatCan extra SDMX spaces (CCEI and stcshared)

**Status:** Shipped 2026-10-02 (`modules/statcan/sdmx_spaces/`, tools
`sdmx_space_*`).

Checked live 2026-10-02. StatCan runs two more .Stat Suite spaces beside the
table service behind `sdmx_get_data`: `https://api.statcan.gc.ca/ccei-ccie/sdmx/rest`
(245 flows: 119 StatCan table mirrors under agency STC, 114 under CA1.CCEI, 8
ECCC and NRCan flows under CCEI, 4 others) and
`https://api.statcan.gc.ca/stcshared-partagestc/sdmx/rest` (238 flows: CITH 98,
QOL 60, PCEIP 44, MEA 18, RURAL 13, QOL.ECCC 3, QOL.ISC 1, CA1 1). Keyless.
Every one of the 483 flows has a `NonProductionDataflow` annotation, so
responses say the flows may change or disappear.

- Formats: structures only as SDMX-JSON 1.0 (the v2 structure types answer 406);
  data as SDMX-CSV 2.0 (SDMX-JSON 2.0 also works). `references=all` gives the
  flow, DSD, codelists, concepts and constraints in one document.
- Quirks handled: a key with more segments than dimensions is accepted and the
  extras ignored (HTTP 200), so the count is checked; `lastNObservations`
  returns newest first and can be combined with period filters (unlike the main
  service); the data URL needs an explicit version (`latest` answers 400) so it is
  resolved from the structure; `Accept-Language: fr` turns the CSV into
  semicolon text; a key matching nothing is 404 `NoRecordsFound`, a bad period 422;
  `all` is 32 MB and 6 s on the 451,360-observation inventory flow, and `all`
  with `lastNObservations=1` timed out at 100 s, so wildcard-only keys are
  refused for flows over 20,000 observations. A flow can carry an `Allowed`
  constraint on one dimension and the `Actual` availability constraint
  (`CR_A_<flow>`, all dimensions, observation count, period range); only the
  latter says which codes have data. DF_RURAL_12100138, 12100139 and 14100453
  have a structure but no mapping set, so their data answers 404.
- Search (`sdmx-sfs.statcan.gc.ca/api/search?tenant=...`, POST JSON): tenants
  `statcan-ccei-public` (122 of 245 flows), `statcan-stcshared-rural-public`,
  `-cith-public` and `-pceip-public`; QOL and MEA flows are in no tenant, so
  `sdmx_space_list_flows` (the REST list) covers them. Facet filtering is a
  `facets` object of facet name to raw values; `filters`, `constraints` and `fq`
  are silently ignored. A response is 0.7 to 1.6 MB whatever `rows` is.
- Content confirmed: `GHG_IPCC_TABLE` 2.0 (451,360 observations, 1990-2024, key
  FREQ.REF_AREA.IPCC_CATEGORY.GHG_ECCC; Alberta total CO2EQ 2024 =
  260,143.6 kt); `GHG_IPCC_PROJ_TABLE` (scenarios NIR 2025, 2025 With Measures,
  2025 With Additional Measures); air pollutants, black carbon, `DF_NRCAN_EE`;
  `DF_WATER_ADVISORY` (ISC): 31 in 2023, 29 in 2024, 37 in 2025.
- Walk of every flow (all 483 structures parsed; data for 476 of 483 (a series per flow, 33 found only after widening the first dimension); no data mapping for 3 RURAL flows; DF_EDUC_37100302 holds no data; the two DF_36100478 mirrors time out on a wide key).
- Licence: no licence text in any dataflow annotation, description or structure.
  The explorers' copyright link goes to StatCan's terms and conditions (the
  footer licence text concerns the explorer's source code). The Open Licence says
  third parties keep their rights in the Information. The ECCC, NRCan and ISC
  source datasets are listed on open.canada.ca under the Open Government
  Licence - Canada (checked by search for the inventory, projections, air
  pollutant, black carbon, energy use and drinking water advisory datasets); a
  per-flow licence is not published by the service. Responses carry the StatCan
  Open Licence, plus a caveat for CCEI-agency and ECCC/ISC flows.

## First Nations long-term drinking water advisories (ISC / CESI)

**Status:** Not built as a module (investigated 2026-10-10).

The CESI dataset `57b86ac5-e127-41bc-94b8-14b2d89aed0b` is published by
Environment and Climate Change Canada, not Indigenous Services Canada, and is
a frozen snapshot: a 1.1 kB CSV (not DataStore-active) tracking the 78
advisories "as of April 2016" for the 2016-2019 strategy, last modified
2019-08-28, with English and French CSV files on canada.ca and HTML method
pages. It is a handful of rows, so `ckan_get_dataset` and `ckan_read_resource`
already cover it. A package search for drinking water advisories found no
current ISC advisory dataset on open.canada.ca; the live ISC figures are on
sac-isc.gc.ca web pages (not probed further), and the "Boil water advisories"
ECCC dataset (`eeaf1efa-d124-4ddc-b1fc-66ae8fd52482`, 2025-02-26) and the
Statistics Canada infrastructure tables are ordinary CKAN and WDS content.

## House of Commons votes and LEGISinfo bills

**Status:** Not built; blocked from this machine (probed 2026-10-10).

`ourcommons.ca/members/en/votes/xml`, `parl.ca/legisinfo/en/bills/json?parlsession=45-1`
(and the XML and single-bill variants) all answer HTTP 403 from a Microsoft
Azure Application Gateway page, with the project's shared client over HTTP/2
and HTTP/1.1, with and without a browser User-Agent, and with curl. The
`ourcommons` module's own existing feeds (`members/en/search/xml`) and the
open-data page return the same 403 from here, so it is the host (or this
network's address) that is blocked, not the votes path. No recorded fixture
exists in the repository, and the field names were not verified, so no code was
written. Retry from another network before building.

## Public Accounts transfer payments by recipient

**Status:** Shipped 2027-01-01 (`modules/public_accounts/`, 2 tools).

Package `69bdc3eb-e919-4854-bc52-a435a3e19092` on open.canada.ca (Public Services and
Procurement Canada, Open Government Licence - Canada): one CSV a fiscal year from 2002-2003
to 2025-2026 on donnees-data.tpsgc-pwgsc.gc.ca. All 43 files were read that day.

- The year in a file name is the one the fiscal year ends in.
- From 2009-2010 on, each program has a row without a recipient holding its total in one
  column, and recipient rows hold payments in another. Adding every row of both counts the
  money twice, so the module keeps them apart: payments in one tool, program totals in the
  other.
- Payments under $100,000 are one line per program ("Payments under $100,000 (382)").
- City, province and country are columns from 2018-2019; before, the place is in the name.
- CanadaBuys copies on the same host stay excluded.

These are payments made in a year; `disclosure_search_grants` has the value of agreements.

## StatCan Inter-corporate Ownership (61-517-X)

**Status:** Shipped 2027-01-01 (`modules/statcan/ownership/`, 2 tools).

One CSV a year (`/n1/pub/61-517-x/2026001/ICOCD_ICOE.CSV`, 34 MB, 57,734 rows, 49,668
corporations, released 2026-06-16; Statistics Canada Open Licence). StatCan served the file
to a script on 2027-01-01 while it answered the publication's French page with HTTP 403.

- The file gives the top of each structure and a level, not the direct owner. The module takes
  the nearest row above with the level one lower. Investor rows (level 0) stand anywhere in a
  structure and are owners of its top. StatCan documents neither, so
  `scripts/smoke_test_statcan_ownership.py` checks both on the whole file.
- A row marked D belongs to a group that does not control the corporation, though its parent
  column still names that group. Such a row never gives the controlling parent.
- The edition is pinned. From July 2027 the results say that a newer one may exist.
