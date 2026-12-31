# OSFI financial returns, IRCC monthly tables and CRTC market tables. Which rows
# are asked of the server is worked out from filter() and slice_tail(); the rest
# runs here, after the rows arrive.

#' OSFI, IRCC and CRTC data as a query
#'
#' Like [maple_table()]: start a pipeline, use `filter()` and `slice_tail()`,
#' and print or use the query.
#'
#' `maple_osfi()` reads one return that banks and insurers file with OSFI, one
#' row per period, institution and data point. Find a data point's address with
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
#' `maple_crtc()` reads one table of the CRTC's mobile or fixed Internet sector
#' workbooks, one row per year and series; `ref_date` is 1 January of the year.
#'
#' @param return_id An OSFI return, e.g. `"banks:M4"`, or the `id` of an
#'   `"osfi"` row of [maple_search()].
#' @param data_point One or more data point addresses. `NULL` takes them from
#'   `filter(data_point == )`.
#' @param institution An institution's name or OSFI Id, or `"all"`. `NULL` is
#'   the industry total, unless `filter(institution == )` names some.
#' @param table An IRCC table id, e.g. `"ODP-PR-ProvImmCat"`, or a CRTC tab,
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
#' @inheritParams maple_table
#' @return A query object (class `maplestats_query`).
#' @examplesIf interactive()
#' library(dplyr)
#' maple_osfi("banks:M4", data_point = "0488") |>
#'   slice_tail(n = 12)
#' maple_ircc("ODP-PR-ProvImmCat", group_by = character(), period = "year") |>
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

federal_kinds <- c("osfi", "ircc", "crtc")

# IRCC's columns that are not dimensions.
ircc_measures <- c(
  "ref_date", "ref_period", "value", "cells", "suppressed_cells"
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
    crtc = crtc_requests(query, start, end)
  )
  list(requests = requests, local = local)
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
    payload <- call_server_tool(query$client, query$tool, arguments, "full")
    refuse_trimmed(payload, query$tool)
    payload
  })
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
    crtc = fetch_crtc(query, plan$requests)
  )
  data <- got$data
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
  if (length(plan$requests) != 1) {
    maplestats_abort(paste0(
      "This query takes several requests; narrow it to one data point and ",
      "institution to get its script."
    ))
  }
  arguments <- plan$requests[[1]]
  local <- plan$local

  # A tail sent as latest_n is already in the script.
  if (!is.null(arguments$latest_n)) {
    local <- purrr::discard(local, \(step) step$type == "tail")
  }
  list(tool = query$tool, arguments = arguments, local = step_text(local))
}
