# maple_deflate(): a column in the dollars of one period. The arithmetic and the
# reading of units are those of `maplestats deflate` in Stata (clients/stata,
# maplestats.ado and Basis.java): keep them in step. It warns where Stata stops.

# All-items Consumer Price Index, Canada, monthly, not seasonally adjusted
# (table 18-10-0004).
all_items_cpi <- "v41690973"

# ---- What a column is --------------------------------------------------------

real_words <- paste0(
  "(?i)constant (\\(?\\d{4}\\)? )?(dollars|prices)|\\d{4}\\)? constant|",
  "\\b(dollars|prix)\\b[^;]{0,40}\\b(constants|encha[i\u00ee]n)|",
  "chained[ -]\\(?\\d{4}|chained dollars|inflation-adjusted \\(real\\)|",
  "\\b(19|20)\\d\\d dollars(?! (and|or|to)\\b)|dollars (de|du) (19|20)\\d\\d|",
  "dollars, (19|20)\\d\\d\\b(?! ?=)|",
  "\\bat (19|20)\\d\\d (\\w+ )?prices|",
  "(?<!\\d)(19|20)\\d\\d (constant )?prices\\b|",
  "\\bprix (d[eu] (base|march\u00e9) )?(constants )?",
  "(de|du) (l'ann\u00e9e )?(19|20)\\d\\d\\b"
)

# What a title or a member says and a unit does not.
real_names <- paste0(
  "(?i)(?<!of )\\breal (gross|net|gdp|domestic product|manufacturing)\\b|",
  "real \\(volume\\)|termes r\u00e9els|valeur r\u00e9elle|",
  "produit int\u00e9rieur (brut )?(\\(pib\\) )?r\u00e9el|",
  "(^|; ?| - )constante?s?(?= ?(;|$))|",
  "chained [^;]{0,20}volume|volume [^;]{0,20}en cha[i\u00ee]ne|",
  "(?<!price and )\\bvolume ind(ex|ices)|\\bindices? de volume"
)
current_words <- paste0(
  "(?i)\\bcurrent (\\w+ )?(dollars?|prices?)\\b|",
  "\\b(dollars|prix)\\b[^;]{0,40}\\bcourants\\b|",
  "(^|; ?| - )(current|courante?s?)(?= ?(;|$))"
)

# "Poids de cent livres" is a hundredweight.
money_words <- paste0(
  "(?i)dollar|\\bcents?\\b(?! (douze )?livres)|\\$|\\bcad\\b|\\busd\\b"
)

# Quantities for a dollar, and exchange rates.
not_money_words <- paste0(
  "(?i)\\b(per|par) ([\\w.,$']+ ){0,3}dollars?\\b|",
  "per unit of foreign currency|dollars? canadiens? par unit\u00e9|",
  "^(canadian dollars per|dollars canadiens par) ",
  "(?!hundredweight|quintal|poids|metric|tonne|kilogram|litre|hour|heure|",
  "person|capita|habitant|head|t[\u00eae]te)"
)

# Valet gives the commodity price index no unit, only its name (BCPI, IPPB in
# French).
index_words <- "(?i)index|indice|= ?100|\\b(bcpi|ippb)\\b"

# 20-10-0005 gives its price index the unit "Dollars".
price_index_words <- paste0(
  "(?i)chained price index|indice fisher en cha[i\u00ee]ne des prix"
)

# Why a unit should not be deflated: "real", "other" (not money) or "unknown";
# NA for current money. The title counts only when neither the unit
# nor a member says; one that names both kinds of dollars leaves it unknown.
unit_problem <- function(unit, members, title) {
  unit <- stringr::str_squish(unit)
  says <- function(text, words) stringr::str_detect(text, words)
  constant <- function(text) says(text, real_words) | says(text, real_names)
  said <- says(unit, current_words) | says(members, current_words)
  in_title <- !said & constant(title)
  both <- says(title, "(?i)\\b(current|courants)\\b")

  # A volume index is real; a title of "price and volume indexes" says neither.
  about <- dplyr::if_else(says(members, "(?i)\\bvolume\\b"), members, title)
  volume <- says(about, "(?i)\\bvolume\\b") &
    !says(about, "(?i)\\b(price|prix)\\b")
  dplyr::case_when(
    says(unit, "(?i)percent|pourcent|%") ~ "other",
    says(unit, not_money_words) ~ "other",
    says(unit, real_words) | constant(members) ~ "real",
    says(members, price_index_words) ~ "other",
    says(unit, index_words) | (unit == "" & says(members, index_words)) ~
      dplyr::if_else(volume, "real", "other"),
    unit != "" & !says(unit, money_words) ~ "other",
    in_title & both ~ "unknown",
    in_title ~ "real",
    unit == "" ~ "unknown"
  )
}

# The words of the Stata command's warnings.
problem_text <- function(problem, column, units, lang) {
  units <- paste(utils::head(units[units != ""], 3), collapse = "; ")
  label <- if (lang == "fr") " (unit\u00e9\u00a0: " else " (unit: "
  units <- if (nzchar(units)) paste0(label, units, ")")
  french <- lang == "fr"
  switch(problem,
    real = if (french) {
      paste0(
        column, " est d\u00e9j\u00e0 en dollars constants ou un volume\u00a0: ",
        "ceci retire l'inflation deux fois"
      )
    } else {
      paste0(
        column, " is already in constant dollars or a volume: this takes out ",
        "inflation twice"
      )
    },
    other = if (french) {
      paste0(column, " n'est pas un montant d'argent", units)
    } else {
      paste0(column, " is not an amount of money", units)
    },
    unknown = if (french) {
      paste0(
        "l'unit\u00e9 de ", column, " est inconnue\u00a0: ",
        "v\u00e9rifiez qu'elle est en dollars courants"
      )
    } else {
      paste0(
        "the unit of ", column, " is unknown: check that it is in current ",
        "dollars"
      )
    }
  )
}

# For each row: the unit, members and title of its series, the months its value
# covers (NA when the source does not say) and whether its period has two ends.
# After a join the columns of one side end alike (`value.y`, `unit.y`).
column_facts <- function(data, column) {
  about <- attr(data, "about")
  suffix <- stringr::str_match(column, "^(?:transformed_)?value(.*)$")[, 2]
  plain <- as.list(data)
  field <- function(name) {
    found <- plain[[paste0(name, dplyr::coalesce(suffix, ""))]]
    found %||% plain[[name]]
  }

  # A column of your own has the unit of the series only when it is `value`
  # under another name.
  published <- !is.na(suffix) || !"value" %in% names(data)
  id <- as.character(field("vector_id") %||% field("series") %||% NA)

  # Census tables (98-10) number every series 0: their columns say more.
  at <- rep_len(match(id, about$id, incomparables = "0"), nrow(data))
  if (NROW(about) == 1) {
    at[] <- 1L
  }
  known <- function(name, empty) {
    values <- unique(about[[name]])
    if (length(values) == 1) {
      return(rep(values, nrow(data)))
    }
    if (is.null(values)) rep(empty, nrow(data)) else about[[name]][at]
  }

  labels <- plain[intersect(
    c(attr(data, "dimensions"), "series_title", "label"), names(data)
  )]
  labels <- if (length(labels) > 0) do.call(paste, c(labels, sep = "; "))
  unit <- if (published) field("unit") %||% known("unit", NA)
  facts <- tibble::tibble(
    id = rep_len(id, nrow(data)),
    unit = rep_len(as.character(unit %||% NA), nrow(data)),
    members = dplyr::coalesce(known("members", NA_character_), labels, ""),
    title = known("title", paste(attr(data, "citation"), collapse = "; ")),
    place = dplyr::coalesce(
      as.character(known("place", NA)), as.character(field("geo") %||% ""), ""
    ),
    months = known("months", NA_real_),
    two_ends = known("two_ends", FALSE)
  )
  if (!published) {
    facts <- dplyr::mutate(facts, members = "", title = "")
  }
  facts |>
    dplyr::mutate(
      unit = dplyr::coalesce(.data$unit, ""),
      title = dplyr::coalesce(.data$title, ""),
      two_ends = dplyr::coalesce(.data$two_ends, FALSE)
    )
}

# One warning for each reason to doubt the column. Nothing is refused.
warn_of_column <- function(data, column, facts, lang) {
  computed <- attr(data, "query")$arguments$transform %||% ""
  problems <- facts |>
    dplyr::distinct(.data$unit, .data$members, .data$title) |>
    dplyr::mutate(
      problem = unit_problem(.data$unit, .data$members, .data$title)
    )
  if (stringr::str_starts(column, "transformed_value")) {
    rate <- stringr::str_detect(computed, "pct_change")
    problems <- problems |>
      dplyr::mutate(
        problem = dplyr::case_when(
          rate | computed == "index" ~ "other",
          computed == "" ~ "unknown",
          TRUE ~ .data$problem
        ),
        unit = dplyr::case_when(
          rate ~ if (lang == "fr") "pourcentage" else "percent",
          computed == "index" ~ if (lang == "fr") "indice" else "index",
          TRUE ~ .data$unit
        )
      )
  }
  made <- column %in% names(attr(data, "deflated"))
  if (made || stringr::str_ends(column, "_real")) {
    problems <- tibble::tibble(problem = "real", unit = "")
  }
  problems <- dplyr::filter(problems, !is.na(.data$problem))
  for (problem in unique(problems$problem)) {
    units <- unique(problems$unit[problems$problem == problem])
    rlang::warn(
      problem_text(problem, column, units, lang),
      class = "maplestats_warning"
    )
  }
  if (any(facts$two_ends)) {
    text <- if (lang == "fr") {
      c(
        "les p\u00e9riodes de ", column, " ont deux bornes (exercice ou ",
        "ann\u00e9e scolaire)\u00a0; l'indice utilis\u00e9 est celui de ",
        "l'ann\u00e9e civile de la date"
      )
    } else {
      c(
        "the periods of ", column, " have two ends (a fiscal or academic ",
        "year); the index used is that of the calendar year of the date"
      )
    }
    rlang::warn(paste(text, collapse = ""), class = "maplestats_warning")
  }
}

# ---- Periods -----------------------------------------------------------------

# The months each value covers, from the spacing of the dates; NA when they do
# not say. Days and weeks take the index of their month.
spacing_months <- function(days) {
  days <- sort(unique(days))
  if (length(days) == 0) {
    return(NA_real_)
  }
  if (all(format(days, "%m-%d") == "01-01")) {
    return(12)
  }
  gap <- usual_gap(days)
  if (!is.null(gap) && gap < 27) {
    return(1)
  }
  12 / (infer_ppy(days) %||% NA_real_)
}

# The price index as one value per period: `ref_date`, `value`, and the months
# each covers.
read_price_index <- function(index, lang) {
  given <- index
  if (inherits(index, "maplestats_query")) {
    index <- run_query(index)
  }
  if (!is.data.frame(index)) {
    index <- remembered(
      paste(c("price index", index, lang), collapse = " "),
      \() run_query(maple_series(index, lang = lang))
    )
  }
  dated <- inherits(index[["ref_date"]], "Date")
  if (!dated || !is.numeric(index[["value"]])) {
    maplestats_abort(paste0(
      "`index` needs the columns `ref_date` (a Date) and `value`. Give a ",
      "StatCan vector, a query or a data frame."
    ))
  }
  months <- unique(attr(index, "about")$months)
  if (length(months) != 1 || is.na(months)) {
    months <- spacing_months(index$ref_date)
  }
  points <- tibble::tibble(
    month = month_index(index$ref_date), level = index$value
  ) |>
    dplyr::filter(!is.na(.data$month), !is.na(.data$level))
  repeated <- is.na(months) || anyDuplicated(points$month %/% months) > 0
  if (repeated || nrow(points) == 0) {
    maplestats_abort(paste0(
      "`index` must be one monthly, quarterly or annual series. Filter it to ",
      "one place and one product."
    ))
  }
  if (!identical(given, all_items_cpi)) {
    warn_of_index(index, lang)
  }
  list(
    points = points, months = months, citation = attr(index, "citation"),
    first = min(index$ref_date), last = max(index$ref_date)
  )
}

# A price index has an index as its unit; a volume index is not one. Nothing is
# said of data of your own without a unit.
warn_of_index <- function(index, lang) {
  facts <- column_facts(index, "value")[1, ]
  problem <- unit_problem(facts$unit, facts$members, facts$title)
  named <- stringr::str_detect(
    c(facts$unit, facts$members), c(index_words, price_index_words)
  )
  bank <- stringr::str_detect(facts$members, index_words)
  if (facts$unit == "" && (bank || facts$members == "")) {
    return(invisible())
  }
  if (!(problem %in% "other" && any(named))) {
    unit <- if (facts$unit != "") paste0(" (", facts$unit, ")")
    rlang::warn(
      if (lang == "fr") {
        paste0(
          "l'indice de prix fourni", unit, " ne semble pas \u00eatre un ",
          "indice de prix\u00a0: v\u00e9rifiez-le"
        )
      } else {
        paste0(
          "the price index given", unit, " does not look like a price index: ",
          "check it"
        )
      },
      class = "maplestats_warning"
    )
  }
}

# The average index of each whole period of `span` months.
average_index <- function(index, span) {
  index$points |>
    dplyr::summarise(
      level = mean(.data$level), known = dplyr::n(),
      .by = "period"
    ) |>
    dplyr::filter(.data$known == span / index$months)
}

# The index averaged over the period of `span` months that holds each date; NA
# where it does not cover the whole period.
index_at <- function(index, days, span) {
  index$points$period <- index$points$month %/% span
  averages <- average_index(index, span)
  averages$level[match(month_index(days) %/% span, averages$period)]
}

index_covers <- function(index) {
  paste0("It runs from ", index$first, " to ", index$last, ".")
}

date_list <- function(days) {
  paste0(
    paste(utils::head(days, 5), collapse = ", "),
    if (length(days) > 5) paste0(", ... ", max(days))
  )
}

#' Put a column in constant dollars
#'
#' Adds a column with the values of another in the dollars of a base period. You
#' choose what to deflate: no column is refused for its unit or title.
#'
#' Each value is multiplied by the average price index of the base period and
#' divided by the average of the index over the whole period the value covers:
#' its month, quarter, half-year or year. A day or a week takes the index of its
#' month, and the value of a series published every few years that of its year.
#' The length of the periods is the one the source states, else the spacing of
#' the dates.
#'
#' # Warnings
#'
#' A warning (class `maplestats_warning`) says when the column
#'
#' * is already real: constant or chained dollars, "at 2017 prices", a volume
#'   index, or a name that ends in `_real`;
#' * is not an amount of money: a percentage, an index, a count, a quantity per
#'   dollar, an exchange rate;
#' * has no known unit, as in a data frame of your own;
#' * covers fiscal or academic years, which are divided by the index of the
#'   calendar year of their date.
#'
#' It reads this in the unit, then in the names of the members, then in the
#' table's title, in English or French. The column is deflated all the same. A
#' message says when the values are for another place than Canada and you gave
#' no `index`, and a warning when the index you give does not look like one.
#'
#' # Periods without an index
#'
#' A value whose whole period the index does not cover, such as the current year
#' or a month whose index is not out yet, is `NA` in the new column, and a
#' warning gives the dates. It is an error when the index does not cover the
#' base, covers no value, or has longer periods than the data, or when the
#' column has no values.
#'
#' @param data A query, its tibble, or a data frame with a `ref_date` column of
#'   dates. Rows in a downloaded table need `collect()` first.
#' @param column The column to deflate, such as `value`.
#' @param base The year, quarter or month whose dollars the result is in:
#'   `2020`, `"2020-Q1"` or `"2020-03"`.
#' @param index The price index: a StatCan vector number, a query such as
#'   `maple_table("18-10-0004")` filtered to one place and one product, or a
#'   data frame with `ref_date` and `value`. One series, monthly, quarterly or
#'   annual. The
#'   default is the all-items Consumer Price Index for Canada, not seasonally
#'   adjusted (table 18-10-0004), read straight from Statistics Canada.
#' @param name The name of the new column; `<column>_real` by default.
#' @param lang `"en"` or `"fr"`: the language of the warnings and of the
#'   index's citation. That of the query by default.
#' @return The data as a tibble with the new column. [maple_citation()] also
#'   cites the index, and [maple_code()] says that its script leaves this step
#'   out.
#' @examplesIf interactive()
#' library(dplyr)
#'
#' # Average hourly wages in 2020 dollars
#' maple_table("14-10-0064") |>
#'   filter(
#'     geo == "Canada", wages == "Average hourly wage rate",
#'     type == "Both full- and part-time employees",
#'     ref_date >= "2015", ref_date <= "2024"
#'   ) |>
#'   maple_deflate(value, base = 2020)
#' @export
maple_deflate <- function(data, column, base, index = all_items_cpi,
                          name = NULL, lang = NULL) {
  data <- rows_of(data)
  column <- rlang::as_name(rlang::ensym(column))
  if (!is.data.frame(data) || !inherits(data[["ref_date"]], "Date")) {
    maplestats_abort(paste0(
      "maple_deflate() takes a query or a data frame with a `ref_date` ",
      "column of dates; collect() a downloaded table first."
    ))
  }
  if (!is.numeric(data[[column]])) {
    maplestats_abort(paste0("`", column, "` is not a column of numbers."))
  }
  period <- if (length(base) == 1) parse_period(base)
  if (is.null(period$ppy)) {
    maplestats_abort(paste0(
      "`base` is a year, a quarter or a month, such as 2020, \"2020-Q1\" or ",
      "\"2020-03\"."
    ))
  }
  lang <- rlang::arg_match0(
    lang %||% attr(data, "query")$lang %||% "en", c("en", "fr")
  )
  name <- name %||% paste0(column, "_real")

  # The months each value covers.
  facts <- column_facts(data, column)
  facts$day <- data$ref_date
  facts <- facts |>
    dplyr::mutate(
      months = dplyr::coalesce(.data$months, spacing_months(.data$day)),
      .by = "id"
    )
  used <- !is.na(data[[column]]) & !is.na(data$ref_date)
  if (!any(used)) {
    maplestats_abort(paste0("`", column, "` has no values to deflate."))
  }
  if (anyNA(facts$months[used])) {
    maplestats_abort(paste0(
      "How long a period each value of `", column, "` covers is not known: ",
      "load more periods."
    ))
  }

  prices <- read_price_index(index, lang)
  if (any(c(12 / period$ppy, facts$months[used]) < prices$months)) {
    maplestats_abort(paste0(
      "The price index has one value every ", prices$months, " months: too ",
      "few for the periods of `base` or of `", column, "`. Use a monthly index."
    ))
  }
  at_base <- index_at(prices, period$start, 12 / period$ppy)
  if (is.na(at_base)) {
    maplestats_abort(paste0(
      "The price index does not cover all of `base` (", base, "). ",
      index_covers(prices)
    ))
  }

  # The average index over the period of each value.
  level <- rep(NA_real_, nrow(data))
  for (span in unique(facts$months[used])) {
    rows <- used & facts$months == span
    level[rows] <- index_at(prices, data$ref_date[rows], span)
  }
  lacking <- sort(unique(data$ref_date[used & is.na(level)]))
  if (all(is.na(level[used]))) {
    maplestats_abort(paste0(
      "The price index does not cover the whole period of any value of `",
      column, "`: ", date_list(lacking), ". ", index_covers(prices)
    ))
  }
  if (length(lacking) > 0) {
    text <- if (lang == "fr") {
      c(
        name, " est manquant l\u00e0 o\u00f9 l'indice des prix ne couvre pas ",
        "toute la p\u00e9riode\u00a0: "
      )
    } else {
      c(
        name, " is missing where the price index does not cover the whole ",
        "period: "
      )
    }
    rlang::warn(
      paste(c(text, date_list(lacking)), collapse = ""),
      class = "maplestats_warning"
    )
  }

  warn_of_column(data, column, facts[used, ], lang)
  places <- setdiff(facts$place[used], c("", "Canada"))
  if (identical(index, all_items_cpi) && length(places) > 0) {
    places <- paste0(
      paste(utils::head(places, 3), collapse = "; "),
      if (length(places) > 3) "; ..."
    )
    text <- if (lang == "fr") {
      c(
        column, " porte sur ", places, ", d\u00e9flat\u00e9 avec l'IPC du ",
        "Canada. Pour celui de ce lieu, donnez \u00e0 `index` sa s\u00e9rie ",
        "\u00ab\u00a0Ensemble\u00a0\u00bb du tableau 18-10-0004."
      )
    } else {
      c(
        column, " is for ", places, ", deflated with Canada's CPI. For that ",
        "place's own, give `index` its All-items series of table 18-10-0004."
      )
    }
    rlang::inform(paste(text, collapse = ""), class = "maplestats_message")
  }
  citation <- unique(c(attr(data, "citation"), prices$citation))
  step <- paste0(
    "maple_deflate(", column, ", base = \"", base, "\", ",
    if (!identical(index, all_items_cpi)) "index = <your index>, ",
    "name = \"", name, "\")"
  )
  deflated <- c(attr(data, "deflated"), rlang::set_names(step, name))
  data <- tibble::as_tibble(data)
  data[[name]] <- data[[column]] * at_base / level
  attr(data, "citation") <- citation
  attr(data, "deflated") <- deflated
  data
}
