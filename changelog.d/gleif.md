### Added

- `gleif_search_entities`, `gleif_get_entity` and `gleif_get_ownership`: Legal Entity
  Identifiers (LEI) of Canadian companies, from GLEIF's public data (CC0 1.0). Find an entity
  by name, business registry number, province or status, read its record, and list its direct
  and ultimate parents or its direct subsidiaries. Federal registry numbers are also given in
  the form `ised_corporations_get_corporation` takes, so a company that holds an LEI can now
  be found by name. A parent is the company that consolidates the accounts, not a shareholder;
  an entity that names none returns the reason it gave. Sole proprietors are not returned.
  MapleStats is independent of GLEIF.
