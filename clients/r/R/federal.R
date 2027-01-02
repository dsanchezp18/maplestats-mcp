# OSFI financial returns, IRCC monthly tables and CRTC market tables. Which rows
# are asked of the server is worked out from filter() and slice_tail(); the rest
# runs here, after the rows arrive.

#' OSFI, IRCC and CRTC data as a query
#'
#' Like [maple_table()]: start a pipeline, use `filter()` and `slice_tail()`,
#' and print or use the query. All three need the MapleStats server.
#'
#' `maple_osfi()` reads one return that banks and insurers file with OSFI, with
#' rows by period, institution and data point; OSFI publishes some periods twice
#' under different labels (banks:M4 in late 2017), and a query warns of them.
#' With `institution = "all"`, `slice_tail(n = )` keeps the n latest periods of
#' each institution, closed ones too; the history is read a year a request,
#' which takes about a minute. Find a data point's address with
#' `maple_query("osfi_search_data_points", return_id = "banks:M4", query =
#' "total assets")`. OSFI's files state no unit, and the newest month of an
#' industry total can be badly incomplete: each query warns you of both.
#' Monthly returns give `ref_date` as a `Date`; quarterly returns have fiscal
#' quarters only, so `ref_date` is text such as `"2026-Q1"`.
#'
#' `maple_ircc()` reads an IRCC monthly table. A condition with one value on a
#' dimension, such as `province_territory == "Alberta"`, and the years of a
#' condition on `ref_date` are sent to the server, which sums what is left.
#' Counts from 1 to 4 are suppressed by IRCC: `value` counts them as 0 and
#' `suppressed_cells` says how many there are. `ref_date` is the first day of
#' the month, quarter or year.
#'
#' One reply holds a few hundred rows (about 600) and a query reads older ones
#' a whole year at a time, so a single year must fit in one reply. With a table
#' of many dimensions, give `group_by`, a condition on a dimension or
#' `period = "year"`; a year alone may still be too big. The year-end
#' (December 31) tables hold `"Total"` rows beside their parts: filter them out
#' before summing, or drop that dimension with `group_by`, so IRCC's own total
#' is used.
#'
#' `maple_crtc()` reads one table of the CRTC's mobile or fixed Internet sector
#' workbooks, one row per year and series; `ref_date` is 1 January of the year.
#'
#' @param return_id An OSFI return, e.g. `"banks:M4"`, or the `id` of an
#'   `"osfi"` row of [maple_search()].
#' @param data_point One or more data point addresses. `NULL` takes them from
#'   `filter(data_point == )`.
#' @param institution An institution's name or OSFI Id, or `"all"`. `NULL` is
#'   the industry total, unless `filter(institution == )` names some.
#' @param table An IRCC table id, e.g. `"ODP-PR-PT_IMMCAT"`, or a CRTC tab,
#'   e.g. `"MB-F12"`: the `id` of an `"ircc_monthly"` or `"telecom"` row of
#'   [maple_search()].
#' @param group_by The dimensions to keep; the others are summed over.
#'   `character()` gives one total per period and `NULL` keeps them all.
#' @param period `"month"`, `"quarter"` or `"year"`; `NULL` is the table's
#'   finest.
#' @param filters A named list of dimension values, one each, e.g.
#'   `list(province_territory = "Alberta")`.
#' @param sector `"mobile"` or `"internet"`; `NULL` reads it from the tab's
#'   name (`N-` tabs are Internet).
#' @param series Keep the rows whose label holds these words.
#' @param lang `"en"` or `"fr"`: the language of names and labels.
#' @param client A client from [maple_client()], the MapleStats server to ask.
#' @return A query object (class `maplestats_query`).
#' @examplesIf interactive()
#' library(dplyr)
#' maple_osfi("banks:M4", data_point = "0488") |>
#'   slice_tail(n = 12)
#' maple_ircc("ODP-PR-PT_IMMCAT", group_by = character(), period = "year") |>
#'   filter(province_territory == "Alberta", ref_date >= "2020")
#' maple_crtc("MB-F12") |>
#'   slice_tail(n = 5)
#' @export
maple_osfi <- function(return_id,
                       data_point = NULL,
                       institution = NULL,
                       lang = c("en", "fr"),
                       client = maple_default_client()) {
  arguments <- list(
    return_id = return_id, data_point = data_point, institution = institution
  )
  new_query(
    "osfi", "osfi_get_data", arguments, client, rlang::arg_match(lang)
  )
}

#' @rdname maple_osfi
#' @export
maple_ircc <- function(table,
                       group_by = NULL,
                       period = NULL,
                       filters = list(),
                       lang = c("en", "fr"),
                       client = maple_default_client()) {
  arguments <- list(
    table = table, group_by = group_by, period = period, filters = filters
  )
  new_query(
    "ircc", "ircc_monthly_query", arguments, client, rlang::arg_match(lang)
  )
}

#' @rdname maple_osfi
#' @export
maple_crtc <- function(table,
                       sector = NULL,
                       series = NULL,
                       lang = c("en", "fr"),
                       client = maple_default_client()) {
  arguments <- list(table = table, sector = sector, series = series)
  new_query(
    "crtc", "telecom_get_market_table", arguments, client,
    rlang::arg_match(lang)
  )
}

federal_kinds <- c(
  "osfi", "ircc", "crtc", "trade", "census", "climate", "worldbank", "oecd"
)

# IRCC's columns that are not dimensions.
ircc_measures <- c(
  "ref_date", "ref_period", "date", "value", "cells", "suppressed_cells"
)

# `column == x` or `column %in% x` as the column and values, else NULL.
picked <- function(condition) {
  expr <- condition$expr
  if (!is.call(expr) || length(expr) != 3 || !is.name(expr[[2]])) {
    return(NULL)
  }
  if (!as.character(expr[[1]])[[1]] %in% c("==", "%in%")) {
    return(NULL)
  }
  values <- as.character(rlang::eval_tidy(expr[[3]], env = condition$env))
  list(column = as.character(expr[[2]]), values = unique(values))
}

# Whether the server can select these rows itself.
sendable <- function(kind, pick, asked) {
  if (kind == "trade") {
    open <- switch(pick$column,
      hs_code = ,
      partner = ,
      province = is.null(asked[[pick$column]]),
      FALSE
    )
    return(open)
  }
  if (kind == "census") {
    open <- switch(pick$column,
      geo = ,
      geography = is.null(asked$geography),
      characteristic_code = is.null(asked$characteristic),
      FALSE
    )
    return(open)
  }
  if (kind == "osfi") {
    open <- switch(pick$column,
      data_point = is.null(asked$data_point),
      institution = is.null(asked$institution) || asked$institution == "all",
      FALSE
    )
    return(open)
  }
  kind == "ircc" && length(pick$values) == 1 &&
    !pick$column %in% c(ircc_measures, names(asked$filters))
}

# A day as the fiscal or calendar quarter that holds it.
day_quarter <- function(day) {
  month <- as.integer(stringr::str_sub(day, 6, 7))
  paste0(stringr::str_sub(day, 1, 4), "-Q", (month + 2) %/% 3)
}

# What a federal query asks of the server (one argument list per request) and
# the steps left to run here.
federal_plan <- function(query) {
  asked <- query$arguments
  chosen <- list()
  start <- NULL
  end <- NULL
  local <- list()
  tail_n <- NULL
  narrowed <- FALSE
  for (step in plan_query(query)$local) {
    if (step$type == "tail") {
      if (is.null(tail_n) && !narrowed) tail_n <- step$n
      narrowed <- TRUE
      local <- c(local, list(step))
      next
    }
    tailed <- any(purrr::map_chr(local, "type") == "tail")
    kept <- list()
    for (condition in step$conditions) {
      pick <- picked(condition)
      send <- !is.null(pick) && sendable(query$kind, pick, asked) &&
        is.null(chosen[[pick$column]])
      if (send) {
        chosen[[pick$column]] <- pick$values
        next
      }
      date <- date_comparison(condition$expr, condition$env)
      if (!tailed && !is.null(date) && date$op %in% comparisons[1:5]) {
        # A year or month stands for its first to its last day.
        if (date$op %in% c(">=", ">", "==")) {
          start <- max(start, as_day(date$value, date$op == ">"))
        }
        if (date$op %in% c("<=", "<", "==")) {
          end <- min(end, as_day(date$value, date$op != "<"))
        }
      }
      kept <- c(kept, list(condition))
    }
    if (length(kept) > 0) {
      narrowed <- TRUE
      local <- c(local, list(list(type = "filter", conditions = kept)))
    }
  }
  requests <- switch(query$kind,
    osfi = osfi_requests(query, chosen, start, end, tail_n),
    ircc = ircc_requests(query, chosen, start, end),
    crtc = crtc_requests(query, start, end),
    trade = trade_requests(query, chosen, start, end, tail_n),
    census = census_requests(query, chosen),
    climate = climate_requests(query, start, end, tail_n),
    worldbank = worldbank_requests(query, start, end, tail_n),
    oecd = oecd_requests(query, start, end, tail_n)
  )
  list(requests = requests, local = local, latest = tail_n)
}

every_institution <- function(institutions) {
  any(tolower(institutions) == "all")
}

local_institution <- function(query) {
  purrr::some(query$steps, \(step) {
    purrr::some(step$conditions, \(condition) {
      expr <- rlang::quo_get_expr(condition)
      "institution" %in% all.vars(expr) && is.null(picked(list(
        expr = expr, env = rlang::quo_get_env(condition)
      )))
    })
  })
}

# Whether a request needs the history of every institution.
whole_history <- function(query, arguments) {
  every_institution(arguments$institution) &&
    is.null(arguments$start) && is.null(arguments$end) &&
    (local_institution(query) ||
       purrr::some(query$steps, \(step) step$type == "tail"))
}

# Every institution's rows of one data point, a calendar year a request, from
# the newest year back to the first year with none.
osfi_history <- function(query, arguments) {
  ask <- function(extra) {
    call_server_tool(query$client, query$tool, c(arguments, extra), "full")
  }
  newest <- ask(list(latest_n = 1))[["rows"]][[1]][["ref_date"]]
  year <- as.integer(substr(newest, 1, 4))
  quarterly <- grepl("Q", newest)
  payloads <- list()
  repeat {
    bounds <- paste0(year, if (quarterly) c("-Q1", "-Q4") else c("-01", "-12"))
    payload <- rlang::try_fetch(
      ask(list(start = bounds[[1]], end = bounds[[2]])),
      maplestats_error = \(error) {
        missing <- "no (rows|periods) in|aucune (ligne|p\u00e9riode)"
        if (!stringr::str_detect(conditionMessage(error), missing)) {
          rlang::zap()
        }
        NULL
      }
    )
    if (is.null(payload)) {
      return(payloads)
    }
    payloads <- c(list(payload), payloads)
    year <- year - 1L
  }
}

# One request per data point and institution, so that latest_n counts the
# periods of each series.
osfi_requests <- function(query, chosen, start, end, tail_n) {
  asked <- query$arguments
  points <- chosen$data_point %||% asked$data_point
  if (length(points) == 0) {
    maplestats_abort(paste0(
      "Give data_point, or filter(data_point == ). Find addresses with ",
      "maple_query(\"osfi_search_data_points\", return_id = \"",
      asked$return_id, "\", query = \"total assets\")."
    ))
  }
  institutions <- chosen$institution %||% asked$institution

  # A test run here, such as str_detect(), needs every institution's rows.
  if (is.null(institutions) && local_institution(query)) {
    institutions <- "all"
  }

  # A quarterly return takes fiscal quarters, not days.
  if (!is.null(start) || !is.null(end)) {
    listed <- call_server_tool(
      query$client, "osfi_list_returns", list(), "full"
    )
    quarterly <- purrr::some(listed[["returns"]], \(r) {
      identical(toupper(r$return_id), toupper(asked$return_id)) &&
        r$frequency == "quarterly"
    })
    if (quarterly) {
      start <- if (!is.null(start)) day_quarter(start)
      end <- if (!is.null(end)) day_quarter(end)
    }
  }
  one <- function(institution, point) {
    bounded <- !is.null(start) || !is.null(end)
    purrr::compact(list(
      return_id = asked$return_id,
      data_point = point,
      institution = institution,
      latest_n = if (!bounded) tail_n,
      start = start,
      end = end,
      lang = if (query$lang == "fr") "fr"
    ))
  }
  # latest_n counts the periods of the whole request, so for every institution
  # the history is read year by year and the latest of each is cut here.
  if (!is.null(tail_n) && every_institution(institutions) &&
        is.null(start) && is.null(end)) {
    tail_n <- NULL
  }
  wanted <- expand.grid(
    point = points, institution = institutions %||% NA_character_,
    stringsAsFactors = FALSE
  )
  if (nrow(wanted) > max_series) {
    maplestats_abort("That is more series than a query fetches; narrow it.")
  }
  purrr::map2(wanted$institution, wanted$point, \(who, point) {
    one(if (!is.na(who)) who, point)
  })
}

ircc_requests <- function(query, chosen, start, end) {
  asked <- query$arguments
  filters <- c(asked$filters, purrr::map(chosen, 1))
  arguments <- purrr::compact(list(
    table_id = asked$table,
    filters = if (length(filters) > 0) as.list(filters),
    period = asked$period,
    year_from = if (!is.null(start)) as.integer(substr(start, 1, 4)),
    year_to = if (!is.null(end)) as.integer(substr(end, 1, 4)),
    sort = "period",
    limit = 5000,
    lang = if (query$lang == "fr") "fr"
  ))

  # An empty group_by asks for one total per period, so it is not dropped.
  if (!is.null(asked$group_by)) {
    arguments$group_by <- I(asked$group_by)
  }
  list(arguments)
}

crtc_requests <- function(query, start, end) {
  asked <- query$arguments
  internet <- stringr::str_detect(stringr::str_to_upper(asked$table), "^N-")
  list(purrr::compact(list(
    table = asked$table,
    sector = asked$sector %||% if (internet) "internet" else "mobile",
    series = asked$series,
    from_year = if (!is.null(start)) as.integer(substr(start, 1, 4)),
    to_year = if (!is.null(end)) as.integer(substr(end, 1, 4)),
    lang = if (query$lang == "fr") "fr"
  )))
}

# A reply that left rows out is never passed on.
refuse_trimmed <- function(payload, tool) {
  if (trimmed(payload, NULL)) {
    limits <- paste(payload[["provenance"]][["limits"]], collapse = " ")
    maplestats_abort(paste(
      paste0(tool, " could not return all the rows asked for:"), limits,
      "Narrow the query with filter() or slice_tail()."
    ))
  }
}

field_text <- function(rows, name) {
  purrr::map_chr(rows, \(row) as.character(row[[name]] %||% NA))
}

field_number <- function(rows, name) {
  purrr::map_dbl(rows, \(row) as.numeric(row[[name]] %||% NA))
}

fetch_osfi <- function(query, requests) {
  payloads <- purrr::map(requests, \(arguments) {
    if (whole_history(query, arguments)) {
      return(osfi_history(query, arguments))
    }
    payload <- call_server_tool(query$client, query$tool, arguments, "full")
    refuse_trimmed(payload, query$tool)
    list(payload)
  }) |>
    purrr::list_flatten()
  rows <- purrr::map(payloads, "rows") |>
    purrr::list_flatten()
  dates <- field_text(rows, "ref_date")
  data <- tibble::tibble(
    ref_date = dates,
    institution = field_text(rows, "institution"),
    data_point = field_text(rows, "data_point"),
    label = field_text(rows, "label"),
    value = field_number(rows, "value")
  )
  if (!any(stringr::str_detect(dates, "Q"))) {
    data$ref_date <- as.Date(dates)
  }
  data$.series <- paste(data$institution, data$data_point)

  # No unit, and the newest period of a total can be incomplete.
  notes <- unique(purrr::map_chr(payloads, \(payload) {
    paste0(
      payload[["provenance"]][["coverage"]], " (", payload[["period_basis"]],
      ")"
    )
  }))
  rlang::warn(paste(notes, collapse = " "), class = "maplestats_warning")
  keys <- data[c("ref_date", "institution", "data_point")]
  twice <- unique(as.character(keys$ref_date[duplicated(keys)]))
  if (length(twice) > 0) {
    rlang::warn(paste0(
      length(twice), " period(s) have two or more rows for one institution ",
      "and data point, under different labels, as OSFI publishes them (",
      paste(utils::head(sort(twice), 3), collapse = ", "),
      "): pick by label before summing or plotting."
    ), class = "maplestats_warning")
  }
  list(data = data, payloads = payloads, note = notes)
}

# A period as the first day it covers.
period_start <- function(periods) {
  quarter <- stringr::str_match(periods, "^(\\d{4})-Q([1-4])$")
  month <- 3L * as.integer(quarter[, 3]) - 2L
  text <- dplyr::case_when(
    !is.na(month) ~ sprintf("%s-%02d-01", quarter[, 2], month),
    stringr::str_length(periods) == 4 ~ paste0(periods, "-01-01"),
    stringr::str_length(periods) == 7 ~ paste0(periods, "-01")
  )
  as.Date(text)
}

# A quarter or year row is the total of all its months, so a condition that
# holds for some of those months and not others would pass a whole total off as
# part of it. Every condition is tried with ref_date moved to each month.
refuse_partial <- function(data, period, local) {
  months <- c(year = 12L, quarter = 3L)[period %||% ""]
  if (is.na(months) || is.null(data$ref_date) || nrow(data) == 0) {
    return(invisible())
  }
  data$.row <- seq_len(nrow(data))
  later <- function(dates, by) {
    total <- as.integer(format(dates, "%Y")) * 12L +
      as.integer(format(dates, "%m")) - 1L + by
    as.Date(ifelse(
      is.na(dates), NA_character_,
      sprintf("%d-%02d-01", total %/% 12L, total %% 12L + 1L)
    ))
  }
  conditions <- unlist(purrr::map(local, "conditions"), recursive = FALSE)
  for (condition in conditions) {
    kept <- purrr::map(seq_len(months) - 1L, \(by) {
      data$ref_date <- later(data$ref_date, by)
      step <- list(type = "filter", conditions = list(condition))
      apply_step(data, step)$.row
    })
    if (length(unique(kept)) > 1) {
      maplestats_abort(paste0(
        rlang::as_label(condition$expr), " keeps only part of a ", period,
        ", and each row is the total of all of it. Use period = \"month\", ",
        "or bounds on whole periods."
      ))
    }
  }
}

# The server sends at most 5,000 rows, the newest ones: older years are asked
# for again until every matching row is in.
fetch_ircc <- function(query, requests) {
  arguments <- requests[[1]]
  pages <- list()
  rows <- list()
  repeat {
    payload <- call_server_tool(query$client, query$tool, arguments, "full")
    pages <- c(pages, list(payload))
    got <- payload[["rows"]]
    if (payload[["total_matched"]] <= length(got)) {
      rows <- c(got, rows)
      break
    }
    years <- stringr::str_sub(field_text(got, "period"), 1, 4)
    later <- got[years > min(years)]
    stuck <- anyNA(years) || length(later) == 0 || length(pages) >= max_pages
    if (stuck) {
      maplestats_abort(paste0(
        payload[["total_matched"]], " rows match, more than one call returns. ",
        "Narrow it with filter() on a dimension, fewer group_by ",
        "dimensions or period = \"year\"."
      ))
    }
    rows <- c(later, rows)
    arguments$year_to <- as.integer(min(years))
  }

  periods <- field_text(rows, "period")
  data <- tibble::tibble(ref_date = period_start(periods))
  keys <- unique(unlist(purrr::map(rows, \(row) names(row[["dimensions"]]))))
  for (key in keys) {
    data[[key]] <- purrr::map_chr(
      rows, \(row) as.character(row[["dimensions"]][[key]] %||% NA)
    )
  }
  data$value <- field_number(rows, "value")
  data$cells <- as.integer(field_number(rows, "cells"))
  data$suppressed_cells <- as.integer(field_number(rows, "suppressed_cells"))
  data$.series <- do.call(paste, c(list(rep("", nrow(data))), data[keys]))
  if (all(is.na(periods))) {
    data$ref_date <- NULL
  }

  # A quarter or year summed from fewer months reads as a drop.
  note <- pages[[1]][["note"]]
  partial <- stringr::str_extract(note, paste0(
    "(Partial periods?|P\u00e9riodes? partielles?)[\\s\\S]*?",
    "(with no counts\\.|sans effectif\\.)"
  ))
  if (!is.na(partial)) {
    rlang::warn(partial, class = "maplestats_warning")
  }
  totals <- rows_to_tibble(pages[[1]][["published_totals"]])
  list(data = data, payloads = pages, note = note, totals = totals)
}

fetch_crtc <- function(query, requests) {
  payload <- call_server_tool(query$client, query$tool, requests[[1]], "full")
  refuse_trimmed(payload, query$tool)
  rows <- payload[["observations"]]
  data <- tibble::tibble(
    ref_date = as.Date(sprintf("%.0f-01-01", field_number(rows, "year"))),
    block = field_text(rows, "block"),
    series = field_text(rows, "series"),
    qualifier = field_text(rows, "qualifier"),
    value = field_number(rows, "value"),
    as_published = field_text(rows, "as_published"),
    mobile_phone_only = purrr::map_lgl(rows, \(r) isTRUE(r$mobile_phone_only))
  )
  data$.series <- paste(data$block, data$series, data$qualifier)

  # Years that do not compare, and shares written as fractions.
  note <- paste(payload[["provenance"]][["limits"]], collapse = " ")
  if (nzchar(note)) {
    rlang::inform(note, class = "maplestats_message")
  }
  list(data = data, payloads = list(payload), note = note)
}

# Run an OSFI, IRCC or CRTC query.
run_federal <- function(query) {
  plan <- federal_plan(query)
  got <- switch(query$kind,
    osfi = fetch_osfi(query, plan$requests),
    ircc = fetch_ircc(query, plan$requests),
    crtc = fetch_crtc(query, plan$requests),
    trade = fetch_trade(query, plan$requests),
    census = fetch_census(query, plan$requests),
    climate = fetch_climate(query, plan$requests, plan$latest),
    worldbank = fetch_countries(query, plan$requests),
    oecd = fetch_countries(query, plan$requests)
  )
  data <- got$data
  if (query$kind == "ircc") {
    refuse_partial(data, got$payloads[[1]][["period"]], plan$local)
  }
  if (query$kind == "trade") {
    refuse_partial(data, query$arguments$period, plan$local)
  }
  for (step in plan$local) {
    data <- apply_step(data, step)
  }
  data <- data[names(data) != ".series"]
  attr(data, "citation") <- unique(unlist(
    purrr::map(got$payloads, result_citation)
  ))
  attr(data, "provenance") <- result_provenance(got$payloads[[1]])
  attr(data, "note") <- got$note
  attr(data, "published_totals") <- if (length(got$totals) > 0) got$totals
  data
}

# The call maple_code() asks a script for.
federal_script <- function(query) {
  plan <- federal_plan(query)
  if (length(plan$requests) != 1 ||
        (query$kind == "osfi" && whole_history(query, plan$requests[[1]]))) {
    maplestats_abort(paste0(
      "This query takes several requests; narrow it to one series to get ",
      "its script."
    ))
  }
  arguments <- plan$requests[[1]]
  local <- plan$local
  if (query$kind == "climate") {
    check_one_page(query, arguments, plan$latest)
  }

  # A tail sent as latest_n is already in the script.
  if (!is.null(arguments$latest_n)) {
    local <- purrr::discard(local, \(step) step$type == "tail")
  }
  list(tool = query$tool, arguments = arguments, local = step_text(local))
}
