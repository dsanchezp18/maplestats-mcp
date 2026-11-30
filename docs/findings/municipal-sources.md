# Municipal sources

Findings moved from [`ROADMAP.md`](../ROADMAP.md) on 2026-09-25. Each section
records what was checked, against which live responses, and what the
module does about it. Dates are when a finding was confirmed; the
status in `ROADMAP.md` is the current one.

## Montreal

**Status:** Shipped.

donnees.montreal.ca, CKAN Action API: `ckan_*` (`portal="montreal"`), 9
tools (added `ckan_datastore_search` 2026-09-20; also added a
`datastore_active` field to `ResourceInfo`, which this module had never
tracked at all before). French-only — `lang` is a documented no-op.
Confirmed live its own error message for an unmatched DataStore resource is
in French ("Indisponible: Resource ... was not found."), mixed with the rest
of the message in English -- passed through as-is.

## Regina

**Status:** Shipped.

openregina.ca, CKAN Action API: `ckan_*` (`portal="regina"`), 10 tools
(search, dataset/organization/resource/license detail, tags, curated
thematic groups, and -- added 2026-09-20 -- `ckan_datastore_search`,
confirmed live against a real parking-violations resource with 16,340+
rows). English-only. 1,379 datasets. Unlike `ckan_bc`, `group_list` is
public here — no authentication workaround needed. `open.regina.ca` (the
city's own linked domain) did not resolve directly in this session;
`openregina.ca` is the confirmed-live canonical host.

## Vancouver

**Status:** Shipped.

opendata.vancouver.ca, Opendatasoft (Explore API V2):
`opendatasoft_vancouver_*`, 3 tools (dataset search, dataset detail with
fields/download links, direct record queries with ODSQL filtering/sorting).
The first Opendatasoft-platform source in this codebase — added a new
`shared/opendatasoft.py` adaptor rather than forcing it into the
CKAN/Socrata/ArcGIS shape. Confirmed live 2026-09-19: full-text search needs
ODSQL's `search(*, '...')` function — a bare `q=` catalog parameter is
silently ignored and returns the whole unfiltered catalogue instead of
erroring, so both the search and record-query client functions build that
clause internally.

`limit` is capped at 100 per request on both the catalog and records
endpoints; both share one error envelope (`{"error_code": ..., "message":
...}`) across a missing dataset (404), an out-of-range parameter (400), and
a malformed caller-supplied `where`/`order_by` clause (400). English-only.
200 datasets confirmed live.

## Markham

**Status:** Shipped.

data-markham.opendata.arcgis.com, ArcGIS Hub: `arcgis_hub_*`
(`portal="markham"`), 3 tools, same shape. Not part of a shared "York Region
cluster" instance — its own independent Hub deployment, confirmed live. Some
catalogue items' `properties.url` points at
`utility.arcgis.com/usrsvcs/servers/...` rather than an `*.arcgis.com` org
domain — still contains `/rest/services/` and is handled by the existing
generic client unchanged. English-only. 219 datasets confirmed live.

## Aurora

**Status:** Shipped.

town-of-aurora-data-hub-aurora.hub.arcgis.com (Town of Aurora, Ontario),
ArcGIS Hub: `arcgis_hub_*` (`portal="aurora"`), 3 tools, same shape. Not
part of a shared "York Region cluster" instance — its own independent Hub
deployment, confirmed live. **Real find while researching this row**: the
more obvious-looking domain `opendata-cityofaurora.hub.arcgis.com` is a
different, similarly-named city — its own licence text states it is hosted
by Esri "on behalf of Aurora, IL" (Aurora, Illinois) — confirmed live by
checking that domain's actual dataset content and coordinates before
shipping the wrong source.

English-only. 1 dataset confirmed live (a small catalogue).

## Durham Region

**Status:** Shipped.

opendata.durham.ca, ArcGIS Hub: `arcgis_hub_*` (`portal="durham"`), 3 tools,
same shape. **Found and fixed a real bug in the shared `default_layer_index`
helper (`shared/arcgis.py`) while shipping this row**: Durham's catalogue
items point at a specific layer (e.g. layer 129) of one large shared
`Durham_OpenData/MapServer` exposing 200+ layers, rather than at a
single-purpose service — the existing logic stripped that trailing layer id
and re-listed the service root, which would have silently returned an
unrelated layer (0, "ADDR_Durham") instead of the one the catalogue item
actually represents.

`default_layer_index` now returns a service url's own trailing numeric layer
id directly when present, before ever listing the root; this also benefits
every other ArcGIS Hub module already shipped, with no behavior change
confirmed for any of them (their fixtures/live services have no such
trailing digit). English-only. 229 datasets confirmed live.

opendata.durham.ca, ArcGIS Hub: `arcgis_hub_*` (`portal="durham"`), 3 tools,
same shape. **Found and fixed a real bug in the shared `default_layer_index`
helper (`shared/arcgis.py`) while shipping this row**: Durham's catalogue
items point …

## Waterloo Region

**Status:** Shipped.

rowopendata-rmw.opendata.arcgis.com (Region of Waterloo), ArcGIS Hub:
`arcgis_hub_*` (`portal="waterloo_region"`), 3 tools, same shape. Neither
`opendata.regionofwaterloo.ca` (does not resolve) nor the Region's own
"GeoHub" (`region-of-waterloo-geohub-rmw.hub.arcgis.com`, confirmed live to
carry almost no dataset-type content — 2 items total, both Hub pages) is the
real catalogue; `rowopendata-rmw` is. English-only. 358 datasets confirmed
live.

## Grande Prairie (County)

**Status:** Shipped.

county-of-grande-prairie-open-data-cogp.hub.arcgis.com, ArcGIS Hub:
`arcgis_hub_*` (`portal="grande_prairie_county"`), 3 tools, same shape,
self-hosted service domain (`opendataservices.countygp.ab.ca`) rather than
`*.arcgis.com`. **Real portal-side data-quality issue found while shipping
this row**: the "Fire Permit Zones" item's `properties.url` points at
`/arcgisadmin/rest/services/...`, which returns HTTP 500 on every request
(confirmed with multiple user agents) — every other item checked instead
uses a working `/arcgis/rest/services/...` path on the same domain, so this
is one mis-published item's metadata, not a client bug or a broken portal.

English-only. 25 datasets confirmed live.

county-of-grande-prairie-open-data-cogp.hub.arcgis.com, ArcGIS Hub:
`arcgis_hub_*` (`portal="grande_prairie_county"`), 3 tools, same shape,
self-hosted service domain (`opendataservices.countygp.ab.ca`) rather than
`*.arcgis.com`. **Real …

## Lethbridge

**Status:** Shipped.

opendata.lethbridge.ca (Lethbridge Open Data Catalogue), ArcGIS Hub:
`arcgis_hub_*` (`portal="lethbridge"`), 3 tools, same shape. Confirmed live
this deployment's catalogue items commonly point at a self-hosted
`gis.lethbridge.ca` MapServer with the item's own url already ending in a
specific layer/table digit — exercises the same trailing-layer-id resolution
path fixed for Durham Region. English-only. 24 datasets confirmed live.

## Edmonton Police Service

**Status:** Shipped.

Community Safety Data Portal feature services on services9.arcgis.com (EPS's
own ArcGIS Online org, found by resolving the Community Safety Map's item
ids), not in data.edmonton.ca. New module `modules/eps/` (`eps_*`, 3 tools:
list occurrences, grouped counts, last load date), reusing
`shared/arcgis.py`. Confirmed live 2026-09-22: the `EPS_OCC_30DAY` service
is misnamed and holds a rolling ~12 months (79,018 rows); a 2023-only
historic view holds 81,344 rows; nothing public covers 2024 to mid-September
2025.

Location is nearest intersection only.

## Edmonton Transit Service real-time

**Status:** Shipped.

gtfs.edmonton.ca GTFS-Realtime (protobuf): new module `modules/ets/`
(`ets_*`, 3 tools: vehicle positions, stop predictions, service alerts).
Adds the `gtfs-realtime-bindings` dependency (pulls in `protobuf`).
Confirmed live 2026-09-22: ~260 vehicles, ~1,200 trip updates, ~100 alerts;
trip updates carry ETS's per-stop `scheduled_time` and `trip_headsign`, and
keep already-served stops in the feed (filtered out by default). The static
schedule stays on data.edmonton.ca via `socrata_*`.

## Transit schedules (static GTFS)

**Status:** Shipped for the STM (buses), OC Transpo, Calgary Transit,
VIA Rail, GO Transit, UP Express and 12 BC Transit systems; TransLink not built.
The Toronto Transit Commission's own download was removed 2026-10-03 (not
available for automated access under its terms); Toronto is served from the
national database below.

New module `modules/transit/` (`transit_*`, 6 tools, one `agency` argument:
`transit_list_agencies`, `transit_get_feed_info`, `transit_search_routes`,
`transit_search_stops`, `transit_get_stop_departures`,
`transit_get_route_summary`). Nothing is stored: each zip's central
directory and small tables are read by HTTP range, and `stop_times.txt`
(14 to 71 MB compressed, 100 to 373 MB inflated) is streamed in 4 MB ranges,
inflated incrementally and filtered to the requested stop or trips, so memory
stays flat. Adding an agency is one entry in `constants.AGENCIES`.

Checked live 2026-10-01 (all answer 206 to a `Range` request without a key):

| Agency | Zip | Size | Licence and terms |
|---|---|---|---|
| Toronto Transit Commission | Removed 2026-10-03 | | Not available for automated access under its terms. The national database's copy is served instead (below). |
| STM | www.stm.info/sites/default/files/gtfs/gtfs_stm.zip | 43 MB | CC BY 4.0 per STM's "Terms of use for GTFS and API". The same page says "Metro schedules are for information purposes only ... and cannot be used to develop an application on metro schedules", so metro lines (route_type 1) are excluded from route and departure results; buses are included. |
| OC Transpo | oct-gtfs-emasagcnfmcgeham.z01.azurefd.net/public-access/GTFSExport.zip (OC Transpo's own host) | 45 MB | OC Transpo's developer terms say the data are "separately licensed under the City of Ottawa Open Data Terms of Use", a worldwide, royalty-free licence to use, modify and distribute "for any lawful purpose". The City catalogue still lists octranspo.com/files/google_transit.zip, which returns 404; the Azure host needs no key (only real-time needs an account). |
| Calgary Transit | data.calgary.ca/download/npk7-z3bj/application%2Fzip (redirects to a CDN) | 18 MB | Open Government Licence - City of Calgary v2.1 (the "Open Calgary Terms of Use"): use, copy, publish, distribute for any lawful purpose including commercial, with attribution. |

### Added 2026-10-02: VIA Rail, GO Transit, UP Express, BC Transit

Licences re-read live on 2026-10-02.

| Agency | Zip | Size | Licence and terms |
|---|---|---|---|
| VIA Rail | www.viarail.ca/sites/all/files/gtfs/viarail.zip (206 to ranges) | 1 MB | The developer page says "By downloading our GTFS data, you agree to be bound to the Open Government Licence - Canada version 2"; last updated 2026-08-17. |
| GO Transit | assets.metrolinx.com/raw/upload/Documents/Metrolinx/Open%20Data/GO-GTFS.zip (206 to ranges) | 19 MB | metrolinx.com/en/about-us/open-data: "made available under the Open Government Licence - Ontario - Metrolinx". The current link comes from gotransit.com/en/information-resources/software-developers. |
| UP Express | same folder, UP-GTFS.zip | 0.9 MB | Same licence and page as GO. Separate feed, so a separate agency (`up_express`). |
| BC Transit (12 systems) | bct.tmix.se/Tmix.Cap.TdExport.WebApi/gtfs/?operatorIds=N, the links on bctransit.com/open-data | 0.1 to 17 MB | Terms of Use (bctransit.com/open-data/terms-of-use/): "a limited, revocable and non-exclusive license to use, reproduce, and redistribute the Data", BC Transit must be named as the source, its domain name and trade-marks may not be used, no warranty. No registration or key. |

BC Transit operator ids (from the open-data page, each feed verified by its
route names): Victoria 48, Kelowna 47, Kamloops 46, Nanaimo 41, Prince George
22 (also Bulkley-Nechako), Fraser Valley 13 (Chilliwack, Hope, Agassiz-Harrison,
Central Fraser Valley), North Okanagan 14 (Vernon, Shuswap), Comox Valley 45,
Cowichan Valley 10, Campbell River 12, Squamish 43, Whistler 44. The page lists
about 25 distinct ids (35 to 40 communities); the other systems are one
`_bc_transit(...)` line each in `constants.py`.

Things that differ from the other agencies:

- **BC Transit has no HEAD and no byte ranges.** The host builds each zip on
  request (0.7 to 25 s; Victoria's 17 MB took 23 s), answers HEAD with 405 and
  ignores `Range`, so the module downloads the whole zip (bounded at 60 MB) and
  reads the tables and `stop_times.txt` from memory, using the same offsets as
  the range reader. The directory is cached ten minutes, so a first call to a
  system can take up to half a minute and later ones are instant.
  `transit_list_agencies` does not probe these hosts (it would trigger twelve
  builds); their `reachable` is null until a tool has fetched the feed.
- **bct.tmix.se** is the host bctransit.com/open-data links for "3rd party
  application development", and the terms grant a licence to reproduce and
  redistribute. The published link is downloaded on demand: one file per
  query, cached.
- BC Transit's zips have no `calendar.txt` (service comes from
  `calendar_dates.txt`) and every system's `agency.txt` says "BCTransit"; the
  system is identified only by the operator id.
- VIA Rail's files are Windows-1252, not UTF-8, so `gtfs.parse_table` falls
  back to cp1252 when UTF-8 decoding fails. VIA's times are local to each
  stop (`stop_timezone` in `stops.txt`), not to the agency's America/Toronto
  zone, and a route's short name is "VIA Rail" for all routes.

Smoke test (`scripts/smoke_test_transit.py`, live): every new agency passes
feed validity, route and stop search, a stop's departures, and a route's
trips-on-date equal to the trips found in the streamed `stop_times.txt`.
Victoria's route and stop counts and one stop's departure count (485) equal an
independent `zipfile` read of the same download.

**BC Transit real-time** was left out of this change and shipped on
2026-11-07 (see [BC Transit real-time](#bc-transit-real-time)). The open-data
page also links GTFS-RT for every system: `bct.tmix.se/gtfs-realtime/alerts.pb`, `tripupdates.pb` and
`vehiclepositions.pb`, each with `?operatorIds=N`. They answer 200 with
`application/x-protobuf` and no key (Victoria on 2026-10-02: alerts 8 KB,
vehicle positions 28 KB, trip updates 810 KB). Adding it is not a copy of the
`ets_*` pattern: that module is written for one agency's three fixed URLs and
a single timezone, so BC Transit needs the operator id as an argument, the
same system keys as the static agencies, and a decision on how to cache an
810 KB trip-updates feed per system. Left for a separate change.

### Added 2026-10-02: StatCan's Canadian Public Transit Network Database

Product 23-26-0003 (www150.statcan.gc.ca/n1/pub/23-26-0003/232600032025001-eng.htm),
produced by StatCan's Urban Data Lab; version 1.0 released 2025-01-31, corrected
2025-05-07 (custom ids in the GeoPackage, URL typos, two validation columns).
One 443,590,902-byte zip (`.../2025001/zip/canadian_public_transit_network_database.zip`,
206 to ranges), 286 entries: `gtfs/<custom_id>/gtfs.zip` for 138 feeds (393 MB
compressed in all, 0.004 to 78 MB each), `data_sources.csv`,
`validation_summary.csv`, two column-description CSVs, a metadata report PDF and
a 485 MB `stops_and_routes.gpkg` that this module does not read.

**Terms (read live 2026-10-02).** The product page: "The Canadian Public Transit
Network Database was produced by the Urban Data Lab at Statistics Canada and is
available under the Open Government License - Canada". The metadata report:
"The data are released under an Open Government Licence as supported by the
Directive on Open Government", and that data quality is "as is" with no fixes
applied. The Statistics Canada Open Licence (statcan.gc.ca/en/reference/licence)
grants a worldwide, royalty-free licence to "use, reproduce, publish, freely
distribute, or sell the Information" and requires the notice "Adapted from
Statistics Canada, name of product, reference date. This does not constitute an
endorsement by Statistics Canada of this product" on value-added products; it
also says "Intellectual property rights that third parties may have in the
Information shall remain their property". The Credits say the database rests on
organizations that "have either given permission to include their publicly
available data or directly provided their data for release as open data". So
the compilation is open for automated reuse with attribution, and each agency's
own licence stays in force: `data_sources.csv` records a `license_url` and an
`attribution` line per feed (OGL variants, CC BY 4.0, Données Québec, Metrolinx,
BC Transit, Trillium, several city licences), and every response carries both.
The module reads the `.zip` and sends at most one request every two seconds to
www150.statcan.gc.ca (the catalogue takes about six requests, a feed two to
six).

Left out by design: the 18 feeds that duplicate a live agency (STM, OC
Transpo, Calgary, VIA, GO, UP Express, 12 BC Transit systems) are listed with
status `overlaps_live` and refused with the live key; TransLink (same terms as
above, though StatCan's attribution says it is "provided by permission of
TransLink", a permission that does not clearly pass on to a public server);
and 14 feeds for which the database records neither a licence page nor an
attribution line (Aquabus, Denman Island, Gabriola, Hornby Island, West Coast
Trail Express, Medicine Hat, Miramichi, Midland, North Bay, Ontario Northland,
Quinte, Ride CK, MRC Haut-Saint-Laurent, Saint-Hyacinthe). That leaves 105
served: since 2026-10-03 this includes Toronto
(`national:toronto_transit_commission`, 24 MB compressed, Open Government
Licence - Toronto and its attribution line recorded), whose stop search and
departures were checked live that day.

Checked live 2026-10-02: all 104 served feeds were opened (feed info) with no
error and every one has stops, routes, trips and stop_times at the zip root; a
capped sample of eight (Barrie, Winnipeg, Halifax, Saskatoon, Edmonton,
Yellowknife, Whitehorse, exo L'Assomption) ran through every tool, each
route's trips on the date equal to the trips found in the streamed
stop_times, and Barrie's route and stop counts and its busiest stop's 633
departures equal an independent read (plain HTTP ranges, zlib, zipfile). One
request in the sweep stalled for 27 minutes (London Transit Commission, a 2 MB
member that then fetched in 1.4 s); retries are the shared six.

Quirks found live:

- A feed is a zip inside a deflated member, so it cannot be read by range:
  the member is fetched in 16 MB ranges, inflated into memory (bounded at 60 MB
  compressed and inflated; the largest served feed is 34 MB inflated) and then
  read through the same in-memory path as BC Transit. OC Transpo (99 MB
  inflated) would break that bound and is a live agency anyway.
- `data_sources.csv` is Windows-1252, not UTF-8, and a few attribution lines
  are already mojibake in the database itself (they are passed through).
- Service windows are old: nearly all end in 2025 (Yellowknife's in 2024), so
  "today" is outside them. The date check uses `feed_info.txt` when it has
  dates, otherwise the validator window from `validation_summary.csv` (Barrie,
  Saskatoon and Yellowknife have no `feed_info.txt` dates), and the error names
  the window.
- Zones: a province table gives a first guess, then the feed's own `agency.txt`
  `agency_timezone` is used (Saskatchewan keeps Regina time all year).
- `bc_ferries`, `roam_transit` and `t3_transit` come through Trillium Transit's
  maintenance terms of service; their licence page is recorded as such.

**TransLink (Metro Vancouver) is not built.** The zip itself
(gtfs-static.translink.ca/gtfs/google_transit.zip, 16 MB) is open and
range-readable, but the terms at
translink.ca/about-us/doing-business-with-translink/app-developer-resources/gtfs/gtfs-data
say: "You must provide TransLink sufficient information as TransLink may
request to identify you, your organization or company, who will be using the
Data, where it will be distributed and whether the use of the data is for
non-commercial or commercial purposes. TransLink reserves the right to impose
conditions or restrictions on your use of the Data." The licence is "limited,
revocable and non-exclusive", and the data must carry the legend "Route and
arrival data used in this product or service is provided by permission of
TransLink ...". A public server cannot identify its callers to TransLink or
promise their purpose, so the feed is left out until the operator has an
agreement with TransLink; then it is one entry in `constants.AGENCIES`.

Quirks found against the live feeds:

- Throughput differs: Calgary's CDN delivered about 330 KB/s, so its 13.5 MB
  `stop_times.txt` took about 40 s the first time; later calls for the same
  stop or route are cached for an hour.
- Calgary's zip has no `feed_info.txt` (no validity dates) and 521 routes
  with repeated short names, so a route number can need the `route_id`.
- STM and OC Transpo run trips past 24:00; the listing includes the previous
  service day's after-midnight trips and flags them.

## BC Transit real-time

Shipped 2026-11-07 as `modules/bc_transit/` (`bc_transit_*`, 3 tools). Feeds:
`https://bct.tmix.se/gtfs-realtime/{alerts,tripupdates,vehiclepositions}.pb?operatorIds=N`,
anonymous, `application/x-protobuf`, header GTFS-RT 1.0 `FULL_DATASET`.

**Terms (read 2026-11-07).** The feeds are linked from bctransit.com/open-data
under the same Open Data Terms of Use as the static zips: "a limited, revocable
and non-exclusive license to use, reproduce, and redistribute the Data", on
condition of indicating that BC Transit is the source and not using its domain
name or marks. No commercial restriction; `commercial_use` is `allowed`.

**What the live feeds hold (Victoria, operator 48, 2026-11-07 about 13:45 PT).**
26 alerts (5 KB), 126 vehicles (19 KB), 399 trip updates with 13,695 stop
updates (581 KB). All 12 static systems answer (Nanaimo 41, Kelowna 47,
Kamloops 46, Prince George 22, Fraser Valley 13, North Okanagan 14, Comox
Valley 45, Cowichan Valley 10, Campbell River 12, Squamish 43, Whistler 44),
trip feeds 14 to 150 KB.

- Route ids are `<short name>-<system suffix>` ("55-VIC"), the same ids as
  routes.txt; the tools accept "55" or "55-VIC". Stop ids equal stops.txt's
  `stop_id` and `stop_code` ("101567").
- 19 of 399 trips were `CANCELED`; each still lists its stops with predicted
  times, marked `SKIPPED`. The predictions tool keeps them, flagged, and counts
  them in `cancelled_trips`; `include_cancelled=false` drops them.
- Trips not yet started repeat the schedule (delay 0). Uncertainty is mostly 0
  even for running trips (route 55: delay 141 s, uncertainty 0).
- Alert headers are generic ("DETOUR"); the detail is in the description,
  English, with no language tag and CRLF line breaks (normalised to LF).
- Vehicles carry `occupancy_status`, `current_status` and `congestion_level`;
  vehicle id and label are the same number.

Smoke test (`scripts/smoke_test_bc_transit.py`, live 2026-11-07): every system's
three feeds read (Victoria 129 vehicles, 25 alerts; Whistler 11 vehicles, 1
alert); in Victoria the route filter returned the same count as a count over
the unfiltered feed (route 55: 2), and the stop filter returned only that stop.

## EPCOR Edmonton water quality

**Status:** Shipped.

New module `modules/epcor/` (`epcor_*`, 2 tools). Daily treated-water
readings come from the per-plant iframe
`apps.epcor.ca/DailyWaterQuality/Default.aspx?zone=ELS|Rossdale` (7 days,
year-less date labels), found 2026-09-22 by inspecting the page in a browser
-- the earlier "PDF-only" verdict was wrong. The report index parses ~246
PDF links from the live Water Quality Reports page because file names change
convention mid-2025 and include a typo.

2026-09-25: the report-PDF listing tool was removed (the server serves data,
not documents); `epcor_get_daily_water_quality` remains. New module
`modules/epcor/` (`epcor_*`, originally 2 tools). Daily treated-water
readings come from the per-plant iframe
`apps.epcor.ca/DailyWaterQuality/Default.aspx?zone=ELS|Rossdale` (7 days,
year-less date labels), found 2026-09-22 by inspecting …

## Edmonton-metro gaps

**Status:** Not shipped.

Re-checked 2026-09-27, unchanged: data.leduc.ca's Hub API lists one
Hub Page and no datasets; the "City of Spruce Grove Open Data" group is
invitation-only and empty to anonymous search; no Beaumont, Alberta or
Fort Saskatchewan open-data group exists.

Re-checked 2026-09-22 through ArcGIS Online group search: Leduc's Hub
(data.leduc.ca) holds only a Terms of Use page; Spruce Grove's open-data
group is empty; Fort Saskatchewan has none. The public "City of Beaumont
Open Data" feature services on services3.arcgis.com belong to Beaumont,
**California** (FEMA flood zones, neighbouring Banning/Calimesa) -- not
shipped; Beaumont, Alberta's own group is empty. Provincially published
datasets for these municipalities remain reachable via `ckan_*`
(`portal="ab"`).

## Cochrane

**Status:** Shipped (re-checked 2026-09-27).

Re-checked 2026-09-27: the Town of Cochrane's Hub site item ("Cochrane
GeoHub", org `M1SNYuFIW9v2gSO7`) now points at `geohub.cochrane.ca`, and
that domain's Hub Search API answers anonymously (29 datasets; all layers
tried answer queries). Added as `portal="cochrane"`, config-only. The old
`data-cochranegis.opendata.arcgis.com` still returns `GWM_0003` (HTTP
401/404), as before. Found by looking the org up through ArcGIS Online
(`cochranegis.maps.arcgis.com/sharing/rest/portals/self`, then a search
for its Hub Site Application items).

Layers there are often not layer 0 ("Parks" is layer 18), which exposed a
download-link bug affecting every portal; see "ArcGIS Hub download links"
below.

Earlier finding:

`data-cochranegis.opendata.arcgis.com` renders its public pages fine (HTTP
200) but its Hub Search API and DCAT feed both reject anonymous access
(`GWM_0003: You do not have permissions...`, HTTP 401/404) — confirmed live
with multiple user agents. The org's API access appears to require
authentication this server does not have; re-investigate only if that
changes.

## Okotoks

**Status:** Shipped (re-checked 2026-09-27).

Re-checked 2026-09-27: `okotoksmaps-okotoks.hub.arcgis.com` still answers
`GWM_0003`, but the town (org `Fl5sQFvYY7w7mPQj`) now runs "Okotoks Open
Data" at `maps-okotoks.hub.arcgis.com`, whose Hub API answers. That site
has no `dataset` collection (`/collections/dataset` is a 404 "Collection
with id \"dataset\" not found"); `/api/search/v1/collections` lists only
`all`, which holds 58 Feature Services, a Hub Page and the site itself. So
the portal is configured with `collection="all"` and
`default_item_type="Feature Service"`; the `type` filter works on `all`.
All 58 layers answer anonymous count queries; their ids are not 0
(Floodway is 35).

## Red Deer

**Status:** Shipped.

reddeer.opendata.arcgis.com (City of Red Deer AGOL org `8EWx42uKeMSu9Wcl`),
ArcGIS Hub: `arcgis_hub_*` (`portal="red_deer"`), config-only. ~170 items
confirmed live 2026-09-22; smoke test passed (search "trail", item detail,
feature queries on both an AGOL-hosted layer and a self-hosted
`arcgis.reddeer.ca` FeatureServer). Quirks: the city's curated
`data.reddeer.ca` is a bespoke ASP.NET catalogue (~22 datasets, no API) and
stays uncovered; `data-reddeer.opendata.arcgis.com` returns 401 (private org
id); the Hub mixes in orthophoto Image Services, duplicate-titled layers,
and many Survey123 `_form`/`_results` layers, so filter by `item_type` or
keyword.

## Surrey

**Status:** Shipped.

opendata-surrey.hub.arcgis.com (City of Surrey Open Data Catalog), ArcGIS
Hub: `arcgis_hub_*` (`portal="surrey"`), 3 tools, same shape. The city's
older CKAN-era URL, `data.surrey.ca`, now 301-redirects here — confirmed
live this is a full platform migration, not a parallel CKAN portal to also
cover.

## Halton Region

**Status:** Shipped via its municipalities (re-checked 2026-09-27).

Re-checked 2026-09-27: `opendata.halton.ca` and `data.halton.ca` still do
not resolve, `halton.ca/open-data` is a 404, and ArcGIS Online has no
Halton Region open-data group or Hub site. Three of the region's four
municipalities run Hub sites whose API answers, added config-only:

- Oakville: `portal-exploreoakville.opendata.arcgis.com`, "Town of
  Oakville Open Data Portal", 157 datasets (transit, budget results,
  citizen survey, energy use, infrastructure layers).
- Burlington: `navburl-burlington.opendata.arcgis.com`, "Navigate
  Burlington", 99 datasets (service business plans, facility energy,
  layers).
- Milton: `discover-milton.hub.arcgis.com`, "Discover the Town of
  Milton", 25 datasets. Its "Current Road Closures" layer can be empty.

Halton Hills (`tohhgis`) has no Hub site, only 7 loose public feature
services; not added. `plan_query` maps "Halton" to the three portals.

Earlier finding:

`opendata.halton.ca` does not resolve; no live Halton Region government
portal was found. Only a separate Conservation Halton ArcGIS Hub
(`conservationhalton-camaps.opendata.arcgis.com`) exists — confirmed live
this is a different body (a conservation authority, not the regional
government) and was not adopted as a substitute.

## Grande Prairie (City)

**Status:** Shipped.

opendata-cityofgp.hub.arcgis.com, ArcGIS Hub: `arcgis_hub_*`
(`portal="grande_prairie"`), 3 tools, same shape. Distinct government and
catalogue from the County of Grande Prairie below — confirmed live these are
two separate portals, not a split of one. English-only. 41 datasets
confirmed live.

## St. Albert

**Status:** Shipped.

data.stalbert.ca (City of St. Albert Open Data Portal), ArcGIS Hub:
`arcgis_hub_*` (`portal="st_albert"`), 3 tools, same shape.
`prd-stalbert.opendata.arcgis.com` is the same site under its raw Hub
subdomain — `data.stalbert.ca` is the confirmed-live canonical public alias,
used as `DOMAIN`. English-only. 34 datasets confirmed live.

## Edmonton Metropolitan Region Board

**Status:** Shipped.

emrgis.emrb.ca (EMRGIS, also served at
gis-capitalregion.opendata.arcgis.com), ArcGIS Hub: `arcgis_hub_*`
(`portal="emrb"`), config-only. 85 regional growth-plan datasets confirmed
live 2026-09-22; smoke test passed. An earlier check of emrb.ca's home page
found no data links -- the Hub lives on its own subdomain.

## ArcGIS Hub download links

Fixed 2026-09-27, found while adding Cochrane and Okotoks; it affected
every `arcgis_hub_*` portal. `arcgis_hub_get_dataset` built its
download links as `/api/download/v1/items/<id>/<fmt>?layers=0` from the
Hub item's id, and two things were wrong, both checked live:

- A layer-level item's Hub id is `<item id>_<layer id>` (Cochrane
  "Parks": `93d9602d6f7a40beae96106397ee3a83_18`; Ottawa items end in
  `_1`). The download API rejects it with HTTP 400 "itemId must match
  /^(?:(?![g-z])[a-z0-9])+$/". It wants the bare 32-character id.
- `layers` must be the layer's own id, not its position: Cochrane
  "Parks" (18) and Okotoks "Floodway" (35) answer `layers=0` with 404.

Links now use the bare id with the suffix's layer id, or, for an id
without a suffix, the service's first layer id (the same lookup
`query_feature_layer` uses, now cached for an hour). The live smoke test
now requests the csv link of the item it queried and expects HTTP 302
(redirect to the file) or 202 (export queued); all 37 portals with
working downloads pass. Red Deer's download API answers HTTP 500 "A
domain record with hostname = reddeer.opendata.arcgis.com does not
exist" for every item, and `hub.arcgis.com` only reports an export
"Pending" since 2024, so that portal is marked `downloads=False` and
returns no links; its layers remain queryable.

## Brampton, Kingston, Kelowna, Barrie, Burnaby, Fredericton, Greater Sudbury, Guelph

Added config-only on 2026-09-29 after a probe of guessed ArcGIS Hub domains
against `/api/search/v1/collections/dataset/items` (the older `/api/v3`
endpoint answers with the global ArcGIS count for any host, so it cannot
show whether a site exists). Datasets confirmed live: Brampton 352
(`geohub.brampton.ca`), Kingston 201 (`opendatakingston.cityofkingston.ca`),
Kelowna 133 (`opendata.kelowna.ca`), Barrie 113 (`opendata.barrie.ca`),
Burnaby 66 (`data.burnaby.ca`), Fredericton 66
(`data-fredericton.opendata.arcgis.com`), Greater Sudbury 50
(`opendata.greatersudbury.ca`), Guelph 41 (`explore.guelph.ca`). The smoke
test passed for all eight (search, detail, feature query, CSV link).
`plan_query` maps each city; Brampton now also lists the Peel portal.

Guessed domains that returned 401, 400, 404 or did not resolve (Richmond,
Vaughan, St. John's, Moncton, Nanaimo, Abbotsford, Delta, Whitehorse,
Thunder Bay, Coquitlam, Langley, Kamloops, Brantford, Whitby, Oshawa, New
Westminster, Saanich, Peterborough, Prince George, Niagara) are probably
wrong domains, not confirmed absences.

## Moncton, Abbotsford, Whitby, Oshawa, Niagara Falls, Niagara Region, St. Catharines, Thunder Bay, Peterborough, Coquitlam, Saanich, Kamloops, Prince George

Added config-only on 2026-09-29. The guessed domains of the previous batch were
wrong, so the real ones came from an ArcGIS Online search for public Hub Site
Applications titled with each city, then each was checked against
`/api/search/v1/collections/dataset/items` (a made-up host answers with no
count, a real one with `numberMatched`). Datasets confirmed live: Moncton 54
(`ouvert.moncton.ca`), Abbotsford 136 (`opendata-abbotsford.hub.arcgis.com`),
Whitby 19 (`geohub-whitby.hub.arcgis.com`), Oshawa 314
(`city-oshawa.opendata.arcgis.com`), Niagara Falls 301 (`open.niagarafalls.ca`),
Niagara Region 44 (`open.niagararegion.ca`), St. Catharines 12
(`st-catharines-open-data-2-stcatharines.hub.arcgis.com`), Thunder Bay 67
(`opendata.thunderbay.ca`), Peterborough 94 (`data-ptbo.opendata.arcgis.com`),
Coquitlam 27 (`data.coquitlam.ca`), Saanich 51
(`opendata-saanich.hub.arcgis.com`), Kamloops 156
(`mydata-kamloops.opendata.arcgis.com`), Prince George 175
(`data-cityofpg.opendata.arcgis.com`). The smoke test passed for twelve
(search, detail, feature query, CSV link). Oshawa passed search and detail, and
its one feature-layer query (a slow layer) timed out on two runs; another Oshawa
layer (drop-in program schedule) answers, and most of its 314 items are
CSV-only. The `/api/v3` endpoint answers with the global ArcGIS count for any
host, so it cannot show whether a site exists.

Not shipped: Langley (the site answers but the Hub search API returns no
count), Richmond BC, Vaughan, Richmond Hill, Nanaimo, North Vancouver, St.
John's, Sault Ste. Marie, Wood Buffalo, Charlottetown, Whitehorse and
Yellowknife (no public Hub site found by that search; several use other
platforms). Not yet re-checked by another route.

## Police and conservation authority portals (Toronto and Ottawa police, six Ontario conservation authorities)

Added config-only on 2026-09-30, together with the Ontario GeoHub (a provincial
geospatial hub, 242 datasets, `ontariogeohub-lio.opendata.arcgis.com`) and
Parks Canada (`data-apca.opendata.arcgis.com`, 25 datasets). Found by an
ArcGIS Online search for public Hub Site Applications (the keyword "police"
alone returned only United States agencies), then confirmed by the Hub
`numberMatched`: Toronto Police Public Safety Data Portal 71
(`data.torontopolice.on.ca`; the older `torontops.hub.arcgis.com` lists 111
items, mostly map layers, and has the same shootings and neighbourhood crime
rate datasets), Ottawa Police 98 items but only the `all` collection (13
feature layers, so searches default to Feature Service, as for Okotoks),
Conservation Halton 36, Credit Valley Conservation 2, Niagara Peninsula 31,
Hamilton 31, Central Lake Ontario 27 and Quinte 14. The smoke test passed for
all ten.

Not added: a search hit named "Conservation Open Data" is the California
Department of Conservation. Peel, Halton, York, Durham, Waterloo, London,
Hamilton, Calgary, Saskatoon, Winnipeg, Halifax and Vancouver police sites
were probed (several guessed domains) and none answered; Calgary and Winnipeg
police data already sit on their cities' Socrata portals. Other conservation
authorities (Grand River, Toronto and Region, Lake Simcoe, Rideau Valley and
others) did not turn up a public Hub site in that search.

## More municipal portals, rechecked 2026-10-02

Method: an ArcGIS Online search for public Hub Site Applications titled with each
city (also Web Mapping Applications and Feature Services for the named targets),
web searches for each target's own open-data page, then for every host found
`/api/search/v1/collections/dataset/items` (a real Hub answers with
`numberMatched`), and the licence text on
sampled items and on the city's terms page. Added config-only; the Hub smoke
test (search, detail, feature query, CSV link, error paths) passed for all
twelve. Penticton's CSV link answered HTTP 400 once for one layer and 302 on
the rerun, so treat its download links as occasionally flaky.

Added (datasets, licence):

- Delta, `opendata-deltabc.hub.arcgis.com` (16): Open Government Licence; the
  city moved to this ArcGIS Hub from its older catalogue in January 2026.
- Yellowknife, `opendata.yellowknife.ca` (6): the city's Open Data Licence v1
  allows commercial reuse with attribution. Portal is a classic Hub Open Data
  site.
- Cambridge ON, `opendata-cityofcambridge.hub.arcgis.com` (48): Open Data
  Licence v2.1, commercial reuse with attribution. A second site,
  `data-cityofcambridge.opendata.arcgis.com` (425), is a personal-account site
  using Region of Waterloo licence text, so it was not used.
- Maple Ridge, `gis-mapleridge.opendata.arcgis.com` (61): Open Government
  Licence. `opengov2-mapleridge.opendata.arcgis.com` (88) is a second site.
- Pickering, `data-cityofpickering.hub.arcgis.com` (268): City of Pickering
  Open Data Licence v1 (commercial reuse); many items are Central Lake Ontario
  Conservation layers under that authority's own licence.
- Sarnia (14), Saint John NB `catalogue-saintjohn.opendata.arcgis.com` (233,
  bilingual titles), Port Moody `data.portmoody.ca` (104), White Rock
  `data.whiterockcity.ca` (59), Penticton `open.penticton.ca` (136),
  Orangeville (18), Canmore (19): each has an Open Government Licence style
  licence that permits reuse.

Not added:

- Richmond BC, Vaughan, Richmond Hill, North Vancouver (city), St. John's,
  Sault Ste. Marie, Wood Buffalo, Charlottetown: not found. No Hub Site
  Application, web page or guessed domain (`opendata.<city>`, `data-<city>.
  opendata.arcgis.com`, 401, 400 or no DNS) turned up a public portal. The
  ArcGIS Online hits for "Richmond" are Richmond, Virginia.
- Nanaimo, Whitehorse and the District of North Vancouver: rechecked
  2026-11-07, see the next section (Nanaimo added).
- Langley (City): `data-langleycity.opendata.arcgis.com` answers 404 on the
  search API; unchanged from the earlier finding.
- Belleville (43 datasets): the item licence limits use to personal,
  non-commercial purposes. Terms.
- Welland (32): the licence points to a terms-of-use page that is rendered by
  JavaScript, so its text could not be verified. Terms.
- Drummondville (6), Caledon (5), Haldimand (10), Cobourg (13), Edmundston (18),
  Chatham-Kent (11 and a 100-item census site), Fort St. John (55): small
  catalogues or no licence stated; not added, could be revisited.
- Corner Brook, Brantford, Innisfil, Scugog, Campbell River: the site found
  answered 404, 401 or 400 on the search API. Clarington and North Bay's
  `explore.northbay.ca` and Leduc's `data.leduc.ca` answer but list no
  datasets in the dataset collection.
- Hamilton stays out (blocks automated requests, see the roadmap).

## City of Waterloo, New Westminster and Niagara Open Data (2026-11-03)

Checked live 2026-11-03, together with the Saskatchewan GeoHub (see
[provincial sources](provincial-sources.md#saskatchewan)) and Hamilton (still
blocked, see the roadmap). The portal URLs came from a list in a third-party
project; each was checked here against the portal itself.

- **City of Waterloo**, `data.waterloo.ca` (`portal="waterloo"`): the Hub
  domain record names the City of Waterloo (org `ZpeBVw5o1kjit7LT`), not the
  Region, whose portal stays `waterloo_region`. The dataset collection lists
  435 items, but only 129 are the City's (owner `OpenData_Waterloo`); the site
  also shows 133 Kitchener, 120 Region of Waterloo and 53 Cambridge items, under
  those publishers' own licences. The City's items have an empty licence field;
  the site's licence page (`/pages/open-data-licence`, read through the page's
  ArcGIS item) is the Waterloo Open Data User Licence, adapted from the UK Open
  Government Licence: "use the Information commercially", attribution optional
  ("Contains information provided by the City of Waterloo under licence").
  Smoke test passed (search, detail, CSV link, feature query).
- **New Westminster**, `opendata.newwestcity.ca` (`portal="new_westminster"`):
  the Hub site `36d443e65b7941759929ebf555059d03`, also reachable at its older
  address `data-60320-newwestcity.opendata.arcgis.com` (the one the DCAT feed
  of the third-party project used). Only the `all` collection exists: 169 items
  (98 Feature Services, 40 Excel files, PDFs, apps), so searches default to
  Feature Service. Terms of use (`/pages/terms-of-use`): Open Government
  Licence - City of New Westminster v1.0, derived from OGL-BC 2.0, "including
  for commercial purposes", attribution "Contains information licenced under
  the Open Government Licence - City of New Westminster." 142 items state it;
  19 state no licence. Smoke test passed (search, detail, download links,
  feature query).
- **Niagara Open Data**, `niagaraopendata.ca` (CKAN, per its pages and the CKAN
  ecosystem listing): not added. Every request from this environment, the API
  (`/api/3/action/status_show`, `package_search`), the home page and
  `/robots.txt` alike, answered a Cloudflare challenge (HTTP 403 "Just a
  moment"); a fetch from a second network answered 403 too. Neither the API
  nor the licence page (`/pages/open-government-license-2-0-niagara-region`,
  Open Government Licence 2.0 - Niagara Region per search results) could be
  read. It would sit beside, not replace, the covered ArcGIS Hub portal
  `niagara_region` (`open.niagararegion.ca`).

  Rechecked 2026-11-08 and added as `ckan_*` `portal="niagara"`. The API
  answered JSON to `status_show`, `package_search`, `package_list` and
  `organization_list` 20 times out of 20 over about two and a half minutes,
  then to `package_show`, `license_list`, `tag_list` and `datastore_search`
  (2,500 rows of Niagara Weather Information Systems data). CKAN 2.9.9 with
  `ontario_theme`, `scheming_datasets`, `fluent` and `datastore`. 546
  datasets from 11 organizations; package id and name differ; the one
  group, "key-thing", holds no datasets, so groups are off. The licence page
  is OGL-Canada 2.0 with Niagara Region named (commercial use allowed,
  attribution "Contains information licensed under the Open Government
  Licence - Niagara Region"); each municipality has its own OGL 2.0 page.
  The terms of use cover privacy and user content and set no limit on
  automated access; robots.txt is CKAN's default (`Disallow: /api/` for
  crawlers, as on every other covered CKAN portal) plus a list of named
  bots. Smoke test passed.

## Permits, licences, inspections and planning applications

Checked live 2026-10-27, for the backlog items "permits and licensing data" and
"inspections, procurement, planning and regulatory filings". No new module or portal:
cities publish these records as ordinary datasets on the portal families already
covered, and the generic readers (`socrata_query_dataset_rows`,
`arcgis_hub_query_feature_layer`, `ckan_datastore_search`, `ckan_read_resource`,
`opendatasoft_vancouver_query_records`) read every one listed below. What was missing
was routing: `plan_query` now has four topics (`building_permits`,
`business_licences`, `food_inspections`, `planning_applications`, English and French)
whose steps name the dataset to read, and the step for a city moves first when the
question names it.

Method: each family's search tool on every large covered portal (Calgary, Edmonton,
Winnipeg, Nova Scotia, New Brunswick; Ottawa, Halifax, Saskatoon, Surrey, Victoria,
Mississauga, London, Kitchener, Windsor, Brampton, Markham, Kelowna, Burnaby, Guelph,
Oakville, Barrie, Kingston, Peel, York, Durham, Waterloo Region, Metro Vancouver,
Fredericton, Moncton, Saint John; the federal, Ontario, BC, Alberta, Quebec, Montreal,
Toronto, Regina, Yukon and NWT CKAN catalogues; Vancouver) with "building permits",
"permit", "business licence", "food inspection", "inspection", "development
application" and "planning application" (and French terms on the Quebec catalogues),
then one row read from each dataset kept.

Read and routed (portal, id, what it holds):

| Domain | City | Portal and id | Notes |
|---|---|---|---|
| Building permits | Calgary | `calgary` `c2es-76ed` | Updated daily; `8ced-xbvn` building inspection results, `tg24-jt7r`/`5pvv-k7hn`/`cdrc-r4u8` gas, plumbing and HVAC permits |
| | Edmonton | `edmonton` `24uj-dj8v` | General building permits from 2009, with construction value and units added |
| | Winnipeg | `winnipeg` `it4w-cpf4` | Detailed permits; `p5sy-gt7y` aggregates, several processing-time tables |
| | Vancouver | `issued-building-permits` | 52,487 records; project value, type of work, contractor |
| | Toronto | `toronto` resources `6d0229af-…` (active), `a96c0ba4-…` (cleared since 2017) | DataStore rows read; files not (Toronto's robots.txt) |
| | Montreal | `montreal` `5232a72d-235a-48eb-ae20-bb9d501300ad` | Construction, alteration and demolition permits; CC BY 4.0 |
| | Laval | `qc` `d4731ee2-b1e5-4a31-bc56-4e13115e74ef` | From 1991; CC BY 4.0 |
| | Regina | `regina` `dcea70fc-87dd-4e04-bc34-b3ce6580daac` | One XLSX a year (2020-2026), read with `ckan_read_resource` |
| | Halifax | `halifax` `6cef25e4172e4466a1eb8d3fd794f571` | PPL&C permits; `9acb26e369fe4892b759f336863521e8` inspections |
| | Surrey | `surrey` `f3ec200f59a342e38c52248f07fe610d` | Issued permits with construction value |
| | Victoria | `victoria` `5a2c28fdaccc4ebcb0ad5bcac8d0e469` (2016-2025), `b4db2c27a1d14d59a7d7901ba77f16ce` (last 365 days) | One rolling 10-year layer per year; the "since 1994" item is a CSV with no layer to query |
| | Mississauga, Brampton, Kitchener, Kingston, Barrie | `978ce8c2…`, `f1c647c6…`, `9093dbbc…`, `df21b0d5…`, `2a33295b…` | Permit layers; Peel's `20d21f30…` is a quarterly summary by municipality |
| Business licences | Calgary, Edmonton, Winnipeg | `vdjc-pybd`, `qhi4-bdpu`, `d5k3-sfzx` | Edmonton also has `jvdw-3ymk` alcohol sales licences |
| | Vancouver | `business-licences` (from 2024), `business-licences-2013-to-2024`, `business-licences-1997-to-2012` | |
| | Toronto | `toronto` `169e90ba-3ae0-43dd-8b2f-919e87002f50` | Municipal Licensing and Standards |
| | Victoria, Kelowna, Burnaby | `25883649…`, `b4699cd3…`, `d4de3afb…` | Mississauga publishes licensed eateries only (`c10a6493…`) |
| Food inspections | Toronto | `toronto` `75dbb3ff-8281-4f03-9de2-bd1214761302` (DineSafe) | Answered HTTP 500 on every try on 2026-10-27 (502 on the last), while the city's other DataStore tables answered 200; a `package_search` for "dinesafe" also answered 500. Rechecked later the same day: still 502 on three tries; `package_show` lists it as the only DataStore-active DineSafe resource |
| | Montreal | `montreal` `7f939a08-…` (offenders and fines), `28a4957d-…` (establishments) | CC BY 4.0 |
| | Quebec | `qc` `3e7a2432-b533-4e8c-8ac0-143643412e5a` | MAPAQ monthly counts by region (retail and restaurants), not per establishment |
| | Surrey | `surrey` `320cec8503034bb997d8f6e57690dd5d` | Fraser Health inspection reports (date, type, critical and non-critical counts, violations, hazard rating); `7901c9e7…` names the restaurants |
| | Waterloo Region | `waterloo_region` `61a7a8d8775e4da381d9718658c0d842` | Facility list only; the MapServer has no results table |
| | Edmonton, Winnipeg, Nova Scotia | `45hm-rte9`, `fxcw-yyy2`, `2shh-dv8p` | Stale or partial: AHS facility list with inspection counts and links (last updated 2019), Manitoba closures and convictions (2020), Nova Scotia licensed food establishments without results |
| Planning applications | Calgary | `6933-unw5` development permits, `33vi-ew4s` land use redesignations | |
| | Edmonton, Winnipeg | `2ccn-pwtu` development permits; `wbyv-ks6y` monthly counts | |
| | Toronto | `toronto` `8907d8ed-c515-4ce9-b674-9f8c6eefcf0d` | |
| | Halifax | `9a411eae…` planning, `e0279bb3…` subdivision applications | |
| | Mississauga, Kitchener, Kingston, Barrie, Brampton, York Region (Markham) | `57428795…`, `b7e2f8fe…`, `c2296d77…`, `5f3a8172…`, `63c2acba…` (site plans), `2ea06170…` | Mostly active applications only |
| | Surrey, Victoria | `93c52bde…`, `9a246b2b…` | |
| | Vancouver | `city-projects-package-site` | Titles and links only |

Gaps and awkward spots:

- Ottawa's Hub (open.ottawa.ca) has no permit, licence or development-application
  dataset ("building permits" matches only a ward population layer); Saskatoon's
  ten datasets include none either. StatCan table 34-10-0292 has rows for both CMAs.
  London, Windsor, Guelph, Oakville (only road and site-alteration permits) and Markham
  (beyond York Region's application layer) have no permit records found.
- Montreal publishes no business-licence register and no development-application
  dataset; a search of Données Québec for business licences found none either.
- `search_tools` does not find these through plain questions: "restaurant
  inspection results", "business licence records", "development applications
  Mississauga" and "rezoning applications" return no portal tool in the top five
  (2026-10-27), because the four family search tools' docstrings carry none of these
  words; city-named French questions ("permis de construction Montréal",
  "inspections des restaurants Montréal") do reach `ckan_search_datasets`. Adding the
  words to those docstrings is left to the search work; `plan_query` routes them now.
- Vancouver's catalogue search ranks poorly for these: "development" and "rezoning"
  do not return `city-projects-package-site` (only "city project" does).
- Hub keyword search is literal: Halifax matches "license" and "licence" differently,
  and London's "licence" finds nothing.
- Victoria's permit and licence layers include applicant contact fields (name,
  phone, email) as published by the city.

Restaurant inspection systems outside the portals (checked 2026-10-27): Ottawa Public
Health (inspections.ottawapublichealth.ca, a JavaScript portal), Alberta Health
Services (ephisahs.microsoftcrmportals.com, linked from Edmonton's dataset) and Island
Health (inspections.myhealthdepartment.com, whose robots.txt answers 403) show
results only in web viewers; no open-data release, licence or API was found, so they
are not built. The inspection-report addresses tried for Vancouver Coastal Health and
Interior Health answered 404 and were not pursued further. Fraser Health's data reach the server only through Surrey's portal.

Procurement and regulatory filings: CanadaBuys stays removed (terms, see
[specialized federal sources](specialized-federal-sources.md#canadabuys-pspc-procurement)).
Regulatory filings already have their own modules (CER, AER, OEB, CFIA, the Canada
Gazette); no municipal portal holds a filings register worth routing.

## Nanaimo, Whitehorse and District of North Vancouver (2026-11-07)

Rechecked from the "Open candidates" row of the roadmap: platform first, then
licence.

**Nanaimo: added** as `arcgis_hub_*` (`portal="nanaimo"`). `data.nanaimo.ca`
now redirects to nanaimo.ca's Maps & Data page, and its GIS Downloads page
redirects to `gisdata.nanaimo.ca`, an ArcGIS Hub site ("GIS Open Data
Portal", org id D2GiQOd2jzaj2Pzh). The Hub Search API has no `dataset`
collection; `all` holds 97 items: 86 Feature Services (owner
open.data_cityofnanaimo), 6 PDFs, 3 Experience Builder apps, a Hub page and a
scene package, so searches default to Feature Service, as for New
Westminster. 85 of the Feature Services' licence fields link the Open Data
Catalogue Licence page, which publishes the Open Government Licence - Nanaimo:
OGL-BC 2.0 with the City in place of the Province, "including for commercial
purposes", attribution "Contains information licenced under the Open
Government Licence - Nanaimo." Smoke test passed: search ("water", 11),
detail, CSV, shapefile and GeoJSON links (302) and KML and file geodatabase
(202), feature query.

**Whitehorse: not built (terms).** `data.whitehorse.ca` and the
`gisext.whitehorse.ca` it points to both answered with a "Scheduled
Maintenance" page on 2026-11-07, and www.whitehorse.ca answered HTTP 403. The
Internet Archive copy of data.whitehorse.ca from 2026-08-14 shows a static
folder listing (99 zip, 92 DWG, 90 KML files, aerial imagery, two Excel
files), no API, and the City's Terms of Use: Whitehorse Open Data "is intended
for the User's own internal business and personal purpose" and may not be
reproduced, published or disseminated "for commercial purposes, without the
prior written consent of the City of Whitehorse." A public server cannot meet
that for its callers. Yukon-wide data from the Yukon Bureau of Statistics and
open.yukon.ca are already covered (`yukon_stats_`, `ckan_` with `portal="yt"`).

**District of North Vancouver: not built (needs its own adaptor).** GEOweb
(`geoweb.dnv.org/data`) lists 140 datasets, each a set of zipped files under
`/Products/Data/<format>/<name>_<format>.zip` (CSV, DWG, shapefile, ASCII grid
and others) with a `metadata.php?dataset=<name>` page. The licence is fine: the
Open Government Licence - North Vancouver, OGL-BC 2.0 with the District in
place of the Province, commercial use allowed with the attribution "Contains
information licensed under the Open Government Licence - North Vancouver."
But there is no Hub, CKAN, Socrata or Opendatasoft catalogue. The ArcGIS Server
behind GEOweb (`geoweb.dnv.org/arcgis/rest/services`, version 11.1, folders
Cityworks, Fire, Hosted, MobileApps, Utilities) answers, but it is a service
directory without a search API, and `arcgis_hub_*` reads through the Hub Search
API. Wrapping GEOweb would mean a new module that parses the data page, reads
the metadata pages and opens the zipped CSVs. Left as an open candidate.

## City of Toronto curated tools

Checked 2026-11-08 against `ckan0.cf.opendata.inter.prod-toronto.ca`, the
Action API host behind open.toronto.ca.

**Terms.** The Open Government Licence – Toronto
(https://open.toronto.ca/open-data-licence/) is OGL-Ontario 1.0 with the City
in place of the Province. It grants "a worldwide, royalty-free, perpetual,
non-exclusive licence to use the Information, including for commercial
purposes", with the attribution "Contains information licensed under the Open
Government Licence – Toronto." It says nothing about how the data may be
fetched. The open.toronto.ca site has no separate terms-of-use page (the
`/terms-of-use/` path is a 404), and its own robots.txt only disallows
`/wp-admin/`. The CKAN host's robots.txt, for `User-agent: *`:

```text
# disallow dataset download URLs
Disallow: /dataset/*/resource/*/download/*
# allow map iframe and explore interface URLs
Allow: /dataset/*/resource/*/view/*
# allow api requests
Allow: /api/
```

Every file on the portal sits under the disallowed path (`resource_show`
for the TTC's complete GTFS, the 2026 311 requests and the 2021
neighbourhood profiles all return `/dataset/<id>/resource/<id>/download/...`),
so `ckan_read_resource` keeps refusing Toronto. DataStore reads go through
`/api/3/action/datastore_search`, which robots.txt allows. The one tension:
each dataset page's "For Developers" tab (`page-dataset.js`) gives Python
that calls `/datastore/dump/<id>` and, for a file, says "From here, you can
use the 'url' attribute to download this file", and its R snippet uses
`opendatatoronto::get_resource()`, which downloads files too. The City has
not said whether a single file download on a user's request is acceptable;
the refusal stays until it says otherwise.

**Datasets** (the ones ReyemTech's mcp-canada exposes, plus DineSafe):

| Dataset | DataStore table | Built |
|---|---|---|
| Neighbourhood Profiles | 2016, 2011, 2006, 2001 (140-neighbourhood model): `7f8eee5e-…`, `9a9e9cf1-…`, `5bbad0da-…`, `90787000-…`; 2021 (158 model) is an XLSX only | `toronto_get_neighbourhood_profile` for the four DataStore years |
| Apartment Building Evaluations (RentSafeTO) | "2023 - current" `244f7a02-…` (7,151 evaluations, 3,608 buildings); "Pre-2023" `b987be09-…` | `toronto_get_apartment_evaluations`, `toronto_summarize_apartment_scores` (2023 on) |
| Short Term Rentals Registration | `f4659cc1-…` (8,620 rows) | `toronto_summarize_short_term_rentals` (counts only) |
| DineSafe | `75dbb3ff-…` (126,282 rows from 2023-11-10) | `toronto_search_dinesafe` |
| Elected Officials' Contact Information | 2022-2026 `16d6b1b3-…` (mayor and 25 councillors); 2018-2022 `ef3023ae-…` | `toronto_get_councillors` (2022-2026), added 2026-11-18 |
| City Wards | 25-ward model `7672dac5-…` (GeoJSON text per ward) | `toronto_get_ward_neighbourhoods`, `toronto_get_ward_profile` |
| Neighbourhoods | 140 model "historical 140" `7d3ae06b-…`, 158 model `5e6095fc-…` | the same two tools |
| Ward Profiles (25-Ward Model) | none: XLSX only (2011-2021 census by ward) | Not built (files) |
| 311 Service Requests – Customer Initiated | none: one ZIP per year, 2010 to 2026 | Not built (files) |
| TTC Routes and Schedules / Merged GTFS | none: ZIPs | Not built (files); the TTC feed stays in `transit_*` from StatCan's national database |

Quirks the client handles: the 2016 profile names its label column
"Characteristic" and keeps a "Data Source" column, the older years call it
"Attribute"; 2016 values are text with thousands separators ("525,835"),
older ones numbers; leading spaces in a label mark its level ("  Renter").
RentSafeTO values are text except YEAR BUILT, YEAR EVALUATED and NO OF
AREAS EVALUATED; one YEAR EVALUATED is 202510 (the date column is used
instead) and one score is "81.1". 149 RentSafeTO buildings have no
coordinates. DineSafe's address carries the word "None" where the unit is
empty, and `q` accepts a JSON object for a per-column full-text search
(`{"estName": "pizza"}`). Short-term rental rows hold the operator's
registration number and street address; the tool counts them and returns
neither.

Added 2026-11-18, confirmed live: the council table writes the literal text
"None" for an empty cell (the mayor's District ID, most "Personal Website"
cells), District ID is "1".."25" unpadded while RentSafeTO pads wards to
"01".."25"; the ward and neighbourhood tables keep each boundary as GeoJSON
text in a `geometry` column (WGS84), about 1 MB for the 25 wards and 1.7 MB
for the 140 neighbourhoods; the 140 model's AREA_NAME ends in its number
("Brookhaven-Amesbury (30)"), the 158 model's does not. Overlaps are measured
by scanlines (`toronto/geometry.py`, no GIS library): the 25 wards sum to
641.6 km² and every ward's neighbourhood shares sum to 1. The ward profile tool
(`toronto_get_ward_profile`) joins five tables; worked example in
`docs/examples/toronto/ward_profile.md`. `toronto_compare_neighbourhoods`
reads one profile row for all 140 neighbourhoods (the 2016 renter share is
"Renter" over its parent row, "Total - Private households by tenure - 25%
sample data"; 2006 labels it "Rented").

Smoke test (`scripts/smoke_test_toronto.py`) passed 2026-11-08: Annex renters
2016 (9,870), Regent Park in 2011, 2006 and 2001, 3,608 buildings in 25
wards (mean 90.87, lowest 45), 8,620 rental registrations in 25 wards,
538 DineSafe closure rows.
