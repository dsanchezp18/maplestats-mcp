# Provincial sources

Findings moved from [`ROADMAP.md`](../ROADMAP.md) on 2026-09-25. Each section
records what was checked, against which live responses, and what the
module does about it. Dates are when a finding was confirmed; the
status in `ROADMAP.md` is the current one.

## Sequence 1: Socrata

Adaptor for Nova Scotia, New Brunswick.

Shipped 2026-09-18: `socrata_*` (`portal="ns"`)/`socrata_*` (`portal="nb"`),
verified live against `api.us.socrata.com`'s catalog API, the per-domain
Views API, and the SODA row-query API for both `data.novascotia.ca` and
`gnb.socrata.com`. The same adaptor unlocked Calgary, Edmonton, and Winnipeg
(all confirmed Socrata) once a municipal phase was scoped in — see the
Municipal section below; shipped 2026-09-19.

## Sequence 2: ArcGIS Hub / ArcGIS REST

Adaptor for Manitoba, Saskatchewan, Prince Edward Island.

Shipped 2026-09-18: `arcgis_hub_*` (`portal="mb"`)/`arcgis_hub_*`
(`portal="sk"`)/`arcgis_hub_*` (`portal="pe"`), verified live against all
three portals' Hub Search API v3
(`/api/search/v1/collections/dataset/items`), the classic ArcGIS REST
FeatureServer/MapServer query API, and the `/api/download/v1` export API.
Two real quirks only found by calling every function against all three
portals live (not caught by mocked tests alone): a catalogue item's
`properties.url` is sometimes the bare service root and sometimes already a
specific layer endpoint, and the default layer/table id to query is not
always 0 — Saskatchewan services can live on a government domain
(`gis.saskatchewan.ca`) rather than `*.arcgis.com`, and a PEI item's service
reported its one queryable table at id 2 with an empty `layers` list.

This adaptor also creates a path for many municipal and specialized
geographic portals (see the Municipal section below).

Shipped 2026-09-18: `arcgis_hub_*` (`portal="mb"`)/`arcgis_hub_*`
(`portal="sk"`)/`arcgis_hub_*` (`portal="pe"`), verified live against all
three portals' Hub Search API v3
(`/api/search/v1/collections/dataset/items`), the classic ArcGIS …

## British Columbia

**Status:** Shipped.

catalogue.data.gov.bc.ca, CKAN Action API: `ckan_*` (`portal="bc"`), 10
tools (search, dataset/org/resource/license detail, tags, groups, and --
added 2026-09-20 -- `ckan_datastore_search` for row-level queries against a
DataStore-active resource, mirroring the same addition to `ckan_federal`).
Confirmed live this unlocks BC's Foundation Skills Assessment district-level
results (DISTRICT_NAME, GRADE, FSA_SKILL_CODE, SCHOOL_YEAR, AVG_SCORE),
filterable directly rather than only downloadable as one bulk file per
school-year range.

English-only. BC Geographic Warehouse (WFS) is now also shipped, per a
direct 2026-09-22 request (prompted by a competitive-coverage check against
a third-party MCP server, `mcp-canada` from reyemtech): new module
`modules/bcgw/` (`bcgw_*`, 3 tools -- `get_active_wildfires`,
`get_mining_tenure`, and a generic `query_layer` for any BCGW layer by
type_name) confirmed live against `openmaps.gov.bc.ca/geo/pub/wfs`, a
GeoServer WFS 2.0 deployment (the `shared/wfs.py` adaptor built for NRCan's
NBAC applies unchanged, confirmed live -- no new adaptor needed).

A layer's type_name is discoverable from an existing `ckan_*`
(`portal="bc"`) package: a WFS/WMS-queryable dataset carries a resource
whose URL embeds the type_name right after `openmaps.gov.bc.ca/geo/pub/`.
Two real quirks found and fixed during live verification, not just assumed
from the NBAC precedent:

1. this GeoServer instance answers HTTP 400 ("Cannot do natural order
   without a primary key") whenever a request would genuinely page (more
   rows match than the requested count) with no explicit `sortBy` --
   reproduced live against the mining tenure layer (1,312 real Teck Highland
   Valley Copper claims) after the wildfire layer's own smaller result set
   masked the same bug -- fixed by defaulting `sortBy` to `OBJECTID` (BCGW's
   standard ArcSDE row identifier, confirmed present on every layer checked)
   unless a caller overrides it; the wildfire tool sorts by size, largest
   first, with OBJECTID as the tie-breaker;
2. `propertyName` narrows fields but not exactly to the requested list --
   this instance always adds back each layer's own identifying field(s)
   (e.g.

`FIRE_NUMBER`/`FIRE_YEAR`) plus the `sortBy` field on top of what was asked
for, confirmed live and harmless here since every parser reads named fields
and ignores the rest. `bcgw_get_active_wildfires` confirmed live against 2
real "Out of Control" BC fires burning as of 2026-09-22.

catalogue.data.gov.bc.ca, CKAN Action API: `ckan_*` (`portal="bc"`), 10
tools (search, dataset/org/resource/license detail, tags, groups, and --
added 2026-09-20 -- `ckan_datastore_search` for row-level queries against a
DataStore-active …

## Quebec

**Status:** Shipped.

donneesquebec.ca (API at `/recherche/api/3/action/`), CKAN Action API:
`ckan_*` (`portal="qc"`), 9 tools (added `ckan_datastore_search` 2026-09-20,
confirmed live against a real-time weather-station-observations resource).
French-only — `lang` is a documented no-op. Investigated 2026-09-22 per a
direct request to check MSSS (Ministère de la Santé et des Services sociaux)
health data specifically, prompted by the same `mcp-canada`
competitive-coverage check as the BC/Alberta rows above: both MSSS datasets
that check named (hourly ER wait times/stretcher occupancy, and
health-installation capacity/services by region) are confirmed live to be
ordinary DataStore-active CKAN resources under donneesquebec.ca, already
reachable via the existing `ckan_datastore_search` — no new module needed,
same pattern as CRA/OSFI/Elections Canada. "Fichier horaire des données de
la situation à l'urgence" (120 installations, confirmed live updated
2026-09-22 at 10:45, fields include `Nombre_de_civieres_occupees`,
`Nombre_de_patients_sur_civiere_plus_de_24_heures`/`_48_heures`) covers ER
stretcher occupancy and long-wait counts by hospital, genuinely hourly per
its own `Mise_a_jour` timestamp. "Répartition des capacités et des services
par installation" (87,479 rows, confirmed live, `rss_etablissement` for
health-region filtering and
`mct_capacite_service_installation`/`nom_installation` for
service/installation-type filtering) covers installation capacity and
authorized services -- a close but not identical match to the
CLSC/CHSGS/CHSLD/CHPSY typology a third-party tool description had claimed;
MSSS's own field uses a different service-type code scheme, confirmed live
rather than assumed to match.

## Alberta

**Status:** Shipped.

open.alberta.ca, CKAN Action API: `ckan_*` (`portal="ab"`), 8 tools (added
`ckan_datastore_search` 2026-09-20). Dataset, organization, resource,
license, and tag responses were verified against live responses; the portal
does not expose useful groups in the tested catalogue. **Alberta has no DataStore.** When `datastore_search` was added (2026-09-20),
every DataStore-active resource returned HTTP 500. Checked again on
2026-10-02: none of the 37,487 packages has `datastore_active` set, so the
resources are file-only and `ckan_datastore_search` cannot read them. The
tool still surfaces the portal's errors as `UpstreamError`.
A second, genuinely separate Alberta
platform is now also shipped, per the same 2026-09-22 competitive-coverage
request as the BC row above: the Alberta Energy Regulator's statistical
reports (`www.aer.ca`, not open.alberta.ca -- a different agency, different
platform).

New module `modules/aer/` (`aer_*`, 3 tools: `get_well_licences_daily`,
`get_well_licence_archive_link`, `get_production_volumes_link`) covers ST1
(well licences issued, daily report text plus monthly/yearly archive ZIP
links) and ST3 (monthly production-volume/price XLSX links for butane,
ethane, gas, NGL, oil, propane, sulphur, and oil prices). One real
correction made during this build, confirmed by reading AER's own live
"Statistical Reports" index across all 4 pages rather than trusting a
third-party claim: ST39 is "Alberta Mineable Oil Sands Plant Statistics,"
not pipeline statistics as commonly claimed elsewhere (including by the
`mcp-canada` server whose coverage prompted this row) -- the closest real
pipeline-related reports are ST96 (Pipeline Approval and Disposition Daily
List) and ST100 (Pipeline Construction Notification List), neither pursued
in this pass, so no pipeline-statistics tool was built rather than shipping
one against the wrong report.

Two more real quirks confirmed live:

1. ST1's daily `.TXT` files answer with an HTML page carrying a client-side
   `<meta http-equiv="refresh">` to `static.aer.ca`, not a real HTTP
   redirect -- `httpx` does not follow this even with
   `follow_redirects=True`, so the client goes straight to `static.aer.ca`;
   ST3's `.xlsx` files and ST1's `.zip` archives, by contrast, answer with a
   genuine HTTP 303 to the same host, confirmed live, so those are left to
   redirect-following;
2. the archive-ZIP URL path prefix genuinely changes at the 2023/2024
   boundary (`/prd/data/well-lic/` for 2024 onward, `/data/well-lic/` with
   no "prd" segment for 2023 and earlier), confirmed by reading the real
   links on AER's own archive page rather than guessed.

Content parsing stops at link-resolution for ST3's `.xlsx` files (confirmed
existence via HEAD, not parsed) -- this project has no pinned XLSX-parsing
dependency, matching `modules/cmhc/data_tables/`'s own precedent of not
adding one for a single module's convenience. A Tableau-hosted "Well Licence
List for all of Alberta" full-inventory CSV was investigated and not
pursued: it repeatedly failed to respond within 15-45 seconds across both a
browser fetch and a bare `curl`, confirmed live, consistent with an
on-demand-rendered Tableau export rather than a static file.

All three shipped tools confirmed live end-to-end 2026-09-22 (a real ST1
Tuesday report parsed to 2026-09-15, a real 2023 archive link resolving to
the pre-"prd" path, and a real ST3 Oil link with a live last-modified date).

Read 2027-01-01 (UTC): a year's monthly ZIPs are gone once its yearly ZIP is up (2025's was
posted on January 26, 2026, and 2024's on January 17, 2025), and a month can take weeks
(2026-10 came on November 30; 2026-11 was not there on December 31). When a ZIP is missing,
the archive tool reads the ST1 page and names the months posted.

### Alberta Wildfire live status

Shipped 2026-10-02 as `modules/ab_wildfire/` (7 tools), the provincial
counterpart of `cwfis` (national hotspots, FWI stations and situation
reports, which it does not duplicate). Alberta Wildfire's status map and
dashboard read from anonymous ArcGIS Online feature services owned by
`WMBappServices` (`services.arcgis.com/Eb8P5h4CJk8utIBz`, 63 items, no key).

**Licence.** The ArcGIS items carry only a no-warranty disclaimer, but the
open.alberta.ca dataset `alberta-wildfire-status-map` (licence id OGLA)
points at the same map under the Open Government Licence - Alberta: a
"worldwide, royalty-free, perpetual, non-exclusive licence to use the
Information, including for commercial purposes", attribution "Contains
information licensed under the Open Government Licence - Alberta."
The dataset's CKAN
record lists only the map URL as a resource, so the services themselves are
the machine-readable path.

**Layers used** (all `maxRecordCount` 2000, checked 2026-10-02):

| Service / layer | Rows | Used for |
| --- | --- | --- |
| `Wildfire_year_to_date/0` | 823 | `ab_wildfire_get_fires`, `_summarize_fires` (current) |
| `wildfire_prev5_ytd/1` | 6,821 | same, `dataset="previous_5_years"` |
| `Wildfire_Perimeter_Extinguished_(PROD)/3`, `Wildfire_Perimeter_Active_(PROD)/3` | 118, 0 | `_get_fire_perimeters` |
| `fire_danger_rating/0` | 807 | `_get_fire_danger`, `_summarize_fire_danger` |
| `Wildfire_Statistics_Prod_View/0`, `5_year_summary_on_this_day_prod_view/2` | 5, 6 | `_get_season_statistics` |
| `alberta_fire_ban_system/1-4`, `off_highway_vehicle_ohv_restriction/0` | 63 + 11 + 0 + 0, 0 | `_get_fire_restrictions` |

**Quirks confirmed live.** `Wildfire_year_to_date` is the union of the map's
separate "active" and "non active" point layers (its item says "all the
active and extinguished wildfire locations"), so one query covers both; the
active layer was empty on 2026-10-02, normal off-season, and the dashboard's
active count still read 1 (a "Turned Over" fire), so the two disagree. The
dashboard's 753 wildfires and 17,771.48 ha equal the layer's
`FIRE_TYPE='Wildfire'` rows with `FIRE_YEAR=2026` exactly; the layer also
holds 54 mutual-aid fires (no cause) and 17 carry-over fires from 2025 (one
of 138,581 ha). The previous-five-years layer is each year cut at today's
date, not a history, and spells "Assistance Ended" as "Assisstance Ended" in
211 of its rows (the client folds the two). `FIRE_STATUS_DATE` is text
`YYYY/MM/DD HH:MM:SS` with no zone; the assessment date is a true date. Size
classes follow A to 0.1 ha, B to 4, C to 40, D to 200, E above (the data's
ranges agree). Layer attribute domains are empty, so labels are free text.
`editingInfo.dataLastEditDate` of each layer gives a usable as-of time
(minutes old on 2026-10-02). The fire danger layer covers the whole province
(Edmonton and Calgary are rated), its `Last_Updated` stamp read about five
hours ahead of the clock, and its `Shape__Area` is in Web Mercator, so
polygon counts, not areas, are reported. The map's own "Extinguished
Wildfire Perimeter" service holds 2 polygons while the `(PROD)` service holds
118 (refreshed 2026-09-24), so the PROD ones are used. Fire bans have no end
date: entries from 2023 and 2025 were still listed, and a jurisdiction can be
several polygons (Special Areas Board is three), so the tool merges them and
warns about entries over a year old. Perimeter queries use `f=geojson` with
`maxAllowableOffset` 0.0005 degrees (about 50 m), which cut one perimeter to
about 9 kB.

**Not built.** Evacuation orders: no layer in the owner's 63 items; the
municipal and emergency-management evacuation maps are separate systems.
Fire centre and forest area boundaries are available on the same host and
could be added.

**Municipal-reported wildfires, added 2026-11-07** as
`ab_wildfire_get_municipal_fires`. `Active_Municipal_Wildfire_Prod` and
`Extinguished_Municipal_Wildfire_Prod` (layer 4 each; the non-Prod services
with layer 1 are older copies) hold fires that local governments report outside
the Forest Protection Area. Their ArcGIS items have an empty licence field, but
both are operational layers of the two "Alberta Wildfire Status Map" web maps
(326fa4b0..., abe316ce...), the map that the open.alberta.ca dataset
`alberta-wildfire-status-map` (OGL - Alberta) publishes, so the module's licence
and attribution apply. On 2026-11-07 the extinguished layer had 254 points
(253 Extinguished, 1 Inactive, 395.58 ha, starts from 2026-01-02 to 2026-10-17)
and the active layer none. Fields: `MRFireNumber`, `MutualAidNumber`,
`FireIncidentStatus`, `Hectares`, `EstimatedStartDate` (Alberta midnight),
`FireInactiveDate`, `FireExtinguishedDate`, `LocalGovernment`,
`Fire_Info_Website`, `Fire_Info_Phone_Num` (the municipality's line, not a
person's), `MutualAidContactZone`. Location is only in degree-minute strings
and Web Mercator geometry; the tool requests `outSR=4326`, and the result
matched the strings (LMR-0076-2026: 54° 27.565' = 54.4594). Smoke test: the
tool's area total equals the layers' `outStatistics` sum. Provincial
parks fire-ban markers (`provincial_parks_fire_ban_markers`) were not checked.

## Open Alberta files (ab_opendata)

**Status:** Shipped 2026-10-02 (`modules/ab_opendata/`, 5 tools).

Named Treasury Board and Finance tools (#266), checked live on 2026-11-19:
`ab_opendata_get_activity_index` reads `alberta-activity-index-data-tables` (one
XLSX, sheet "AAX", header in row 1 over a blank date column, 548 months from
January 1981 to August 2026; the header guess takes the first month as the
header, so row 1 is passed). `ab_opendata_get_population_projection` and
`ab_opendata_get_population_projection_summary` read
`alberta-population-projections-<first year>-2051` (the 2024, 2025 and 2026
editions use this slug; 2023's does not): 17 XLSX files picked by resource title,
the provincial one with Low, Med and High Scenario sheets, each sub-provincial one
medium only with one sheet per area (census division codes, CMA names); title rows
over Year, Gender (Women +, Men +, All), Total and ages 0 to 100, then notes. All
three are OGLA. The budget fiscal plan tables
(`alberta-budget-fiscal-plan-tables-economic-outlook-and-tax-plan-2026`, XLSX,
OGLA) exist, but `package_show` and the file both answered HTTP 500 that evening,
so no tool reads them yet (the Economic Outlook publication is a PDF; its tables are in that workbook).

Budget fiscal plan tables, checked live on 2026-11-24 and read by
`ab_opendata_get_budget_table`: two OGLA datasets,
`alberta-budget-fiscal-plan-tables-economic-outlook-and-tax-plan-2026` ("[2026-2029 to
current]", six XLSX) and the older slug without the year (Budgets 2017 to 2025, 49 XLSX).
Resources are named "<first year>-<last year> fiscal plan : <part> tables"; the 2024
"other tables" resource is typed OTHERS but is an .xlsx. Every workbook opens on a
picture-only Cover sheet. Layout: a title and units line, two header rows where one fiscal
year ("2025-26") spans the Budget and Forecast columns, section labels, indented items and
footnotes; the historical summary puts line numbers left of the labels and a row of column
numbers over the header; the Key Assumptions sheet has a second header block of calendar
years; the private-forecaster benchmark sheets have rows of "n/a". The workbooks keep
hidden material that the printed pages do not show: three hidden columns of "#REF!" on Key
Assumptions, a hidden stale Budget column on the Statement of Financial Position ("Hide
Column when published" sits in a hidden cell above it), hidden rows, and ten hidden sheets
in the capital plan workbook (one named "DONOTUSE-Retained Income"). The tool opens the
workbook in openpyxl's full mode, which reports hidden rows, columns and sheets, and
leaves them out. Checked against Budget 2026 (WTI US$60.50 for 2026-27, total revenue
$74,549.535 million for 2026-27), Budget 2025, 2024 and 2018.

open.alberta.ca is searchable through `ckan_*` (`portal="ab"`) but nothing there could read
the files. It has 3,018 datasets of type `opendata`; about 700 have an XLSX resource, 221 a
CSV and 120 an XLS, and the DataStore has no active resources, so the files are the only
route. Licence: 3,016 datasets are `OGLA` (Open Government Licence - Alberta: a worldwide,
royalty-free, perpetual, non-exclusive licence to use the information, including for
commercial purposes; attribution "Contains information licensed under the Open Government
Licence – Alberta."). The other two have another licence or none (for example the energy
industry activity reports carry `OGNL`, "No licence"); the tools flag them and say plainly
that other terms apply, by default the non-commercial alberta.ca terms of use.

Access: discovery uses the CKAN API and files come from
`/dataset/<id>/resource/<id>/download/<file>`; API calls and downloads share one bucket of
one request per 10 seconds. Only files hosted on open.alberta.ca and listed by their dataset are read;
resources that link elsewhere (regionaldashboard.alberta.ca exports, with no extension) are
listed as not readable.

Quirks confirmed live: the portal's `format` and the file name are unreliable (an "XLSX"
resource can be an .xls file, names are cut at about 100 characters and lose the extension),
so the real format is read from the first bytes; many workbooks open with an index, notes or
report-parameters sheet, so the default sheet is the one with the most declared cells; headers
sit under title rows and sometimes span two rows (highway traffic volumes: years above
labels), hence `header_row` and `header_rows`; a 3.8 MB workbook with 30 real rows declares
millions of styled empty rows, so sheet dimensions are only reset when they are a lone A1; `package_search` answers HTTP 520 when `facet.field` is combined with `sort` or `start`, so organization counts come only with the default order on the first page; one CSV (monthly labour force statistics, 2015) is over the 40 MB read limit;
resource titles contain U+FFFD for a lost en dash. Verified live on 30 datasets
from Assisted Living and Social Services (AISH and Income Support caseloads), Treasury Board
and Finance (indicators at a glance, population projections, multipliers, corporate income
tax), Energy and Minerals (oil sands royalty data, royalty revenue), Municipal Affairs,
Transportation and Economic Corridors (traffic volumes), Service Alberta (births, deaths),
Health (indicator tables), Advanced Education (enrolment), CSV files (collisions, natural gas price, wildlife carcasses, the 10.4 MB wildfire file) and a legacy .xls (oil sands project data).

## CKAN file reader (ckan_read_resource)

**Status:** Shipped 2026-10-02 (`ckan_describe_resource`, `ckan_read_resource` in `modules/ckan/`).

Most tabular datasets on the CKAN portals have no DataStore rows, only a file: the federal
portal (about 93% of its tabular datasets), Ontario (43%), BC (about half beyond the
`bc_stats_` workbooks), Toronto (35%, not read: automated file downloads not permitted), and leftovers on NWT, Yukon, Regina, Montreal and
Quebec. The reader takes a portal and a resource id, never a URL: `resource_show` and
`package_show` give the file link, the licence and the organization; a relative federal link is
resolved against open.canada.ca. The table code is shared with `ab_opendata`
(`shared/file_tables.py`), and the streaming download with its host check, redirect re-check and
byte cap is `shared/file_download.py` (the shared `get_raw` buffers the whole body and does not
follow redirects, so it cannot enforce a cap).

Data hosts seen live (2026-10-02): federal links go to open.canada.ca and 302 to
opencanada.blob.core.windows.net, or sit on `*.canada.ca` and `*.gc.ca` (www.canada.ca CRA and
ECCC files, ised-isde.canada.ca, budget.canada.ca, DFO's api-proxy.edh-cde.dfo-mpo.gc.ca);
Ontario on data.ontario.ca and files.ontario.ca; BC on catalogue.data.gov.bc.ca (older records
point to defunct `www.cscd.gov.bc.ca`, which no longer answers); NWT, Yukon and Regina on their
own hosts; Montreal files (listed on both the montreal and qc portals) 302 from
donnees.montreal.ca to montreal-prod.storage.googleapis.com. Each portal has an allow-list
(`Portal.file_hosts`); a record that points elsewhere (airqualityontario.com, GitHub raw files on
Yukon) is refused with the URL to open by hand. Plain `http://` links to an allowed host are
fetched over https.

Pacing: the two API calls of a read are paced at one per 20 seconds on open.canada.ca and one
per 10 seconds on Ontario, BC, Alberta, Quebec, NWT, Yukon, Montreal and Regina (a bucket of
two, refilled at one per interval), downloads go at one
per second per portal, and Alberta shares the `ab-opendata` bucket (10 seconds). A first read on
the federal portal therefore takes about 20 to 40 seconds. Toronto's portal does not permit
automated file downloads, so the file reader refuses Toronto (its DataStore resources still work through `ckan_datastore_search`).

Quirks confirmed live: labels and file names lie (Montreal's "XLSX" library workbook is
.xls; a BC "csv" is an .xlsx; DFO's NuSEDS "CSV" is a 9.8 MB zip; Ontario's OMAFRA ".xls" is a
web page), so the format is read from the bytes and a file name or label that plainly is not a
table (pdf, zip, json) is refused before any download; ECCC's French CSVs are Windows-1252;
header rows sit under one or two title rows; the ISED insolvency workbooks, Ontario's farm
financial analysis files, Montreal's budget (85 sheets), the 2016 federal budget (37 sheets)
and NWT's traffic workbooks have several comparable sheets, so the sheet list comes back until
`sheet` is named. NWT's 2024 traffic workbook declares one sheet as 65,536 rows by 16,217
columns for about 9,800 by 109; openpyxl padded every row and a pass took 250 seconds, so
implausible dimensions are reset (7.5 seconds) and are never used to pick a sheet. Files over
40 MB are refused: DFO's 55 and 61 MB NuSEDS files, Yukon's 53 MB population file.

Licences: ids differ per portal (federal `ca-ogl-lgo`, Ontario `OGL-ON-1.0`, BC numeric,
Montreal and Quebec Creative Commons), so `licences.classify` reads id and title together into
open, non-commercial, restricted, not stated or unrecognised. BC "22" (Access Only, 163 CSV and
59 XLSX datasets), Ontario `ministry-tou` (the regional tourism profiles), `other-closed`,
`*-tou`, `public-sector-sda` and `queens-printers-on`, and Toronto's `notspecified` all come
back with a plain warning in `source.licence_warning` and `provenance.licence`.

## Manitoba

**Status:** Shipped.

geoportal.gov.mb.ca (Data MB), ArcGIS Hub: `arcgis_hub_*` (`portal="mb"`), 3
tools (dataset search, item detail with download links, direct
FeatureServer/MapServer row queries). Content is bilingual within each field
(not split by language) — `lang` is a documented no-op. Verified against
live Hub Search API v3, ArcGIS REST query, and `/api/download/v1` responses.

## Saskatchewan

**Status:** Shipped.

geohub.saskatchewan.ca (Saskatchewan GeoHub), ArcGIS Hub: `arcgis_hub_*`
(`portal="sk"`), 3 tools, same shape as Manitoba's. Some items'
FeatureServer/MapServer services live on a government domain
(`gis.saskatchewan.ca`) rather than `*.arcgis.com` — the shared client
checks for `/rest/services/` in the URL, not an `arcgis.com` domain, because
of this. Verified against live responses.

Removed on 2026-10-03 and added back on 2026-11-03 after the terms were read
again:

- saskatchewan.ca's Terms of Use (https://www.saskatchewan.ca/terms-of-use)
  say they do not apply to sub-sites such as `SERVICENAME.saskatchewan.ca`, and
  contain nothing on automated access. The GeoHub's API answers without a
  challenge.
- Item licences (all 129 datasets read 2026-11-03): 110 carry the Government
  of Saskatchewan Standard Unrestricted Use Data Licence (Version 2.0)
  (https://gisappl.saskatchewan.ca/Html5Ext/Resources/GOS_Standard_Unrestricted_Use_Data_Licence_v2.0.pdf),
  which grants use "including for commercial purposes" with the attribution
  "Contains information licensed under the Government of Saskatchewan Standard
  Unrestricted Use Data Licence (Version 2.0)."; 12 the GeoBase Unrestricted
  Use Licence / Open Government Licence - Canada; 3 only a disclaimer; 4 none.
- Items without a licence fall back on saskatchewan.ca/copyright: "Unless
  otherwise noted, materials may be reproduced for non-commercial purposes"
  and commercial reproduction needs written permission. The portal's note says
  so; results carry the per-record licence (`varies`).

Smoke test passed 2026-11-03 (search, detail, File Geodatabase, Shapefile, CSV
and Feature Service download links, feature query). Content is English-only.

## New Brunswick

**Status:** Shipped.

gnb.socrata.com, Socrata (SODA): `socrata_*` (`portal="nb"`), 5 tools
(catalogue search, dataset detail, categories, tags, direct SoQL row
queries). Content is bilingual within each field (English/French together)
rather than split fields — `lang` is a documented no-op. GeoNB map services
remain a separate, not-yet-built spatial surface. Verified against live
discovery/Views/SODA responses.

## Newfoundland and Labrador

**Status:** Shipped.

`opendata.gov.nl.ca`, custom HTML catalogue: local search/pagination over
tabular and spatial listings, tag discovery, dataset metadata, and official
CSV/XLS/TXT/KMZ/shapefile download links. Verified live against the
tabular/spatial listings, date sorting, Explore tag cloud, dataset detail
metadata/file table, and typed not-found behavior. The official GeoAtlas
spatial surface remains separate. Portal content is English-only; the module
preserves the Open Government Licence—Newfoundland and Labrador attribution
and every source/detail/download URL.

## Newfoundland and Labrador GeoHubs

**Status:** Shipped 2026-12-23 as `arcgis_hub_*` with `portal="nl_geohub"`
(geohub-gnl.hub.arcgis.com) and `portal="nl_water"`
(nl-water-resources-geohub-gnl.hub.arcgis.com). Checked that day:

- **robots.txt.** The file every Hub site has, the Saskatchewan GeoHub included: `/sites/`,
  `/admin/`, `/sessions/`, `/groups/`, `/people/` and `/workspace/` are disallowed, `/api/` is
  not. It also asks for `Crawl-delay: 60`, which the family's shared pace (2 requests a
  second per portal) does not follow on any portal.
- **Licences, `nl_geohub` (25 datasets).** 21 link the Open Government Licence - Newfoundland
  and Labrador (https://opendata.gov.nl.ca/public/opendata/page/?page-id=licence);
  GeoNames NL links the Open Government Licence - Canada; Labrador Ecoregions and EcoRegions
  state none. Provincial Protected Areas has its own terms: "you agree not to provide a
  digital reproduction of the original data to a third party". `Portal.withheld_items`
  therefore refuses its rows; search and detail (with those terms) stay.
- **Licences, `nl_water` (30 datasets).** 29 link the same provincial licence; "Climate Change
  Annual Projections _ Climate Stations" states none.
- **Wildfire longitudes.** In "FAL - Wildfire" (2,719 points, 2006 to 2026) the `LONGITUDE`
  attribute is positive for 84 fires (2023: 53, 2024: 5, 2025: 23, 2026: 3). Two of
  them (2025-161 and 2026-658) also have latitude and longitude swapped. The point geometry
  is inside the province for every fire that has one, so the portal's note sends readers to
  `return_geometry=true` (points in Web Mercator metres); the attributes are returned as
  published.
- The full catalogues (47 and 51 items) add web maps, apps, PDFs and dashboards. Item detail
  for those answers 404 in the "dataset" collection, so both portals use `collection="all"`
  with `search_collection="dataset"`, as Ottawa does.

## Sequence 3: Newfoundland and Labrador custom portal

Adaptor for Newfoundland and Labrador.

The provincial open-data catalogue has its own page-based interface and
downloadable tabular/spatial files. Map its live endpoints separately after
the two reusable adaptors are working; do not force it into CKAN or Socrata.
This is now the next provincial implementation.

## Prince Edward Island

**Status:** Shipped.

data.princeedwardisland.ca, ArcGIS Hub: `arcgis_hub_*` (`portal="pe"`), 3
tools, same shape as Manitoba's. At least one item's underlying service
reports an empty `layers` list with its one queryable table at a non-zero id
(2) — the default-layer-index resolution this adaptor added because of that
applies here too.

## Institut de la statistique du Québec (ISQ)

**Status:** Shipped.

Checked 2026-09-26 and shipped the same day as `modules/isq/`
(`isq_search_tables`, `isq_get_table`).

Données Québec carries only 7 ISQ datasets (organization `isq`), all
geography. ISQ's statistics are on statistique.quebec.ca, a Next.js site
whose pages embed their record in `__NEXT_DATA__`. The BDSO data bank
(bdso.gouv.qc.ca) closed on 2025-12-18 and ISQ's own tables moved to that
site.

- **Catalogue.** `sitemap.xml` lists 7,078 detailed-table pages
  (`/fr|en/produit/tableau/<slug>`, 3,538 English), plus 12,489 files,
  1,238 publications and 2,864 subject documents. Slugs are the titles,
  so search matches their words. The site's own search is Google CSE.
- **Static tables** (7 of 12 sampled): the page JSON holds the table as
  HTML (`html`) and an Excel file name (`excel`, served under
  `/<lang>/fichier/`).
- **Dynamic tables** (5 of 12 sampled): the page script reads them from
  the engine that powered BDSO, now under
  `statistique.quebec.ca/pls/ken/ken411_data_explt_v2.*`, by table number:
  `p_retrn_titre`, `p_retrn_header` (JSON column tree and field list),
  `p_retrn_data` (all rows as `;`-separated CSV; 26 of 26 sampled tables
  returned everything in one response in 0.3 to 1.3 s, largest 1.4 MB),
  `p_retrn_note_html` (notes and sources) and `p_retrn_signe` (the legend
  of conventional signs). The module reads it on demand, one table per
  request, at one request per second.
- **Values** are French-formatted (`1 015,1` with a normal, no-break or
  narrow no-break space); flags sit in a paired `_sign` column (r, p, e,
  x, F, and survey precision marks like `a`, `*`, `(+)`). Some cells hold
  HTML. Column headers nest (`Moins de 1 verre / (%)`); untitled label
  columns are `de_coln`, `de_detl`, `de_group` and `mesr`.
- **Page filters** (checked 2026-12-25). Region, sex, age group or year drop-downs
  are in `p_retrn_header`'s `comboConfig`, not in its field list. `p_retrn_data`
  returns the rows of every choice whatever is asked, and names the choice only
  when `p_champs` includes the filter's `textField`. 26 of 39 sampled tables have
  at least one. Until then the module asked for the field list alone: table 4074
  came back as 663 rows with 13 distinct labels.
- **Uniqueness.** Of 26 sampled dynamic tables, about 18 are ISQ's own
  sources (Québec youth health survey, care experience survey, the
  culture and communications observatory, Conseil des arts et des
  lettres, ISQ investment and R&D surveys, disposable income by MRC),
  most others are ISQ tabulations of StatCan microdata for Québec, and 2
  (population estimates, CPI) duplicate StatCan tables.

## Provincial and territorial statistics agencies

Checked live on 2026-09-30 (ISQ is already shipped, Alberta Treasury Board and
Finance is `ab_economic`).

| Agency | What it publishes | Reachable now | Verdict |
|---|---|---|---|
| BC Stats | `bc-stats` on BC CKAN: 99 datasets, CSV and XLSX, about half with DataStore; OGL-BC | Yes, `ckan_*` (`portal="bc"`) | Covered. Gap: XLSX-only tables (LFS, GDP, tourism, population projections) have no DataStore. |
| Saskatchewan Bureau of Statistics | XLSX and PDF on `publications.saskatchewan.ca` (Provincial Economic Accounts, Labour Force Statistics, Monthly Statistical Review) | No | **Shipped 2026-11-24 as `sk_stats_`**; Crown copyright, non-commercial reproduction; see below. |
| Manitoba Bureau of Statistics | Only the Economic Dashboard CSV (`gov.mb.ca/finance/economicdashboard/_asset/api/first_layer.csv`): 22 latest values, mostly StatCan | No | Small; not available for automated access. Not built. **Shipped 2026-11-24 as `mb_stats_`**: the Bureau's own CSV catalogue and 150 Excel tables were found; see below. |
| Ontario Ministry of Finance | HTML tables on ontario.ca (quarterly demographics); datasets on data.ontario.ca | `ckan_*` (`portal="on"`) | data.ontario.ca answered HTTP 429 (Azure WAF) on four attempts from one IP: re-test the shipped `portal="on"` client. **Shipped 2026-11-24 as `on_finance_`**: population projections, the Fact Sheet and the Economic Accounts (see below). |
| Nova Scotia Finance | Daily Stats commentary and chart images, no data files; Socrata copies archived in 2020 | Partly | Skip. |
| New Brunswick Finance | gnb.ca | Socrata (`portal="nb"`) | Blocked by a Cloudflare challenge. |
| PEI Statistics Bureau | princeedwardisland.ca | Almost nothing in the Hub | Blocked by a Radware bot challenge. |
| NL Statistics Agency | stats.gov.nl.ca: 18 topic pages, about 160 XLSX and XLS files (labour, CPI, population, GDP, trade), monthly updates; copyright grant for public use | No (`nl_opendata` is a different site) | **Build candidate**: unblocked, no overlap. |
| Yukon Bureau of Statistics | Ten clean CSV datasets on open.yukon.ca (population by age and sex, rent and vacancy, building permits, fuel prices), OGL-Yukon | `ckan_*` (`portal="yt"`) for search and links, no row reader | **Build candidate** as a row reader. yukon.ca is blocked. |
| NWT Bureau of Statistics | statsnwt.ca XLSX and PDF with irregular layouts | CKAN links only | Later. |
| Nunavut Bureau of Statistics | gov.nu.ca | No | Blocked (Cloudflare), contents unverified. |

### Status after the 2026-09-30 build

NL Statistics Agency (`modules/nl_stats/`) and the Yukon Bureau of Statistics
(`modules/yukon_stats/`) are shipped. Smoke tests: NL lists 160 files in 15
topics and reads both an .xlsx and a legacy .xls (the quarterly population
sheet starts at 1971, 530,854 for N.L.); Yukon lists 176 tables in ten
datasets and returns Whitehorse's population (34,368 in September 2025) and
the territory's median rent ($1,340, first quarter 2025). Quirks: NL layouts
vary (title rows, units rows, years across columns), so headers are guessed;
several NL rows repeat one file under different titles; Yukon's population CSV
is 53 MB because a footnote repeats on every row, so `footnotes` is dropped;
Yukon community names carry suffixes (`Whitehorse - City`).

Ontario re-test: `data.ontario.ca` answered HTTP 429 to every request from the development machine for part of 2026-09-30, including the home page and a plain `package_list`, with both a browser User-Agent and `maplestats-mcp`; the project client failed the same way (`UpstreamUnavailable`). A fetch from outside that network succeeded at the same time, so the block was on the address. It cleared later the same day: the live smoke test for `portal="on"` passed. If it returns, it is the site's WAF, not the client.

### Saskatchewan Bureau of Statistics (sk_stats)

**Status:** Shipped 2026-11-24 (#266), `modules/sk_stats/` (2 tools).

The Bureau's pages on saskatchewan.ca (`government/government-data/bureau-of-statistics`,
`economic-reports-and-statistics`, `population-and-census`) link eight products in the
Publications Centre, `publications.saskatchewan.ca`, an Angular app over a JSON API:

- `/api/v1/products/<id>` returns the product and every file issued under it
  (`productFormats`: productFormatId, productFormatType "PDF", "PDF " with a trailing
  space, "Excel" or "Microsoft Excel", description, formatPublicationDate (often null),
  activeTimestamp, inactiveTimestamp, pageCount). A file downloads from
  `/api/v1/products/<id>/formats/<format id>/download`; the product id must match
  (another answers HTTP 400). No endpoint lists a branch's products
  (`/api/v1/agencies/147/products` returns only featured products, none), so the eight
  ids are fixed: 86383 Provincial Economic Accounts, 86384 Economic Review, 86614 Monthly
  Statistical Review, 86645 Labour Force Statistics, 86686 Consumer Price Index, 86689
  Fact Sheets, 86690 Census, 87174 Demography. Search on the site goes through Coveo.
- 54 active Excel files on 2026-11-24. "SPEA Tables" (format 153159, posted 2026-01-19)
  has an index sheet and one sheet per table (1.1 to 2.x), years 1988 on across columns
  under a title row. The 2016 census population file (100724) is a legacy .xls. The CPI
  workbook is 28 MB.
- The server sends its certificate without the DigiCert Global G2 TLS RSA SHA256 2020
  CA1 intermediate (openssl s_client: "unable to verify the first certificate"); Windows
  curl fetches it from the certificate's CA Issuers link, Python does not. The public
  intermediate is bundled in the module, as for opic-cipo.ca in `ised/ip_horizons`.
- No robots.txt on the Publications Centre (HTTP 404). Requests are paced at one a
  second; file lists are cached two hours and files six.

Terms:

- `saskatchewan.ca/copyright`: "Materials on this website are owned by the Government
  of Saskatchewan and protected by Crown copyright." Materials "may be reproduced for
  non-commercial purposes", reproduced accurately and not as an official version;
  "Reproduction of any materials for commercial purposes requires the advance written
  permission of the Government of Saskatchewan."
- `saskatchewan.ca/terms-of-use` (last modified 2025-12-31) say they do not cover
  sub-sites such as publications.saskatchewan.ca.
- No open licence is named on the Bureau's page or in the Publications Centre. Results
  carry the copyright terms and `commercial_use: not_allowed`. Labour force and CPI
  tables repackage Statistics Canada data.

### Manitoba Bureau of Statistics (mb_stats)

**Status:** Shipped 2026-11-24 (#266), `modules/mb_stats/` (3 tools).

The Bureau's pages (gov.mb.ca/mbs) are built in the browser from two CSV files its scripts
read with PapaParse, found in `_asset/js/script.js` and `_asset/js/3rdlayer.js`:

- `_asset/api/manitoba_quick_facts.csv`: 62 indicator tiles (Id, Title, Category, Reference
  Period, Value with units, Data Type, Change, direction, change context, Power BI link,
  SummaryText, SubCategory, orders, IsKeyIndicator). SummaryText carries unquoted commas,
  so rows split into 16 to 19 fields, and two notes on Labour Force Survey revisions break
  across lines. The first ten and last five fields are reliable; the module mends broken
  rows by appending a line that does not start with a numeric id to the record before it.
  "NO" stands for an empty value. The "Archives" category lists discontinued series
  with no value.
- `_asset/api/mbs_report.csv`: 1,146 rows (FileName, Date Released, displayName,
  Related_indicatorId, ReportType): 503 bulletins, 213 data-table rows (150 distinct .xlsx
  files, one file listed under up to six indicators), 129 reports, 86 infographics, 144
  related links (full URLs, mostly StatCan tables), 59 provincial electoral division
  profiles, maps. Files sit at /mbs/publications/<FileName>.

The Excel tables are laid out for print (retail_mb.xlsx: a title row, then Sep / 2025 /
"millions of dollars" over three rows), so they are read like `nl_stats_read_file`:
published text, a guessed header row and a `header_rows` join. Most series repackage
Statistics Canada releases (LFS, CPI, retail, trade); the Bureau's own content is the
quarterly demographic tables, trade by country and commodity, and the Manitoba Finance
survey of forecasts.

Licence: gov.mb.ca/legal/copyright.html names the OpenMB Information and Data Use Licence
(https://www.gov.mb.ca/asset_library/en/legal/OpenMB-Information-Data-Use-Licence.pdf):
"for both commercial and non-commercial purposes", with the attribution "Contains
information from the Manitoba government, licensed under the OpenMB Information and Data
Use Licence (Manitoba.ca/OpenMB)". Third-party information is excluded from the licence;
StatCan's figures fall under the Statistics Canada Open Licence anyway. The licence PDF
itself was not opened; its terms are quoted from the copyright page.

Automated access: www.gov.mb.ca/robots.txt gives `Disallow: /` to a list of named AI
crawlers and agents (GPTBot, ChatGPT-User, Google-Extended, CCBot, anthropic-ai, ClaudeBot,
PerplexityBot, cohere-ai, Amazonbot, Claude-Web, FacebookBot, Meta-ExternalAgent, Scrapy,
Diffbot, BytesSpider, others) and, for every other user agent, disallows only old expense
files and internal paths, none under /mbs/. The module sends the project's own
User-Agent (`maplestats-mcp/<version>`), which falls under `User-agent: *`, the same
reading as the Toronto decision above. Requests are paced at
one a second and the CSV files are cached two hours.

### Ontario Ministry of Finance (on_finance)

**Status:** Shipped 2026-11-24 (#266), `modules/on_finance/` (3 tools): population
projections, components of change, and the Fact Sheet and Economic Accounts tables.

- Population projections: data.ontario.ca dataset `population-projections` (organization
  `finance`, OGL-ON-1.0, yearly): 16 XLSX, each table in English and French under one
  resource name (English files `..._mof_population_projections_...`, French
  `..._projections_demographiques_du_mdf_...`; the resource `language` field is the string
  "english" or "french", which the CKAN client does not keep, so files are told apart by
  name). The summer release (base year 2025) has Ontario, 6 regions, 49 census divisions,
  34 public health units, 9 MCCSS service delivery regions and the components; the Fall
  2026 interim update (base year 2026) has Ontario and its components only. One sheet per
  file: title, "Sources: ... (<release>)", blank, age-band row (BROAD AGE GROUPS, 5-YEAR
  AGE GROUPS, SINGLE-YEAR OF AGE), header, blank, data. Genders MEN+, WOMEN+, TOTAL ALL
  GENDERS (TOTAL BOTH GENDERS in the census division file); scenarios REFERENCE,
  LOW-GROWTH, HIGH-GROWTH; census division names carry trailing spaces; the public health
  unit file adds Mean Age and Median Age; the components end each scenario with a 2051
  start-population row. The French catalogue translates the resource names, so the module
  always lists them in English. Smoke test: the 49 census divisions add up to Ontario's
  2025 total (16,258,260).
- Ontario Fact Sheet (ontario.ca/page/ontarios-population-labour-market-economy-and-trade-
  fact-sheet, April 2026 edition) and Ontario Economic Accounts (ontario.ca/page/ontario-
  economic-accounts, second quarter 2026, updated October 09, 2026): HTML only, no data
  files; `on_finance_get_page_tables` reads their tables. The Fact Sheet has 11 tables; the
  first has no caption, and its rows are a `<th scope="row">` label beside a `<td>` value.
  The Economic Accounts have tables 1.1 to 1.6 with a `<thead>` header row (2024, 2025,
  then the last four quarters; table 1.6 the last six) and negatives in parentheses,
  "(0.3)", and an Appendix A table of release dates. The French pages
  (/fr/page/profil-population-marche-travail-economie-echanges-commerciaux-ontario and
  /fr/page/comptes-economiques-de-lontario) carry the same tables with French numbers
  ("39,0", "1 246 721") and "Mis à jour" / "Mise à jour" dates. Terms:
  ontario.ca/page/copyright-information: materials "may be reproduced for non-commercial
  purposes if no changes are made to the original content", with credit and Crown
  copyright acknowledged; commercial reproduction needs a licence from the King's
  Printer. Cells are returned as published, beside the same cells read as numbers, and
  results carry `commercial_use: not_allowed`. robots.txt asks for one second between
  requests (Crawl-delay: 1).

## Provincial general election results

**Status:** Shipped 2026-10-01 for Quebec, Alberta and British Columbia as
`modules/elections_provincial/` (3 tools), with Saskatchewan added 2026-10-02 and
Manitoba 2026-10-03 (a fourth tool, by voting area; see the sections below); Ontario not
built (terms of use).
Each source's terms were read before any data were requested.

| Province | Source | Terms (wording) | Decision |
|---|---|---|---|
| Quebec | `donnees.electionsquebec.qc.ca/production/provincial/resultats/archives/gen<date>/resultats.json`, the files the result pages read (found in `historiqueResultatsGen.js`); 15 general elections, 1973-10-29 to 2026-10-05 | https://www.electionsquebec.qc.ca/notre-institution/conditions-dutilisation/: "Vous pouvez télécharger et reproduire tout élément de notre site Web à des fins non lucratives. Dans ce contexte, aucune autorisation n'est requise et c'est gratuit. Vous devez cependant mentionner la source et notre droit d'auteur (©)." Other uses need written permission. | Built; paced at one request per 10 seconds, cached a day, attribution on every response. Non-profit use only. |
| Alberta | `officialresults.elections.ab.ca/orResultsPGE.cfm?EventId=N` (all divisions) and `orWinningCandidates.cfm?EventId=N`; events 12 (2008), 21 (2012), 31 (2015), 60 (2019), 101 (2023) | https://www.elections.ab.ca/terms-conditions/ ("Terms of Use - Non-Commercial or Educational Reproduction"): may be reproduced "without charge or further permission" if the materials are not modified, users exercise due diligence, Elections Alberta is identified as the source, and the reproduction is not represented as an official version. Commercial reproduction of multiple copies is prohibited. | Built; attribution and a "not an official version" statement on every response; non-commercial use only. Per-division pages name every candidate (87 requests per election) and are not read. |
| British Columbia | BC Data Catalogue dataset `provincial-voting-results` (two CSVs: by voting area 2005-2020, 30 MB, Windows-1252; by voting place from 2022, 1.6 MB, UTF-8) | Elections BC Open Data Licence (https://www.elections.bc.ca/docs/EBC-Open-Data-Licence.pdf): "a worldwide, royalty-free, perpetual, non-exclusive licence to use the Information, including for commercial purposes"; attribution "Contains information licenced under the Elections BC Open Data Licence". Only the catalogue's download URLs are used. | Built; resource URLs are fixed, not found through the CKAN API. |
| Ontario | `results.elections.on.ca` Election Explorer (`/api/election-explorer/candidates`, POST, returns every candidate with party, votes and winner flag, 1867 onward) and its CSV download | https://www.elections.on.ca/en/terms-of-use.html: its terms do not permit automated access to copy data from the sites; content "may not be copied, downloaded, reproduced, republished ... except for personal use, without the prior written consent of Elections Ontario". The terms cover "any other websites owned by Elections Ontario" | Not built. data.ontario.ca has no provincial general election dataset (one search hit, municipal election results). |

How the files read:

- Quebec: `circonscriptions[]` with `nbElecteurInscrit`, `nbVoteValide`, `nbVoteRejete`,
  `tauxParticipation` and `candidats[]` (name, party abbreviation, votes, share), sorted by
  votes; `statistiques.partisPolitiques[]` gives party names. No winner flag, so the top
  candidate is the elected one. Files before 2014 lack candidate and party ids.
- Alberta: unbalanced upper-case HTML (unclosed cells, bare `&`), read with regular
  expressions. A cell can hold several numbers when independents ran in one division
  (Fort McMurray-Wood Buffalo 2023: 625 and 331), so each becomes its own row. A party with
  no candidate cannot be told from zero votes, so zero cells are dropped.
- British Columbia: one row per candidate and voting opportunity; summing `VOTES_CONSIDERED`
  for `VOTE_CATEGORY = Valid` by district, candidate and party gives the district totals, and
  `Rejected` rows give rejected ballots. The by-voting-area file's byte order mark survives a
  Windows-1252 decode as three characters and has to be removed. By-elections are in both
  files and are skipped.

Smoke test (`scripts/smoke_test_elections_provincial.py`, run 2026-10-01): winners equal
seats for all 25 elections (Quebec 110, 122 or 125; Alberta 83 in 2008 and 87 after; BC 79,
85, 85, 87, 87, 93), party seats add up, and the newest election of each province matches
known results (Quebec 2022 CAQ 90, PLQ 21, QS 11, PQ 3; Alberta 2023 UCP 49, NDP 38; BC 2024
NDP 47, Conservative 44, Green 2).

### Quebec general election of 5 October 2026 (added 2026-12-23)

`gen2026-10-05/resultats.json` (208 KB) has the 2022 file's layout. It is final:
`isResultatsFinaux` is true for the province and all 127 ridings, all 20,704 polls are in,
and the file is stamped 2026-10-26. The 908 candidate rows add up to the file's own totals:
4,284,358 valid votes, 63,387 rejected ballots, 6,495,984 electors (turnout 66.93%), and the
votes and seats of each of the 21 party entries (PQ 60, PLQ 39, PCOQ 19, QS 9, CAQ 0). No riding is
tied; the closest, Vachon, was won by 3 votes (10,023 to 10,020).

Party codes lost their dots: "PLQ/QLP" and "CQ-EMO", where 2022 has "P.L.Q./Q.L.P." and
"C.Q.". The `party` filter splits every Quebec code, dotted or not, so "PLQ" still finds
the Liberals. "PCQ" is the Parti communiste's code in 2026 (and part of the Parti canadien's,
"PCQ/CPQ"); the Conservatives are "PCOQ".

### Saskatchewan (added 2026-10-02)

**Source.** Elections Saskatchewan (the Chief Electoral Officer's office, a
legislative office, not part of the provincial government's saskatchewan.ca
site). `elections.sk.ca/reports-data/election-results/` links one
poll-by-poll file per general election on `cdn.elections.sk.ca`: CSV for 2024
(`/upload/2024-GE-POLL-BY-POLL-RESULTS-v1.0.csv`), 2020
(`.../2020-GE-POLL-BY-POLL-RESULTS-v2.0.csv`) and 2016
(`/reports/2016 GE Poll by Poll Results.csv`), and an Excel workbook for 2011
(`/upload/statementofvotes-2011-pollresults.xlsx`, one sheet per
constituency). Earlier elections (1905 to 2007) are PDFs only. The ten
by-elections since 2014 each have a CSV; they are not read. The results of the
2024 election are also on `results.election.sk.ca`, which did not answer.

**Terms: none found.** Read before any data were requested, on 2026-10-02:

- The footer links are Accessibility, Privacy policy, Legislation and News
  releases, and the only text is "Copyright (c) 2025 Elections Saskatchewan".
  `/terms-of-use`, `/copyright` and `/privacy` are 404s; the Privacy policy
  page covers personal information, cookies and Google Analytics only; the
  Legislation, FAQ, Links, Media and Accessibility pages and the results page
  itself carry no licence, reuse or scraping wording.
- No open-data licence is named, and the data are not on the provincial open
  data portal (`publications.saskatchewan.ca`'s Crown copyright and
  non-commercial reproduction terms, which ruled out the Bureau of Statistics,
  belong to saskatchewan.ca and are not stated on elections.sk.ca).

Nothing prohibits automated access, but nothing licenses reuse either. The
absence of a licence is recorded in the module docstring, in the module notes
and on every Saskatchewan response (`provenance.limits`).

**How the files read.** Header spellings differ by year (`Row Order` and `Row
Ordering`, `Poll Name` and `PollName`, `Rejected` and `RejectedBallots`, `BPSK`
and `BP`) and are matched with spaces removed. The 2024 and 2016 files are
Windows-1252, the 2020 file is UTF-8 with a byte order mark. The 2024 file
writes "Last, First", the others "First Last". Vote counts and registered voters
carry a thousands comma in the 2020 file (`"1,489"`); blank means zero.
Candidate names repeat on every poll row. Registered voters repeat across split
polls (`2 A/B`), so electors and turnout are not given. The 2011 workbook has a
header row starting `Poll`, candidate names, party codes on the next row, poll
rows, then a `Totals` row of formulas (summed here from the poll rows), and one
sheet is named `Sasktoon Nutana`. A party column with no candidate and no votes
in a constituency is skipped.

**Smoke test** (`scripts/smoke_test_elections_provincial.py sk`, run
2026-10-02): winners equal seats in all four (61, 61, 61, 58), and seats by
party match the legislature: Saskatchewan Party 34 and NDP 27 (2024), 48 and 13
(2020), 51 and 10 (2016), 49 and 9 (2011). Valid votes: 466,930, 441,736,
433,030 and 398,486; Saskatchewan Party shares 52.3%, 61.1%, 62.5% and 64.2%.

### Manitoba (added 2026-10-03)

**Source.** Elections Manitoba. `electionsmanitoba.ca/en/Results/PreviousElections/<year>`
links, for each general election from 1999 to 2023, under `/downloads/`: a summary of
votes received (`<n>GE Summary of Votes Received.xls`, `.xlsx` for the 43rd), a summary
of results (`Summary_of_Results_GE<year>.xls`, `.xlsx` for 2023), the candidates elected,
PDF statements of votes, and a zip of results by voting area (`<n>GE.zip`, 135 KB to
2.3 MB). Results from 1870 to 1995 are PDF only; by-elections have their own pages. None
of these are read.

**Terms: none found.** Read on 2026-10-03 before the module was built: the footer of every
page reads only "(c) 2026. All rights reserved."; the Website Information page covers
accuracy (printed copies prevail over the website), external links, official languages,
privacy and usability, and states no terms of use or licence for reuse. Nothing licenses
reuse. As for Saskatchewan, the absence of a licence is recorded in the
module docstring, in the module notes and on every Manitoba response (`provenance.limits`).

**How the files read.** The summary of votes received has one row per candidate. The
division name is on the first candidate's row only, except 2011 and 2016 (every row); in
1999 a bilingual division's second row holds its French name ("Brandon Est",
"Saint-Boniface"), and from 2003 the cell holds both names ("Brandon East / Brandon Est",
or split by a line break in 2019). The 2011 and 2016 header spells "Canidate"; 2023 adds
"Declined" and "Rejected" rows. Party labels vary ("NDP / NPD / NPD", "PC Manitoba",
"The Manitoba Greens", "MLP/PLM") and are reduced to one code. The summary of results gives
registered voters, ballots cast and rejected and declined ballots per division; its names
run words together in places ("BrandonWest", "St.Vital"), so names are matched on letters
and digits. The 1999 to 2007 summaries are .xlsx workbooks with an .xls name, and the 2019
summary and votes workbooks keep an earlier "Old" sheet before the final one.

The voting-area zips come in two shapes: one row per voting area and candidate (a single
workbook for 1999 and 2003, one per division for 2007) or one row per voting area with a
column per candidate headed "LAST, First (PARTY)" (a single .xls of one sheet per division
for 2011, one workbook per division for 2016, 2019 and 2023). The server answers byte ranges,
so one division's workbook is read from the zip directory without the rest. Two 2011 sheets
head both the number and the place column "Voting Area"; 2019 has a note row across the
vote columns; the 2023 workbooks name no voting place per area.

**Checks** (`scripts/smoke_test_elections_provincial.py mb`, run 2026-10-03): 57 winners in
every election and seats by party as sworn in: NDP 32, PC 24, Liberal 1 (1999); 35, 20, 2
(2003); 36, 19, 2 (2007); 37, 19, 1 (2011); PC 40, NDP 14, Liberal 3 (2016); 36, 18, 3
(2019); NDP 34, PC 22, Liberal 1 (2023). Valid votes: 493,534, 394,324, 418,390, 431,302,
437,248, 475,431 and 485,834. Summed over every division of every election, the voting
areas match the official division totals in 387 of 399; the others are Arthur-Virden,
Swan River and The Maples (2003), Elmwood, Gimli, Interlake, La Verendrye, Lac du Bonnet
and Pembina (2007), Dawson Trail and Tuxedo (2016) and St. Boniface (2019), where
the source's voting-area file itself differs. The voting-area response gives both sums and
says which is final.

## British Columbia lobbyists registry (Office of the Registrar of Lobbyists)

**Status:** Shipped 2026-10-02 as `modules/bc_lobbyists/` (5 tools:
`bc_lobbyists_search_registrations`, `bc_lobbyists_get_registration`,
`bc_lobbyists_search_activity_reports`, `bc_lobbyists_summarize_activity`,
`bc_lobbyists_list_codes`).

**Access and licence (checked live 2026-10-02).** The open data page on
lobbyistsregistrar.bc.ca
(`/the-registry/open-data/`) links two zips and two XLSX data dictionaries, all
at `/app/secure/orl/lrs/do/mssDtstRprt?file=...` (a plain GET answers 200
`application/octet-stream`; the session cookie is not needed):
`ORL_Registration_Data.zip` (28 MB, 16 CSVs, 260 MB unpacked, members dated
2026-09-20), `ORL_LAR_Data.zip` (5.5 MB, 5 CSVs, 39 MB unpacked),
`ORL_data_dictionary_registrations.xlsx` and `ORL_data_dictionary_LARs.xlsx`.
Updated monthly. Licence: Open Data Licence for the Office of the Registrar of
Lobbyists for British Columbia, version 1.0 (PDF under `/media/1285/`): worldwide,
royalty-free, perpetual, non-exclusive, commercial use included (terms 2 and 3);
attribution required, "Contains information licensed under the Open Data Licence
for the Office of the Registrar of Lobbyists for British Columbia." when the ORL
names none (term 4); term 6(a) grants no right to Personal Information (FOIPPA
Schedule 1). Nothing forbids automated access, so it is built; every result
carries the attribution.

**Personal Information.** FOIPPA's definition excludes "contact information"
(name, position or title, business address and telephone of a person in a business
capacity), so lobbyist, designated filer and office-holder names with titles and
organizations are kept: they are what a lobbying registry is for. Dropped, and
never read from the zip: street addresses (consultants often file from home:
`FILER_ADDRESS`, `FIRM_ADDRESS`, `CLIENT_ORG_ADDRESS`), telephone numbers,
political, sponsorship and recall contribution flags, `Registration_Gifts`
(named office holders with values), `Registration_PublicOffice` (a lobbyist's
earlier career), POH and exemption-decision fields, code-of-conduct rows,
beneficiaries (affiliate and coalition members, with addresses, may be people),
government funding, and the legacy `Registration_Target_Contacts` (94 MB) and
`Registration_Target_Agencies` (50 MB) files. A test builds zips holding all of
these and checks none reaches any result. Reading names and titles as contact information is a
judgement call; it is stated in the module docstring and
every result's `omitted` field.

**How the data reads.** UTF-8 with a byte order mark; absent values are the text
`null` (LAR_SPOH `BRANCH` is sometimes empty instead). Registrations are
versioned: 26,925 REG_IDs are versions, chained by `PREVIOUS_VERSION_REG_ID`;
the ones nobody names as a predecessor are the 6,661 current registrations
(1,265 active, 5,396 ended; a superseded version always has an end date). The
third number of `REG_NUM` counts versions, and the earliest start in a chain is
when the registration began. Lobbyists sit in separate consultant and in-house
files (98,791 in-house rows), topics repeat once per detail id, and ministries
are a comma-separated id list resolved through `BC_Public_Agencies` (409 entries).
Activity reports start 2020-05-04: 75,083 `LAR_Primary` rows are 49,586 reports
(one row per in-house lobbyist), 110,334 office-holder rows; the original of an
amended report is no longer in the file. `REG_TYPE` holds `Cons` or `Org` although
the dictionary says 1 and 3. "Member(s) of the BC Legislative Assembly" is a
ministry-level agency with the member named. The 2020 Act's subject matters (SM-xx,
56) and intended outcomes (BC-01 to BC-07, plus legacy IO-01 to IO-06) are the same
in both zips.

**Smoke test** (`scripts/smoke_test_bc_lobbyists.py`, run 2026-10-02, both zips
about 25 s): 469 active Health registrations (308 in-house, 161 consultant); BC
Dental Association is registration 9997-443-56; 1,187 activity reports naming the
Health ministry since 2025-01-01; the Member(s) of the Legislative Assembly (11,771
reports), Office of the Premier (4,929) and Health (3,838) are the most-named
agencies; Deputy Minister appears in 13,767 reports.

## BC Energy Regulator bulk files (IRIS)

**Status:** Shipped 2026-11-17 as `modules/bcer/` (8 tools, issue #250), approved by the
owner with the reuse terms unresolved.

**Access (checked live 2026-11-17).** The files sit under `https://iris.bcogc.ca/download/`
and answer HEAD, whole GET and 206 ranges without an account (Oracle HTTP Server, no
redirects, `Accept-Ranges: bytes`, `Last-Modified`, `ETag`); the directory listing itself is
403. The BCER Data Centre page (bc-er.ca/data-reports/data-centre/) no longer lists the file
links in its HTML on this date; the Legacy Well Lookup & Data Downloads page links an
application at reports.bc-er.ca/plogc/Ext_Accnt.Logon (a logon page, not opened: credentialed
reports are out of scope); BCER's own "Data Downloads"
system updates (Dec 2023, Jan 2024, Aug 2024) name `drill_csv.zip`, `hydraulic_fracture_csv.zip`
and their members. Files: `well_index.csv` (14.9 MB, 49,384 rows of 301 bytes for 39,964
wells, header on line 1, 25 columns with `Mode`, `Fluid` and `Oper` twice), `prod_csv.zip`
(124 MB: `zone_prd_1954_to_2006`, `_2007_to_2015`, `_2016_to_2024`, `_2025_to_present` and
`zone_prd.csv`, 3,077,888 rows, which the four period files add up to), `drill_csv.zip` (42
CSVs and a readme), `hydraulic_fracture_csv.zip`, `dir_survey_csv.zip` (2,039,621 stations),
`facindex.csv`, `facility_capacity.csv`, fixed-width `.txt` copies and three PDF indexes (listed,
not read). The hydraulic fracture zip also contains server files (logs, `prefs.ora`,
inventories): never read.

**Layout facts that mattered.** Every well-keyed table is sorted by well authorization number
(`Wa_num`, spelled five ways), and each row count equals BCER's readme count (for example
compl_wo 420,897, hydraulic_fracture 179,470): the scanner stops at the well's last row and
checks the order on every block. Coordinates in the wells table are DDMMSSss digits (49085314 is
49 deg 08' 53.14" N), not decimal millionths: checked against the UTM columns of the same rows.
The well index holds no operator: it comes from the wells table's `Oper Id` and `clients.csv`.
`Mode`/`Fluid`/`Oper` are the WMOD/WFLU/OPNT code tables of `codes.csv`. The "R" column is not
expanded by BCER. Only the 2025-and-later fracture stages carry saline and nonsaline fluid
pumped. Speed from a home line: about 2 to 3 MB/s per range request; one well's whole
production history (four members) reads about 1 MB when the well is early in the files.

**Terms (read 2026-11-17).** No licence is stated for these files. bc-er.ca/terms/ says the
material is owned by the Government of British Columbia and may not be reproduced or
redistributed without the Province's prior written permission; the BCER Open Data Licence
(based on OGL - BC) is stated only for the GIS Open Data Portal. Results carry
`commercial_use: unknown`, that text in `provenance.licence` and a caveat to check with BCER.
BCER could be asked in writing whether the files are under the Open Data Licence; a BC Data
Catalogue entry under OGL - BC would settle it.

## Permits, licences and inspections on provincial catalogues

Checked live 2026-10-27 with the municipal sweep (see
[municipal sources](municipal-sources.md#permits-licences-inspections-and-planning-applications)).

- British Columbia: BC Stats' "Building Permits (BPER)" dataset on catalogue.data.gov.bc.ca
  has DataStore CSVs of monthly permit values and units by municipality (total value
  `1e1faf36-6526-4f7c-8586-a01f3b2a56a5`, plus residential, industrial, commercial,
  institutional and unit files), Open Government Licence - British Columbia; read with
  `ckan_datastore_search`, and routed by `plan_query`'s building-permits topic.
  "Licensed Establishments in B.C." (liquor) is an HTML resource only.
- Quebec: MAPAQ's "Activités d'inspection des aliments : secteur de la vente au
  détail et de la restauration" (`3e7a2432-b533-4e8c-8ac0-143643412e5a`) gives monthly
  inspection counts by administrative region, CC BY 4.0; Laval's building permits are
  on Données Québec (`d4731ee2-b1e5-4a31-bc56-4e13115e74ef`).
- Nova Scotia (Socrata): "List of Licensed Food Establishments" (`2shh-dv8p`, last
  updated 2025-09-08) has facility, permit type and status, no inspection results;
  "Nova Scotia Fuel and Tobacco Permits and Licenses" (`cubf-mpxk`) exists.
- New Brunswick (Socrata): `hdpt-etmk` is StatCan's building permits for NB
  republished; use WDS table 34-10-0292 instead.
- Ontario: "Meat plant inspections" and "Dairy plant inspections" (OMAFRA) are on the
  Ontario catalogue; no restaurant inspection data (those are public health units').
- Alberta: the searches found publications (guides, director's orders), no permit or
  inspection records.

StatCan tables, verified with WDS `getCubeMetadata`: 34-10-0292 "Building permits, by
type of structure and type of work" is current (2018-01 to 2026-08, released
2026-10-14; Canada, provinces, territories and CMAs, 66 geographies; value, units
created, lost and demolished, number of permits; unadjusted and seasonally adjusted,
current and constant dollars). 34-10-0066 (2011-01 to 2023-10) and 34-10-0285
(2017-01 to 2025-03) are archived. CMHC starts are current in 34-10-0154 (CMAs,
monthly), 34-10-0156 (seasonally adjusted at annual rates) and 34-10-0148 (by type of
dwelling and market). Canadian Business Counts are a new table each half-year (newest
by CMA and census subdivision: 33-10-1176, June 2026).
