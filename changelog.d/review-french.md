### Changed

- `phac_infobase_query`: a filter value that its column never holds ("Female" for "Females") is an
  error that lists the column's values, where it returned an empty result. Values that exist but
  never occur together still return an empty result.
- `transit_rt_get_service_alerts`: with a route or stop filter, alerts about the whole agency (a
  strike) are kept, and an alert about one trip is found by that trip's route.

### Fixed

- `jobbank_*`: the region "Vancouver" is the Lower Mainland--Southwest economic region, which holds
  the city. It returned the wages of Vancouver Island and Coast.
- `pmprb_get_report_table`: in Table 10, "Intramural" is a row above its own lines instead of part
  of every column name, which made the grand total read as intramural spending. The tables of one
  figure carry the report's sub-heading in `subtitle` ("(a) Absolute change in millions of
  dollars", "(b) Relative change in percent"), so counts, dollars and percentages can be told apart.
- `pmra_get_residue_limits`: an answer with no match says that a general limit of 0.1 ppm applies to
  a food with no limit of its own (Food and Drug Regulations, B.15.002).
- `socrata_query_dataset_rows`: `limits` says when the page is full and more rows may match.
- `cra_digital_economy_registry_*`, `pmra_*` and `pmprb_*`: reading their large pages and files no
  longer holds up the server's other calls.
- `eurostat_query_dataset` and `oecd_query_dataset`, on a server where they are switched off: the
  error names `eurostat_get_data` or `oecd_get_data`, not Statistics Canada tools.
- French answers: errors from `call_tool`, argument checks, and IMF, OECD, OEB, ECCC, Elections
  Canada and Statistics Canada requests are in French throughout, with one suggested fix instead of
  two; numbers are written "10 000" and "1,5"; and `statcan_pumf_tabulate`'s variance method and the
  reasons why `cihi_workforce_*` does not read a sheet are in French.
