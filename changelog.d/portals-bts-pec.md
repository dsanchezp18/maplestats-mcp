### Added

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
