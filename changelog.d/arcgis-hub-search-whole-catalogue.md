### Changed

- `arcgis_hub_search_datasets` searches each portal's whole catalogue by default,
  not only its datasets, so `total_count` is the catalogue size (Open Ottawa: 715
  items, not 306) and spreadsheets, linked files, documents, maps and apps are
  found without a flag. `include_all` now defaults to true; pass `include_all=false`
  for datasets only. On portals that list only "all", the default `Feature Service`
  filter no longer applies unless `item_type` is passed.
