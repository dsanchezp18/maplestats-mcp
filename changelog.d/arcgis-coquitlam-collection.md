### Fixed

- `arcgis_hub_search_datasets` on `portal="coquitlam"` failed with NotFound: data.coquitlam.ca
  no longer serves the "dataset" search collection, only "all". Searches there now use "all".
  The site now lists document links to downloads and no feature service, so its rows cannot
  be queried; its portal note says so and points to the download links.
