"""GTFS-Realtime feeds of five Canadian transit agencies, one tool family.

`modules/ets` (Edmonton) and `modules/bc_transit` read one publisher each.
The agencies here differ only in configuration (feed URLs, licence, time
zone), so they share one family keyed by `system`, like the portal families.
The feeds are Protocol Buffers, decoded with `gtfs-realtime-bindings`.

An agency is in `constants.SYSTEMS` only when its publisher's own page, read
on 2026-11-29, links the real-time feed under a licence that permits reuse.
York Region Transit is left out: its licence is open, but its page asks for a
form to be filled in before the GTFS and real-time data are given. TTC is out
with its schedule (see modules/transit).

Confirmed live 2026-11-29, about 01:00 Eastern (feeds are small at night):

1. All feeds are anonymous, FULL_DATASET, and carry a header timestamp a few
   seconds old. The unsuffixed Grand River URLs (`.../api/tripupdates`) still
   answer HTTP 200 with a feed frozen on 2026-02-17; the live ones end in `/1`
   (bus) and `/2` (ION light rail). A frozen feed is refused, not served.
2. Calgary (`data.calgary.ca/download/<id>/...`) answers 302 twice, ending on
   a signed storage URL. Its vehicles carry a trip id and a position only: no
   route, no timestamp. The route comes from the trip updates feed (same trip
   ids). Its alerts have an empty header, an HTML description, and the effect
   in a `<div data-effect="DETOUR">` instead of the effect field. Cancelled
   trips there have an empty route and no stops.
3. Delays: Kingston gives `delay`; Halifax gives the extension
   `scheduled_time` beside `time` instead; Calgary, Grand River and Durham
   give predicted times only.
4. Stops marked SKIPPED carry no time at all in Halifax. A cancelled Halifax
   trip lists every stop as SKIPPED.
   Halifax publishes a detoured trip as a `modified_trip`: no trip_id and no
   route_id on the descriptor, the trip's id in modified_trip.affected_trip_id
   (174 of 380 trips at 02:08 Atlantic). A route filter cannot find those.
5. Route ids are the public numbers ("14", "301", "10B", "N1"), none
   zero-padded. Stop ids are numbers, except Kingston ("00353", "S00292":
   leading zeros and an S).
6. Kingston lists every bus, in service or not: 41 of 44 vehicles had no trip,
   13 of them at latitude 0, longitude 0 (no GPS fix).
7. In the Halifax vehicle feed, `start_date` is the calendar date; the trip
   updates feed gives the service date (a 24:30 trip of 2026-11-28 shows
   20261129 on the vehicle).
8. Alert text is English only everywhere (tagged "en", or untagged in
   Kingston). Halifax writes an open-ended alert with an end in the year
   3000. Durham publishes no alerts feed (HTTP 403).

Failure rules, so a feed that is down is never read as a quiet system:

- A redirect is followed only to the hosts listed for that system in
  `constants.SYSTEMS[...].hosts`, over https, checked on every hop.
- Every request, each redirect hop included, takes a turn from its host's rate
  limiter (one a second, no burst): data.calgary.ca asks for a Crawl-delay of 1
  and one Calgary feed read is three requests.
- A failure inside the shared cached fetch carries its message in both languages
  (`_FeedFailure`) and is turned into the typed error by each caller, because
  callers that overlap share one fetch and its exception.
- A body that is not a readable feed (a web page served with HTTP 200, a cut-off
  download), an empty feed and a frozen feed are `UpstreamUnavailable`.
- A feed kind split over several URLs (Grand River: bus and ION) answers with
  what the URLs that answered give, and `provenance.limits` names each one that
  did not. It fails only when every URL fails, and the error then names each.
- A Calgary vehicle result is built from two feeds (positions, and trip updates
  for the routes), so its provenance is as old, and as cached, as the older one.
- `include_past=False` drops times before the moment of the call (this server's
  clock), not before the feed's own header time. A stop with no time (SKIPPED, or
  on a cancelled trip) goes when its trip is over: its last timed stop has passed
  or, for a trip with no times, `UNTIMED_TRIP_SECONDS` after its scheduled start;
  a feed with no scheduled start (Calgary's cancelled trips) keeps it.
"""

MODULE_NAME = "transit_rt"
MODULE_DESCRIPTION = (
    "Real-time GTFS feeds of five transit agencies: Calgary Transit, Grand River Transit "
    "(Waterloo Region), Durham Region Transit, Halifax Transit and Kingston Transit. Live "
    "vehicle positions, stop predictions in local time with delays and cancelled trips, and "
    "service alerts. Edmonton is in ets_*, BC Transit in bc_transit_*, schedules in transit_*."
)
MODULE_DESCRIPTION_FR = (
    "Flux GTFS en temps réel de cinq sociétés de transport : Calgary Transit, Grand River "
    "Transit (région de Waterloo), Durham Region Transit, Halifax Transit et Kingston Transit. "
    "Positions des véhicules en direct, prévisions de passage aux arrêts à l'heure locale "
    "avec retards et trajets annulés, et avis de service. Edmonton est dans ets_*, BC Transit "
    "dans bc_transit_*, les horaires dans transit_*."
)
