"""The agencies of the transit_rt family: feeds, licence, time zone, quirks.

Every licence below was read on its publisher's page on 2026-11-29, and each
page links the real-time feeds it covers. Adding an agency means finding the
same two things first; a feed that answers without a published licence stays
out (see the module docstring).
"""

from __future__ import annotations

from dataclasses import dataclass

SOURCE = "transit_rt"

FEED_KINDS = ("vehicles", "trip_updates", "alerts")


@dataclass(frozen=True)
class System:
    key: str
    name: str
    city: str
    province: str
    timezone: str
    # One feed kind may be split over several URLs (Grand River: bus and rail).
    feeds: dict[str, tuple[str, ...]]
    source_page: str
    licence_name: str
    licence_url: str
    licence: str
    licence_fr: str
    # The only hosts a request for this system's feeds may go to. Every hop of a
    # redirect is checked against this list before it is requested, so a feed URL
    # cannot send the client to a host the publisher never named.
    hosts: tuple[str, ...]
    notes: str = ""
    notes_fr: str = ""
    # Calgary's vehicle feed has no route id; the trip updates feed has it.
    routes_from_trip_updates: bool = False
    # Names of the parts a feed kind is split over, in URL order (Grand River: bus,
    # then ION light rail). Used to name the part that failed when the others answered.
    feed_parts: tuple[str, ...] = ()


_CALGARY = "https://data.calgary.ca/download"
_GRT = "https://webapps.regionofwaterloo.ca/api/grt-routes/api"
_DURHAM = "https://drtonline.durhamregiontransit.com/gtfsrealtime"
_HALIFAX = "https://gtfs.halifax.ca/realtime"
_KINGSTON = "https://api.cityofkingston.ca/gtfs-realtime"

# Pauses before each re-read of a feed that came back empty or partial (see
# client._fetch_one): 7 s in all, within the tool time budget.
BAD_FEED_RETRY_PAUSES: tuple[float, ...] = (2.0, 5.0)

SYSTEMS: dict[str, System] = {
    "calgary": System(
        key="calgary",
        name="Calgary Transit",
        city="Calgary",
        province="AB",
        timezone="America/Edmonton",
        feeds={
            "vehicles": (f"{_CALGARY}/am7c-qe3u/application%2Foctet-stream",),
            "trip_updates": (f"{_CALGARY}/gs4m-mdc2/application%2Foctet-stream",),
            "alerts": (f"{_CALGARY}/jhgn-ynqj/application%2Foctet-stream",),
        },
        source_page="https://data.calgary.ca/d/am7c-qe3u",
        licence_name="Open Government Licence - City of Calgary 2.1",
        licence_url="https://data.calgary.ca/stories/s/Open-Calgary-Terms-of-Use/u45n-7awa",
        licence=(
            "Open Government Licence - City of Calgary 2.1 "
            "(https://data.calgary.ca/stories/s/Open-Calgary-Terms-of-Use/u45n-7awa). "
            "Attribution: 'Contains information licensed under the Open Government Licence - "
            "City of Calgary.'"
        ),
        licence_fr=(
            "Licence du gouvernement ouvert de la Ville de Calgary, version 2.1 (Open "
            "Government Licence - City of Calgary, "
            "https://data.calgary.ca/stories/s/Open-Calgary-Terms-of-Use/u45n-7awa), publiée "
            "en anglais seulement. Mention de la source : 'Contains information licensed under "
            "the Open Government Licence - City of Calgary.'"
        ),
        # data.calgary.ca answers 302 to its file endpoint, which answers 303 to a signed
        # URL on the Socrata platform's S3 bucket (checked 2026-11-29). If the platform
        # moves that bucket, the call fails naming the new host; add it here only after
        # reading where it points.
        hosts=(
            "data.calgary.ca",
            "sa-core-blob-storage-us-east-1-fedramp-prod.s3-fips.us-east-1.amazonaws.com",
        ),
        notes=(
            "The vehicle feed gives a trip id and a position only; the route is read from "
            "the trip updates feed. Predicted times only, no delay. Cancelled trips carry no "
            "route or stops, so they cannot be matched to a stop. Alerts have no header."
        ),
        notes_fr=(
            "Le flux des véhicules ne donne qu'un identifiant de trajet et une position ; la "
            "ligne vient du flux des trajets. Heures prévues seulement, sans retard. Les "
            "trajets annulés n'ont ni ligne ni arrêts et ne peuvent pas être rattachés à un "
            "arrêt. Les avis n'ont pas de titre."
        ),
        routes_from_trip_updates=True,
    ),
    "grt": System(
        key="grt",
        name="Grand River Transit",
        city="Waterloo Region (Kitchener, Waterloo, Cambridge)",
        province="ON",
        timezone="America/Toronto",
        feeds={
            # /1 is the bus network, /2 the ION light rail. The URLs without a
            # number answer with a feed frozen on 2026-02-17.
            "vehicles": (f"{_GRT}/vehiclepositions/1", f"{_GRT}/vehiclepositions/2"),
            "trip_updates": (f"{_GRT}/tripupdates/1", f"{_GRT}/tripupdates/2"),
            "alerts": (f"{_GRT}/alerts",),
        },
        source_page="https://www.grt.ca/about-grt/open-data/",
        licence_name="Region of Waterloo Open Data Licence v2.0",
        licence_url=(
            "https://www.regionofwaterloo.ca/government-and-council/"
            "transparency-and-accountability/open-data/"
        ),
        licence=(
            "Region of Waterloo Open Data Licence v2.0 "
            "(https://www.regionofwaterloo.ca/government-and-council/"
            "transparency-and-accountability/open-data/): a worldwide, royalty-free, perpetual, "
            "non-exclusive licence to use the information, commercially too. Credit is "
            "optional: 'Contains information provided by the Regional Municipality of Waterloo "
            "under licence'."
        ),
        licence_fr=(
            "Licence de données ouvertes de la Région de Waterloo, version 2.0 (Region of "
            "Waterloo Open Data Licence, https://www.regionofwaterloo.ca/government-and-council/"
            "transparency-and-accountability/open-data/), publiée en anglais seulement : "
            "licence mondiale, libre de redevances, perpétuelle et non exclusive d'utiliser "
            "l'information, y compris à des fins commerciales. La mention de la source est "
            "facultative : 'Contains information provided by the Regional Municipality of "
            "Waterloo under licence'."
        ),
        hosts=("webapps.regionofwaterloo.ca",),
        notes=(
            "Bus and ION light rail come from two feeds, read together. Predicted times only, "
            "no delay."
        ),
        notes_fr=(
            "Les autobus et le train léger ION viennent de deux flux, lus ensemble. Heures "
            "prévues seulement, sans retard."
        ),
        feed_parts=("bus", "ION"),
    ),
    "durham": System(
        key="durham",
        name="Durham Region Transit",
        city="Durham Region (Oshawa, Whitby, Ajax, Pickering)",
        province="ON",
        timezone="America/Toronto",
        feeds={
            "vehicles": (f"{_DURHAM}/VehiclePositions",),
            "trip_updates": (f"{_DURHAM}/TripUpdates",),
        },
        source_page="https://www.durhamregiontransit.com/about-us/open-data/",
        licence_name="Region of Durham Open Data Licence v1.0",
        licence_url="https://www.durhamregiontransit.com/about-us/open-data/",
        licence=(
            "Region of Durham Open Data Licence v1.0 "
            "(https://www.durhamregiontransit.com/about-us/open-data/): a worldwide, "
            "royalty-free, perpetual, non-exclusive licence to use the information, "
            "commercially too. Credit is optional: 'Contains public sector information made "
            "available under The Regional Municipality of Durham's Open Data Licence'."
        ),
        licence_fr=(
            "Licence de données ouvertes de la Région de Durham, version 1.0 (Region of Durham "
            "Open Data Licence, https://www.durhamregiontransit.com/about-us/open-data/), "
            "publiée en anglais seulement : licence mondiale, libre de redevances, perpétuelle "
            "et non exclusive d'utiliser l'information, y compris à des fins commerciales. La "
            "mention de la source est facultative : 'Contains public sector information made "
            "available under The Regional Municipality of Durham's Open Data Licence'."
        ),
        hosts=("drtonline.durhamregiontransit.com",),
        notes="No service alerts feed is published. Predicted times only, no delay.",
        notes_fr="Aucun flux d'avis de service n'est publié. Heures prévues seulement, sans retard.",
    ),
    "halifax": System(
        key="halifax",
        name="Halifax Transit",
        city="Halifax",
        province="NS",
        timezone="America/Halifax",
        feeds={
            "vehicles": (f"{_HALIFAX}/Vehicle/VehiclePositions.pb",),
            "trip_updates": (f"{_HALIFAX}/TripUpdate/TripUpdates.pb",),
            "alerts": (f"{_HALIFAX}/Alert/Alerts.pb",),
        },
        source_page="https://data-hrm.hub.arcgis.com/pages/open-data-downloads#halifax_transit",
        licence_name="Open Government Licence - Halifax",
        licence_url="https://data-hrm.hub.arcgis.com/pages/open-data-licence",
        licence=(
            "Open Government Licence - Halifax "
            "(https://data-hrm.hub.arcgis.com/pages/open-data-licence): use, copy, adapt and "
            "publish, commercially too, acknowledging the source. Attribution: 'Contains "
            "information licenced under the Open Government Licence - Halifax.' Halifax "
            "Transit's logo and system map may not be used."
        ),
        licence_fr=(
            "Licence du gouvernement ouvert - Halifax (Open Government Licence - Halifax, "
            "https://data-hrm.hub.arcgis.com/pages/open-data-licence), publiée en anglais "
            "seulement : utiliser, copier, adapter et publier, y compris à des fins "
            "commerciales, en citant la source. Mention : 'Contains information licenced under "
            "the Open Government Licence - Halifax.' Le logo et le plan du réseau de Halifax "
            "Transit ne peuvent pas être utilisés."
        ),
        hosts=("gtfs.halifax.ca",),
        notes=(
            "Delays are computed from the feed's scheduled_time (time minus scheduled_time). "
            "Detoured trips come without a route id: find them by stop_id, not route_id. The "
            "publisher calls the real-time feed a beta release that may be turned off."
        ),
        notes_fr=(
            "Les retards sont calculés à partir du champ scheduled_time du flux (heure prévue "
            "moins heure à l'horaire). Les trajets déviés n'ont pas d'identifiant de ligne : "
            "cherchez-les par stop_id, non par route_id. L'éditeur présente le flux en temps "
            "réel comme une version bêta qui peut être interrompue."
        ),
    ),
    "kingston": System(
        key="kingston",
        name="Kingston Transit",
        city="Kingston",
        province="ON",
        timezone="America/Toronto",
        feeds={
            "vehicles": (f"{_KINGSTON}/vehicleupdates.pb",),
            "trip_updates": (f"{_KINGSTON}/tripupdates.pb",),
            "alerts": (f"{_KINGSTON}/alerts.pb",),
        },
        source_page="https://opendatakingston.cityofkingston.ca/",
        licence_name="City of Kingston Open Data Licence 1.0",
        licence_url=(
            "https://www.cityofkingston.ca/documents/10180/144997/"
            "CityofKingston_OpenDataLicense.pdf"
        ),
        licence=(
            "City of Kingston Open Data Licence 1.0 "
            "(https://www.cityofkingston.ca/documents/10180/144997/"
            "CityofKingston_OpenDataLicense.pdf): use, copy, adapt and publish, commercially "
            "too, acknowledging the source. Attribution: 'Contains information licensed under "
            "the Open Data Licence - City of Kingston.'"
        ),
        licence_fr=(
            "Licence de données ouvertes de la Ville de Kingston, version 1.0 (City of "
            "Kingston Open Data Licence, https://www.cityofkingston.ca/documents/10180/144997/"
            "CityofKingston_OpenDataLicense.pdf), publiée en anglais seulement : utiliser, "
            "copier, adapter et publier, y compris à des fins commerciales, en citant la "
            "source. Mention : 'Contains information licensed under the Open Data Licence - "
            "City of Kingston.'"
        ),
        hosts=("api.cityofkingston.ca",),
        notes=(
            "The vehicle feed lists every bus, in service or not: most have no trip, and some "
            "have no position. Stop ids keep their leading zeros and letter ('00353', "
            "'S00292'). Alerts have no header."
        ),
        notes_fr=(
            "Le flux des véhicules énumère tous les autobus, en service ou non : la plupart "
            "n'ont pas de trajet, et certains n'ont pas de position. Les identifiants d'arrêt "
            "gardent leurs zéros de tête et leur lettre ('00353', 'S00292'). Les avis n'ont "
            "pas de titre."
        ),
    ),
}

# Crawl-delay: 1 in data.calgary.ca/robots.txt; the other hosts publish none. One bucket
# per host, taken for every request (each redirect hop too), with no burst: a capacity
# above 1 would let a Calgary feed read send its three requests back to back.
RATE_LIMIT_PER_SECOND = 1.0
RATE_LIMIT_CAPACITY = 1.0

# As ets and bc_transit: positions and predictions move every few seconds, and
# 20 s keeps repeated filtered calls from re-downloading a trip feed of several
# hundred kilobytes (Halifax: 597 KB at 22:52 UTC on 2026-11-29).
CACHE_TTL_REALTIME_SECONDS = 20
CACHE_TTL_ALERTS_SECONDS = 5 * 60

# Every live feed's header was under a minute old. Past ten minutes the result
# says so; past six hours the feed is frozen (as Grand River's old URLs are)
# and is refused instead of being served as current.
STALE_NOTE_SECONDS = 10 * 60
STALE_REFUSE_SECONDS = 6 * 60 * 60

# Halifax ends an open-ended alert on 3000-01-01; any end from 2100 on is read
# as "no end".
OPEN_END_EPOCH = 4_102_444_800

MAX_REDIRECTS = 3

# A stop with no predicted time (SKIPPED, or on a cancelled trip) has nothing to compare
# with now. For a trip with no times at all, its scheduled start plus this stands in for
# its end: among the feeds that give trip starts, the longest trip ran 2.7 hours (Halifax;
# Grand River and Kingston 1.1; Calgary and Durham give no start), measured on 2026-11-29
# from each trip's start to its last predicted stop.
UNTIMED_TRIP_SECONDS = 3 * 60 * 60

LIMIT_DEFAULT = 50
LIMIT_MAX = 1000
