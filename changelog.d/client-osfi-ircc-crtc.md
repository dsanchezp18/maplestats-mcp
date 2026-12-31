### Added

- R, Python and Julia clients: `maple_osfi` / `ms.osfi`, `maple_ircc` /
  `ms.ircc` and `maple_crtc` / `ms.crtc` for OSFI financial returns, IRCC
  monthly immigration tables and CRTC telecom market tables.

### Fixed

- `data_search`: an IRCC monthly row now returns yearly totals (it described the
  table), and an OSFI row lists all the return's data points, not the first 50.
