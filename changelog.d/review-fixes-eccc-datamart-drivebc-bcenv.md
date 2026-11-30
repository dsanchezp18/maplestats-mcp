### Fixed

- `eccc_datamart_search`: a sub-folder listing that timed out or could not be reached
  failed the whole search; it is now listed in `skipped_folders`, as a listing the
  catalogue refuses already was. An index built while a folder could not be read is used
  for five minutes and then built again, so a folder that recovers comes back into search
  soon instead of staying out for a day (a folder the catalogue says does not exist stays
  out for the day, as before). The search still fails when the catalogue's root listing,
  or every sub-folder listing, cannot be read, with one error about the catalogue's
  folders rather than the wording of the first folder that failed.
- `eccc_datamart_browse` and `eccc_datamart_describe_file`: a timeout while reading the
  parent folder, which only supplies the folder's display title, failed the call. The
  title is now left empty and the listing or file description is returned.
- `bc_env_get_snow_readings`: a `start` before the current season read only the archive,
  so a period running past 1 October (for example 15 September to 20 November) stopped at
  the season rollover with no note. The archive and the current-season file are now both
  read and merged, a row present in both is listed once with the current file's value, and
  a note says so; `file` and the provenance URL name both files when the period reaches
  the current season, and only the archive when `end` is before it. The count of cells
  that held text only includes readings in the result. When the current-season file holds
  only its header (right after 1 October), every requested start date is read from the
  archive instead of returning no readings, and a note says the current season has no rows
  yet. A station that only one of the two files lists no longer fails the call, unless the
  period lies in a file that lacks it, which is `NotFound` as before.
- `drivebc_search_events` and `drivebc_summarize_events`: a road number with a letter
  suffix was matched as text, so `road="Highway 7B"` also returned Highway 97B and `1A`
  also returned Highway 11A. A number with its suffix is now matched as a whole word of
  the road name, so `97C` still finds "Highway 97C (Okanagan Connector)" and `1` does not
  match 16 or 1A. Road names such as `Coquihalla` are still searched as text.
- `eccc_search_collections`: a query typed without accents (`meteo`, `qualite de l'air`)
  missed the accented French titles and keywords ("météo", "qualité"). Accents and case
  are now ignored on both sides of the comparison.
- `eccc_query_items`: a collection whose features carry a numeric `id` failed with a raw
  validation error. The id is now returned as text.
- `eccc_coverages_describe` and `eccc_coverages_get_data`: an empty answer (HTTP 204 or no
  body) to a collection's description or variable schema was kept as empty metadata for
  24 hours, leaving the collection with no variables and making `eccc_coverages_get_data`
  report "no data at point". It is now an upstream error and is not kept, so the next call
  reads the metadata again.
- `eccc_coverages_search`: a collection whose metadata cannot be read is skipped and named
  in the result's coverage note, so one failing collection no longer fails every search;
  the search fails only when none of the collections can be read.
