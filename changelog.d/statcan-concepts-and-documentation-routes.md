### Added

- `statcan_concepts_search` and `statcan_concepts_get_definition`: Statistics
  Canada's official definitions of its 424 standard variables, classifications
  and statistical units (tenure, core housing need, census family), with the
  derivation, the categories and their definitions, the approval status, the
  version history and a citation line, in English and French. They read
  www.statcan.gc.ca and the Integrated Metadata Base on www23, which still
  answer scripts while the catalogue and guides on www150 (`statcan_reference_*`)
  are behind StatCan's captcha.
- `docs_find_data_documentation`: for any tool, module or tool prefix, the
  tools that return that source's own definitions, methods, data dictionary and
  dataset record, the arguments fixed for the source, its `docs://` pages and
  what every result already carries (source, address, dates, licence, caveats,
  a script to re-run it). Routes are recorded for 30 modules; a source with
  none says so. A City of Toronto tool is sent to the City's dataset record
  and to StatCan's census definitions.
- `statcan_check_access` also checks the two hosts those definitions come
  from (16 services, up from 14).

### Changed

- The error for a StatCan catalogue or publication page behind the captcha now
  names `statcan_concepts_*` and `statcan_surveys_get_survey_metadata` as the
  routes that still give a definition or a method.
