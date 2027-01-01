### Fixed

- `public_accounts_search_transfer_payments`, `public_accounts_list_transfer_programs` and
  `statcan_ownership_search_corporations`: a word after an elision is found without it.
  "ottawa" missed "Ville d'Ottawa" and "Université d'Ottawa", so `total_amount` came back too
  low, and the French department "agriculture" matched nothing.
