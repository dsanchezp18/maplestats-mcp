### Added

- New `who` module: the World Health Organization's Global Health Observatory OData API
  (`ghoapi.azureedge.net`, no key; checked live 2026-11-29: 3,093 indicators, current and
  documented, no deprecation notice and no documented successor, since data.who.int
  publishes per-indicator CSV files and documents no API). `who_search_indicators` finds an
  indicator code by words (archived `_ARCHIVED` twins left out; words found in no name are
  ignored and reported); `who_get_indicator` returns one indicator's yearly values for
  Canada by default or any country, WHO region, World Bank income group or the world, by
  years or `most_recent`, with `sex` and `breakdown` filters, WHO's estimate bounds
  (`low` and `high`, never separate observations), the published text beside the number
  (`>98` keeps its sign), the span of years, data source and WHO's comment. WHO marks a
  projection only in a row's comment: such a row, or one dated after the current year, has
  `projection` true; `most_recent` counts observed years only unless `include_projections`
  is set, `latest_year` is the latest observed year and `projected_years` names the rest.
  `who_compare_countries` ranks Canada and a list or group of countries (G7, OECD, or the
  default peers: G7 plus Australia, the Netherlands, New Zealand, Norway, Sweden and
  Switzerland) in one reference year, naming the year of each value and the countries
  without one (or with only text, or only a projection), and lists the breakdowns to pick
  when an indicator has several. With no `year`, the reference year is the latest one in
  which Canada and 80% of the reporting countries have an observed value (when no year
  reaches 80%, the year with the most values, and the note says so; a note also says when it
  is more than five years old), and only observations are ranked: a projected peer value is
  listed beside the ranking, flagged. With a `year`, every value for it is ranked, each
  projection flagged `projection` and named in a note, and the peers are read for that year
  alone. Rank 1 is the highest value, or the lowest with `order="asc"`, and the result states
  the order. A row with no sex split beside rows split by sex is set aside for the
  both-sexes rows, with a note; a peer with only an unsplit total has that total stand in for
  both sexes, named in a note, and a breakdown value is found in whichever of WHO's three
  Dim slots it sits. Names that mean two places ("Korea", "America") are refused with the
  candidates listed. `who_list_dimensions` looks up the dimension types and
  values (age groups, wealth quintiles, causes) behind those filters; a query on a
  dimension's values matches labels and codes and ignores accents and case here, since WHO's
  own filter does not ("Türkiye" is not found by "turkiye"). Series are read in pages of 1,000 rows (the API
  refuses `$top` above 1000 and does not page otherwise); a request over 10,000 rows is
  refused, never cut. WHO publishes no French: labels and comments are English, and
  `lang="fr"` gives French notes, errors and terms. About a third of the indicators have no
  row for Canada, and `NotFound` names the indicator and place.
  The module ships under WHO's own data terms, not a Creative Commons licence: licensed for
  public health purposes only, not for commercial use, sale or transfer, minimal alteration,
  no WHO endorsement or emblem, attribution "WHO, title of dataset, year, date of access"
  with the countries that supplied the data, and WHO may modify or withdraw access at any
  time. They are in every result's `provenance.licence` (`commercial_use` is `not_allowed`),
  in a `Terms:` line of each tool's description, and a `citation` comes with the values.
