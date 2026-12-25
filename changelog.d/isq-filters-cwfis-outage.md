### Fixed

- `isq_get_table`: the region, sex, age group or year of each row is back. Tables whose page has
  drop-down filters (26 of 39 sampled) came back with the rows of every choice mixed together and
  nothing to tell them apart. The filters are now the first columns, and rows follow their order.
- `cwfis_list_situation_reports` and `cwfis_get_situation_report`: say that the service is offline
  while the Government of Canada keeps it closed as a cyber safety measure, not a bare "HTTP 403".
- `cwfis_` and `bcgw_` tools: an outage page is reduced to its title instead of pasted as HTML.
