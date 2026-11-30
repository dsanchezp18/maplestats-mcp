### Added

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
