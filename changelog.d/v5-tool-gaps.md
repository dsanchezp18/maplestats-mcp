### Added

- `ckan_datastore_aggregate`: group-by totals over a CKAN DataStore table on the
  server: `group_by` up to 5 columns, metrics `count` and `sum`/`avg`/`min`/`max`/`count`
  of a column (numbers stored as text included), and `where` conditions (`=`, `!=`,
  `>`, `>=`, `<`, `<=`, `in`, `not_in`, `contains`, `starts_with`, `is_null`,
  `not_null`). BC, Québec, NWT, Montréal and Niagara compute it with
  `datastore_search_sql` (the SELECT is returned); federal, Ontario, Toronto and Regina
  rows are paged through `datastore_search` at the existing 1,000 rows a request, with
  the `=` and `in` conditions applied by the portal, up to 100,000 rows and 60 seconds,
  past which nothing is returned rather than a partial total.
- `ckan_search_pdf`: finds a phrase in a PDF resource of any CKAN portal with file
  reading (Open Alberta's annual reports among them) and returns each passage's page,
  the matching lines with context and a link opened at that page. Matching ignores case,
  accents and line breaks; files up to the reader's 40 MB, at most 600 pages a call.

### Changed

- `rdaas_get_concordance_maps` takes `code` (a source or target code, or the start of
  one), `query` (text in either description), `limit` (default 100, up to 1000) and
  `offset`, and returns `total_count` and `offset`. Without them it now returns the
  first 100 rows instead of the whole table: NOC 2016 V1.3 to NOC 2021 V1.0 alone was
  about 97,000 characters.

### Fixed

- `eccc_datamart_*` accept links on `data-donnees.ec.gc.ca`, the host open.canada.ca's
  records use for ECCC's Data Catalogue (it redirects to `data-donnees.az.ec.gc.ca`).
  `ckan_read_resource` and `ckan_describe_resource` on such a record (the federal GHG
  inventory's) now name the folder path to pass to `eccc_datamart_browse` instead of
  refusing an HTML resource.
