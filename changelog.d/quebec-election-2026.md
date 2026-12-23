### Added

- `elections_provincial_*`: the Quebec general election of 5 October 2026 (127 ridings,
  final results), which is now the default for `province="qc"`; pass `election="2022"` for
  the previous one. Elections Quebec now writes party codes without dots
  ("PLQ/QLP"), and the `party` filter still finds each abbreviation. The Conservatives' code
  is PCOQ in 2026, when PCQ is the Parti communiste's.
