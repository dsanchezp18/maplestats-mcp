### Fixed

- `cbsa_border_wait_times` with `lang="fr"`: the agency's French feed now writes each wait as
  "0 semaine, 0 jour, 0 heure, 15 minutes", which came back as `other` with no minutes; it
  is read as 15 minutes again. "Temporarily closed" is now `closed` in both languages.
