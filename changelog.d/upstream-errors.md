### Fixed

- ArcGIS portals: `arcgis_hub_get_dataset` reads apps and dashboards that a search of the
  whole catalogue lists; they answered "not found" on portals that keep them out of their
  dataset collection.
- `elections_results_get_historical_candidates` says that Harvard Dataverse is down, with
  its status page, instead of a bare HTTP 403.
