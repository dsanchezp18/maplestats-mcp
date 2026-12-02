### Removed

- The `nrcan_nbac_` module (NRCan National Burned Area Composite), added in 0.1.0:
  `nrcan_nbac_query_fires`. NRCan took the `public:nbac` layer off the CWFIS
  GeoServer, so every call failed with "Feature type public:nbac unknown"; the
  composite is now published only as downloadable rasters and a summary workbook.
  For area burned by province and year use `nfd_query_table` (National Forestry
  Database table 3.2.1); for this season's fire perimeters use
  `cwfis_get_fire_perimeters`. `MAPLE_GIS=0` now hides 13 tools, not 14.

### Fixed

- Tests that build PDF bookmarks call pypdf's `add_outline_item` with keyword
  arguments, which pypdf 7.2 requires.
