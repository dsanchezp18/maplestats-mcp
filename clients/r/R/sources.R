# Sources other than StatCan and the Bank of Canada: CMHC, the Alberta Economic
# Dashboard and the Institut de la statistique du Quebec. Their conditions on
# columns run here, after the rows arrive.

#' CMHC, Alberta and Quebec data as a query
#'
#' Like [maple_table()]: start a pipeline, use `filter()` and `slice_tail()`,
#' and print or use the query.
#'
#' `maple_cmhc()` follows the argument names of the `cmhc` package (`survey`,
#' `series`, `dimension`, `breakdown`) with the names the CMHC portal uses, and
#' returns one row per period and category, with `value` and CMHC's `quality`
#' letter. It reads CMHC's portal and works without the MapleStats server;
#' `maple_alberta()` and `maple_quebec()` need the server. CMHC's default
#' dwelling type is rows with apartments. BC data are
#' best read with the `bcdata` package, which this package does not repeat.
#'
#' For `maple_alberta()`, conditions such as `geo_name == "Alberta"` and on
#' `ref_date` are sent to the dashboard's API; the columns keep the dashboard's
#' names in snake_case. `maple_quebec()` reads a whole table in the publisher's
#' layout, and in French unless you give `lang = "en"`.
#'
#' @param series A CMHC series, e.g. `"Vacancy Rate"`, `"Average Rent"` or
#'   `"Starts"`, or the `id` of a `"cmhc"` row of [maple_search()]
#'   (`"Primary Rental Market/Vacancy Rate (%)"`).
#' @param survey `"Rms"` (primary rental market), `"Srms"` (secondary), `"Scss"`
#'   (starts and completions), `"Seniors"` or the portal's own name. `NULL`
#'   finds it from the series.
#' @param dimension The column breakdown, e.g. `"Bedroom Type"`. `NULL` takes
#'   the first one the table offers.
#' @param breakdown The row breakdown: `"Historical Time Periods"` for a time
#'   series, or for example `"Provinces"`.
#' @param geography `"Canada"`, a province or a metropolitan area by name.
#' @param year,month A period, for a breakdown that is not a time series.
#' @param filters A named list of the table's own filters, e.g.
#'   `list(dwelling_type_desc_en = "Apartment")`.
#' @param table A table of the Alberta Economic Dashboard or of the Institut de
#'   la statistique du Quebec: the `id` of an `"ab_economic"` or `"isq"` row of
#'   [maple_search()].
#' @param lang `"en"` or `"fr"`: the language of names and labels. The default
#'   is English, and French for `maple_quebec()`.
#' @param client A client from [maple_client()], the MapleStats server to ask.
#'   `maple_cmhc()` uses it only for [maple_code()].
#' @return A query object (class `maplestats_query`).
#' @examplesIf interactive()
#' library(dplyr)
#' maple_cmhc("Vacancy Rate", geography = "Toronto") |>
#'   filter(bedroom_type == "Total", ref_date >= "2015")
#' maple_alberta("UnemploymentRates_14100287") |>
#'   filter(geo_name == "Alberta", sex == "Both sexes") |>
#'   slice_tail(n = 3)
#' @export
maple_cmhc <- function(series,
                       survey = NULL,
                       dimension = NULL,
                       breakdown = "Historical Time Periods",
                       geography = "Canada",
                       year = NULL,
                       month = NULL,
                       filters = list(),
                       lang = c("en", "fr"),
                       client = maple_default_client()) {
  arguments <- list(
    series = series, survey = survey, dimension = dimension,
    breakdown = breakdown, geography = geography, year = year, month = month,
    filters = filters
  )
  new_query(
    "cmhc", "cmhc_get_table_data", arguments, client, rlang::arg_match(lang)
  )
}

#' @rdname maple_cmhc
#' @export
maple_alberta <- function(table, lang = c("en", "fr"),
                          client = maple_default_client()) {
  new_query(
    "alberta", "ab_economic_get_data", list(table = table), client,
    rlang::arg_match(lang)
  )
}

#' @rdname maple_cmhc
#' @export
maple_quebec <- function(table, lang = c("fr", "en"),
                         client = maple_default_client()) {
  new_query(
    "quebec", "isq_get_table", list(table = table), client,
    rlang::arg_match(lang)
  )
}

# ---- CMHC --------------------------------------------------------------------

cmhc_surveys <- c(
  rms = "Primary Rental Market",
  srms = "Secondary Rental Market",
  scss = "New Housing Construction",
  seniors = "Seniors' Rental Housing"
)

# The one of `choices` that `asked` means: the same name, or the only one that
# starts with it ("Starts" is the actual count, not the annual rate).
pick <- function(asked, choices, what) {
  wanted <- spelling(asked)
  spelled <- spelling(choices)
  hit <- which(spelled == wanted)
  if (length(hit) == 0) {
    hit <- which(startsWith(spelled, wanted))
  }
  actual <- hit[endsWith(spelled[hit], " actual")]
  if (length(hit) > 1 && length(actual) == 1) {
    hit <- actual
  }
  if (length(unique(choices[hit])) != 1) {
    maplestats_abort(paste0(
      "`", what, "` = \"", asked, "\" is not one of: ",
      paste0("\"", unique(choices), "\"", collapse = ", "), "."
    ))
  }
  choices[[hit[[1]]]]
}

# The arguments cmhc_get_table_data takes, found from the names given.
cmhc_call <- function(query) {
  asked <- query$arguments
  ask <- function(tool, ...) {
    call_publisher(tool, list(..., lang = query$lang))
  }
  place <- list(geography_type = "Country", geography_id = "1")
  if (!spelling(asked$geography) %in% "canada") {
    provinces <- ask("cmhc_list_provinces")[["provinces"]]
    names <- purrr::map_chr(provinces, "name")
    hit <- which(spelling(names) == spelling(asked$geography))
    place <- if (length(hit) == 1) {
      list(geography_type = "Province", geography_id = provinces[[hit]][["id"]])
    } else {
      list(
        geography_type = "MetropolitanMajorArea",
        geography_id = asked$geography
      )
    }
  }

  categories <- do.call(
    ask, c(list("cmhc_list_categories"), place)
  )[["categories"]]
  surveys <- purrr::map_chr(categories, "category_level_1")
  # The id of a maple_search() row is "survey/series". A series name may hold a
  # slash itself, so only a survey's name before the first one splits it.
  series_asked <- asked$series
  survey <- asked$survey
  prefix <- stringr::str_remove(series_asked, "/.*$")
  joined <- stringr::str_detect(series_asked, "/") &&
    spelling(prefix) %in% spelling(surveys)
  if (joined) {
    survey <- survey %||% prefix
    series_asked <- stringr::str_remove(series_asked, "^[^/]*/")
  }
  if (!is.null(survey)) {
    code <- tolower(survey)
    wanted <- if (code %in% names(cmhc_surveys)) {
      cmhc_surveys[[code]]
    } else {
      survey
    }
    keep <- surveys == pick(wanted, surveys, "survey")
    categories <- categories[keep]
    surveys <- surveys[keep]
  }
  series <- purrr::map_chr(categories, "category_level_2")
  chosen <- pick(series_asked, series, "series")
  from <- unique(surveys[series == chosen])
  if (length(from) > 1) {
    maplestats_abort(paste0(
      "\"", chosen, "\" is in several surveys; give `survey`: ",
      paste0("\"", from, "\"", collapse = ", "), "."
    ))
  }
  category <- list(category_level_1 = from, category_level_2 = chosen)

  options <- do.call(
    ask, c(list("cmhc_get_table_options"), category, place)
  )[["field_options"]]
  side <- purrr::map_chr(options, \(option) option[["breakdown"]] %||% "")
  columns <- options[side == "column"]
  rows <- options[side == "row"]
  column_names <- purrr::map_chr(columns, "label")
  row_names <- purrr::map_chr(rows, "label")
  # The time series row is found by its field, whatever the language calls it.
  history <- startsWith("historical time periods", spelling(asked$breakdown))
  at <- if (history) {
    which(purrr::map_chr(rows, "row_field") == "TIMESERIES")
  }
  breakdown <- if (length(at) == 1) {
    row_names[[at]]
  } else {
    pick(asked$breakdown, row_names, "breakdown")
  }
  row <- rows[[match(breakdown, row_names)]]

  # Some tables have no column breakdown of their own: the row's field is it.
  if (length(columns) == 0 && is.null(asked$dimension)) {
    dimension <- "Category"
    column_field <- row$column_field
  } else {
    dimension <- asked$dimension %||% column_names[[1]]
    dimension <- pick(dimension, column_names, "dimension")
    column_field <- columns[[match(dimension, column_names)]]$column_field
  }

  arguments <- c(
    category,
    list(column_field = column_field, row_field = row$row_field),
    place,
    purrr::compact(list(
      year = asked$year, month = asked$month,
      filters = if (length(asked$filters) > 0) asked$filters,
      lang = if (query$lang == "fr") "fr"
    ))
  )
  list(arguments = arguments, dimension = dimension, breakdown = breakdown)
}

french_months <- c(
  "janvier", "fevrier", "mars", "avril", "mai", "juin", "juillet", "aout",
  "septembre", "octobre", "novembre", "decembre"
)

# The number of the one month that starts with `word`, in English or French:
# "october", "oct", "fevr"; NA for anything else.
month_named <- function(word) {
  starts <- stringr::str_starts(
    c(tolower(month.name), french_months), stringr::fixed(word)
  )
  found <- unique(rep(1:12, 2)[starts %in% TRUE])
  if (length(found) == 1) found else NA_integer_
}

# The first day of a period as CMHC writes them: "1990 October", "Oct 1990",
# "1990/Q4" or "1990"; in French "1990 octobre", "oct. 1990" or "1990/T4". NA
# for any other text.
period_date <- function(period) {
  text <- spelling(period)
  year <- stringr::str_extract(text, "^\\d{4}\\b|\\b\\d{4}$")
  rest <- stringr::str_match(
    text,
    "^(?:\\d{4} ([a-z]{3,})|([a-z]{3,}) \\d{4}|\\d{4} [qt]([1-4])|\\d{4})$"
  )
  word <- dplyr::coalesce(rest[, 2], rest[, 3])
  month <- dplyr::case_when(
    is.na(rest[, 1]) ~ NA_integer_,
    !is.na(rest[, 4]) ~ 3L * as.integer(rest[, 4]) - 2L,
    !is.na(word) ~ purrr::map_int(word, month_named),
    TRUE ~ 1L
  )
  dplyr::if_else(is.na(month), NA, sprintf("%s-%02d-01", year, month))
}

# The CMHC table with one row per period (or place) and category.
fetch_cmhc <- function(query) {
  call <- cmhc_call(query)
  payload <- call_publisher(query$tool, call$arguments)
  rows <- payload[["rows"]]
  long <- purrr::map(rows, \(row) {
    tibble::tibble(
      period = row[["period"]],
      category = names(row[["values"]]),
      value = purrr::map_dbl(
        row[["values"]], \(v) as.numeric(v[["value"]] %||% NA)
      ),
      quality = purrr::map_chr(
        row[["values"]], \(v) v[["flag"]] %||% NA_character_
      )
    )
  }) |>
    dplyr::bind_rows()
  if (nrow(long) == 0) {
    return(list(data = tibble::tibble(), payload = payload))
  }
  long$geography <- payload[["geography_name"]] %||% NA_character_
  if (!is.null(payload[["dwelling_type"]])) {
    long$dwelling_type <- payload[["dwelling_type"]]
  }
  place <- intersect(c("geography", "dwelling_type"), names(long))
  long <- long[c("period", place, "category", "value", "quality")]
  names(long)[names(long) == "category"] <- clean_name(call$dimension)

  dates <- period_date(long$period)
  if (anyNA(dates)) {
    names(long)[names(long) == "period"] <- clean_name(call$breakdown)
  } else {
    long$ref_date <- as.Date(dates)
    long$period <- NULL
    long <- long[c("ref_date", setdiff(names(long), "ref_date"))]
  }
  long$.series <- long[[clean_name(call$dimension)]]
  list(data = long, payload = payload)
}

# ---- Alberta -----------------------------------------------------------------

# Column conditions the dashboard's API can do (`column == "value"`) and the
# date range; every condition is applied again here.
alberta_request <- function(query, plan) {
  fields <- call_server_tool(
    query$client, "ab_economic_get_table_fields",
    list(table = query$arguments$table), "full"
  )[["columns"]]
  columns <- purrr::map_chr(fields, "name")
  filters <- list()
  for (step in plan$local) {
    if (step$type != "filter") next
    for (condition in step$conditions) {
      expr <- condition$expr
      compared <- is.call(expr) && length(expr) == 3 && is.name(expr[[2]]) &&
        as.character(expr[[1]])[[1]] %in% compare_ops
      if (!compared) next
      # `date` is this package's copy of `ref_date`, not the dashboard's field.
      named <- setdiff(as.character(expr[[2]]), "date")
      at <- which(clean_names(columns) %in% named)
      if (length(at) != 1) next
      value <- as.character(rlang::eval_tidy(expr[[3]], env = condition$env))
      values <- as.character(unlist(fields[[at]][["values"]]))
      if (!isTRUE(fields[[at]][["values_truncated"]]) && length(values) > 0) {
        check_values(setdiff(value, values), values, columns[[at]])
      }
      if (identical(expr[[1]], quote(`==`)) && length(value) == 1) {
        filters[[columns[[at]]]] <- value
      }
    }
  }
  purrr::compact(list(
    table = query$arguments$table,
    filters = if (length(filters) > 0) filters,
    start_date = plan$start,
    end_date = plan$end,
    limit = 2000,
    lang = if (query$lang == "fr") "fr"
  ))
}

# The dashboard sends the newest rows first cut: page back by date, leaving out
# the oldest date of a cut page so that no date is read in part.
fetch_alberta <- function(query, plan) {
  arguments <- alberta_request(query, plan)
  pages <- list()
  repeat {
    payload <- call_server_tool(query$client, query$tool, arguments, "full")
    page <- rows_to_tibble(payload[["rows"]])
    # The counts say it: the note's wording differs between languages.
    if (payload[["returned_count"]] >= payload[["total_rows"]]) {
      pages <- c(pages, list(page))
      break
    }
    oldest <- min(page$date)
    page <- page[page$date > oldest, ]
    if (nrow(page) == 0 || length(pages) >= max_pages) {
      maplestats_abort(paste0(
        "This is more than the dashboard sends. Narrow it with ",
        "filter(ref_date >= ) or one value, e.g. filter(geo_name == )."
      ))
    }
    pages <- c(pages, list(page))
    arguments$end_date <- stringr::str_sub(oldest, 1, 10)
  }
  data <- dplyr::bind_rows(rev(pages))
  if (nrow(data) > 0) {
    names(data)[names(data) == "date"] <- "ref_date"
    data$ref_date <- as.Date(stringr::str_sub(data$ref_date, 1, 10))
    keys <- setdiff(names(data), c("ref_date", "value"))
    data$.series <- do.call(paste, c(list(""), data[keys]))
  }
  if (length(pages) > 1) {
    payload[["provenance"]][["limits"]] <- NULL
  }
  list(data = data, payload = payload)
}

# ---- Quebec ------------------------------------------------------------------

fetch_quebec <- function(query) {
  arguments <- list(
    table = query$arguments$table, lang = query$lang, max_rows = 5000
  )
  pages <- list()
  offset <- 0
  repeat {
    page <- withCallingHandlers(
      get_rows(query$tool, c(arguments, offset = offset), query$client),
      maplestats_warning = function(warning) rlang::cnd_muffle(warning)
    )
    pages <- c(pages, list(page))
    offset <- offset + nrow(page)
    total <- attr(pages[[1]], "left_out")[["total_rows"]]
    if (nrow(page) == 0 || is.null(total) || offset >= total) break
    if (length(pages) >= max_pages) {
      maplestats_abort("This table is too long to read in one query.")
    }
  }
  list(data = dplyr::bind_rows(pages), first = pages[[1]])
}

check_category <- function(data, condition) {
  expr <- condition$expr
  compared <- is.call(expr) && length(expr) == 3 && is.name(expr[[2]]) &&
    as.character(expr[[1]])[[1]] %in% compare_ops
  column <- if (compared) as.character(expr[[2]])
  text <- purrr::keep(names(data), \(name) is.character(data[[name]]))
  if (compared && column %in% setdiff(text, c("ref_date", "value"))) {
    asked <- as.character(rlang::eval_tidy(expr[[3]], env = condition$env))
    check_values(setdiff(asked, data[[column]]), unique(data[[column]]), column)
  }
}

# Run a CMHC, Alberta or Quebec query.
run_source <- function(query) {
  plan <- plan_query(query)
  got <- switch(query$kind,
    cmhc = fetch_cmhc(query),
    alberta = fetch_alberta(query, plan),
    quebec = fetch_quebec(query)
  )
  data <- got$data
  for (step in plan$local) {
    if (query$kind == "cmhc" && step$type == "filter") {
      for (condition in step$conditions) {
        check_category(got$data, condition)
      }
    }
    data <- apply_step(data, step)
  }
  data <- data[names(data) != ".series"]

  if (query$kind == "quebec") {
    attr(data, "citation") <- attr(got$first, "citation")
    attr(data, "provenance") <- attr(got$first, "provenance")
  } else {
    attr(data, "citation") <- result_citation(got$payload)
    attr(data, "provenance") <- result_provenance(got$payload)
  }
  data
}
