### Fixed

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
