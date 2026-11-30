### Fixed

- `pmra_get_residue_limits`, `pmra_search_products`: a `commodity`, `active_ingredient` or
  `query` word was matched anywhere inside longer words, so `commodity="oats"` also returned
  goats, "apples" returned pineapples and `active_ingredient="2,4-D"` returned every
  2,4-DB product. Words now match whole words (letters and digits count as word
  characters, so a hyphen or a parenthesis ends one) with accents and case ignored, and the
  singular and plural of one word still meet: "oat" and "oats", "cherry" and "cherries",
  "leaf" and "leaves", "knife" and "knives", and the French "pomme" and "pommes", "chou" and
  "choux", "poireau" and "poireaux", "animal" and "animaux". A fragment such as "glyphos"
  no longer matches.
- `tc_recalls_search`: `year_from` alone was read as that one model year (2019 became
  2019-2019), so "2019 and later" silently returned 2019 only. A lone `year_from` now runs
  to the newest model year (next calendar year's) and a lone `year_to` starts at 1900, and
  `note` and `provenance.limits` state the range searched.
- `phac_infobase_query`: the description promised a place-name `geography` match for
  wastewater sites, but the wastewater files key `geography` to the province, so
  `geography="Toronto"` was an error. The description now says to reach a site or city
  through `filters` on `Location`, with the site's full name as the file writes it.
- `phac_infobase_describe_dataset`, `phac_infobase_query`: an HTML page returned in place of
  a data file with HTTP 200 (an outage or a bot-check page) was reported as "no such file"
  (not found); it is now an upstream error that says the site may be down. A file that moved
  or was removed (the 302 to the 404 page) is still not found.
- `cdc_get_component_prices`: an HTML page with HTTP 200 in place of the current year's
  `pricing_history_<year>.csv` was reported as "No <year> file yet", so a range ending this
  year came back without this year's rows. Only a real HTTP 404 or 410 now means the file is
  not posted yet; the page is an upstream error.
- `cdc_get_butter_support_prices`, `cdc_get_national_quota`, `cdc_get_milk_classes`: a page was
  cached for 12 hours before it was checked, so a 200 notice or error page was replayed as an
  upstream error for the whole window, and a bad French quota index quietly made French
  answers link the English pages until it expired. A page without its table (or, for the
  quota index, its year links) is now refused before it is cached, so the next call asks the
  CDC again.
- `isc_get_first_nation_profile`, `isc_get_registered_population`: a First Nation Profiles
  page was cached for 6 hours before its official name was looked for, so a maintenance page
  returned with HTTP 200 was replayed as a layout error for every call in the window. It is
  now checked before it is cached.
- `isc_list_short_term_advisories`: a revoked date in a format the reader does not know (such
  as "Oct. 1, 2026") showed a lifted advisory as still in effect (`active` true). A cell with
  digits that cannot be read as a date is now a revoked advisory, shown with `active` false
  and `date_revoked` empty, and `notes` counts those rows. A cell with no digits ("None",
  "Aucune", "N/A", "-") is still in effect.
- `fcac_search_credit_cards`, `fcac_search_bank_accounts`: `institution` and `query` matched
  fragments of words, so `institution="TD"` also returned every institution with "Ltd" in its
  name. A word now has to be a whole word of the name or institution, singular or plural
  ("reward" finds "Rewards", "remise" finds "Remises"), accents and case ignored and every
  word of a multi-word query required; a word of four or more letters may also start a
  longer one, so "scotia" finds "Scotiabank" while "TD" still does not match "Ltd".
