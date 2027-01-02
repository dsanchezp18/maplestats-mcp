# Trade, the Census, climate stations, the World Bank and the OECD. They share
# the machinery of federal.R: filter() and slice_tail() are turned into the
# server's arguments where it can take them, and the rest runs here.

#' Trade, census, climate and international data as a query
#'
#' Like [maple_table()]: start a pipeline, use `filter()` and `slice_tail()`,
#' and print or use the query. Nothing is ever returned in part: what cannot be
#' fetched whole is an error. All five need the MapleStats server.
#'
#' `maple_trade()` reads Canada's merchandise trade by Harmonized System (HS)
#' code from Statistics Canada's CIMT database: customs basis, not seasonally
#' adjusted, current Canadian dollars in `value`. For headline totals use table
#' 12-10-0011 with [maple_table()]. `hs_code` is 2 (chapter), 4, 6, 8 or 10
#' digits and matches by prefix. `partner` is a country name or two-letter
#' code; `NULL` is all countries together. `province` is the province of origin
#' (exports) or of clearance (imports), `"provinces"` for each one, and `NULL`
#' for Canada. `period = "year"` sums calendar years (`months_covered` says how
#' many months are published). A month with no trade has no row, and
#' `slice_tail(n = )` keeps the latest `n` published months or years. Long
#' spans are read in several requests. CIMT is a web application's service,
#' not a published API: StatCan may block it or its code lists, and the error
#' or message then says so. No script is available from [maple_code()].
#'
#' `maple_census()` reads 2021 Census Profile values, one row per geography and
#' characteristic. `characteristic` is one or more characteristic numbers; find
#' them with `maple_query("statcan_census_profile_search_characteristic",
#' query = "median income")`. `geography` is a place name such as
#' `"Calgary"` (read as the city: give `level = "census_metro_areas"` for the
#' metro area) or a DGUID. Values are randomly rounded by StatCan, and a pair
#' the profile does not publish is missing (a warning says which). Censuses
#' before 2021 are not covered here: StatCan blocks scripted downloads of them.
#'
#' `maple_climate()` reads Environment and Climate Change Canada's station
#' records: temperatures in degrees Celsius, `precip` and `rain` in mm, `snow`
#' in cm. `station` is a climate identifier, e.g. `"3031092"` (Calgary
#' International); find one with `maple_query("eccc_query_items",
#' collection_id = "climate-stations", bbox = c(-114.2, 50.9, -113.9, 51.2))`.
#' The `_flag` columns carry ECCC's marks (for example estimated or trace).
#'
#' `maple_worldbank()` reads one World Development Indicators series, annual,
#' for Canada and the OECD members named in `compare` or in
#' `filter(country_code %in% )`; `"G7"` and `"OECD"` (the World Bank's
#' aggregate) work too. `indicator` holds the series' name, which states its
#' unit.
#'
#' `maple_oecd()` compares Canada with other countries on one named OECD
#' indicator, e.g. `"unemployment_rate"`, `"inflation"`, `"real_gdp_growth"`
#' or `"gdp_per_capita"` (see `maple_search_tools("oecd compare")`). The
#' Economic Outlook indicators include OECD projections for years not yet
#' over; a message says so. The OECD limits downloads per hour.
#'
#' @param direction `"imports"` or `"exports"`.
#' @param hs_code One or more HS codes, or give them in `filter(hs_code == )`.
#' @param partner,province See above; or give them in `filter()`.
#' @param hs_level `"hs6"` (6 digits, both directions) or `"national"`
#'   (Canada's 8 or 10 digit codes).
#' @param period `"month"` or `"year"`.
#' @param characteristic,geography Census characteristic numbers and places;
#'   or give them in `filter(characteristic_code %in% )` and
#'   `filter(geography == )`.
#' @param level A census geography level, e.g. `"census_divisions"`; `NULL`
#'   is read from the name.
#' @param gender `"total"`, `"men"` or `"women"`.
#' @param statistic `"counts"` or `"rate"`.
#' @param station One or more climate identifiers.
#' @param frequency `"daily"` or `"monthly"`.
#' @param indicator A World Bank code such as `"NY.GDP.PCAP.PP.KD"`, or an
#'   OECD indicator name.
#' @param compare Countries (ISO3), or `"G7"`.
#' @param lang `"en"` or `"fr"`: the language of names and labels.
#' @param client A client from [maple_client()], the MapleStats server to ask.
#' @return A query object (class `maplestats_query`).
#' @examplesIf interactive()
#' library(dplyr)
#' maple_trade("imports", "870323", partner = "MX") |>
#'   slice_tail(n = 12)
#' maple_census(c(1, 229), c("Calgary", "Edmonton"))
#' maple_climate("3031092") |>
#'   filter(ref_date >= "2026-01", ref_date <= "2026-03")
#' maple_worldbank("NY.GDP.PCAP.PP.KD", compare = "G7") |>
#'   filter(ref_date >= "2015")
#' maple_oecd("unemployment_rate", compare = c("USA", "GBR")) |>
#'   filter(ref_date >= "2015")
#' @export
maple_trade <- function(direction,
                        hs_code = NULL,
                        partner = NULL,
                        province = NULL,
                        hs_level = c("hs6", "national"),
                        period = c("month", "year"),
                        lang = c("en", "fr"),
                        client = maple_default_client()) {
  arguments <- list(
    direction = rlang::arg_match0(direction, c("imports", "exports")),
    hs_code = hs_code, partner = partner, province = province,
    hs_level = rlang::arg_match(hs_level), period = rlang::arg_match(period)
  )
  new_query(
    "trade", "cimt_get_trade", arguments, client, rlang::arg_match(lang)
  )
}

#' @rdname maple_trade
#' @export
maple_census <- function(characteristic = NULL,
                         geography = NULL,
                         level = NULL,
                         gender = c("total", "men", "women"),
                         statistic = c("counts", "rate"),
                         lang = c("en", "fr"),
                         client = maple_default_client()) {
  arguments <- list(
    characteristic = characteristic, geography = geography, level = level,
    gender = rlang::arg_match(gender),
    statistic = rlang::arg_match(statistic)
  )
  new_query(
    "census", "statcan_census_profile_get_data", arguments, client,
    rlang::arg_match(lang)
  )
}

#' @rdname maple_trade
#' @export
maple_climate <- function(station,
                          frequency = c("daily", "monthly"),
                          lang = c("en", "fr"),
                          client = maple_default_client()) {
  arguments <- list(
    station = as.character(station),
    frequency = rlang::arg_match(frequency)
  )
  new_query(
    "climate", "eccc_query_items", arguments, client, rlang::arg_match(lang)
  )
}

#' @rdname maple_trade
#' @export
maple_worldbank <- function(indicator,
                            compare = NULL,
                            lang = c("en", "fr"),
                            client = maple_default_client()) {
  new_query(
    "worldbank", "worldbank_get_canada_series",
    list(indicator = indicator, compare = compare), client,
    rlang::arg_match(lang)
  )
}

#' @rdname maple_trade
#' @export
maple_oecd <- function(indicator,
                       compare = NULL,
                       lang = c("en", "fr"),
                       client = maple_default_client()) {
  new_query(
    "oecd", "oecd_compare_countries",
    list(indicator = indicator, compare = compare), client,
    rlang::arg_match(lang)
  )
}

french <- function(query) {
  if (query$lang == "fr") "fr"
}

# ---- Requests ----------------------------------------------------------------

all_provinces <- c(
  "NL", "PE", "NS", "NB", "QC", "ON", "MB", "SK", "AB", "BC", "YT", "NT", "NU"
)

month_number <- function(day) {
  as.integer(stringr::str_sub(day, 1, 4)) * 12L +
    as.integer(stringr::str_sub(day, 6, 7)) - 1L
}

month_text <- function(number) {
  sprintf("%d-%02d", number %/% 12L, number %% 12L + 1L)
}

# One request per HS code and partner, over the months asked or all of them.
trade_requests <- function(query, chosen, start, end, tail_n) {
  asked <- query$arguments
  codes <- chosen$hs_code %||% asked$hs_code
  if (length(codes) == 0) {
    maplestats_abort(paste0(
      "Give hs_code, or filter(hs_code == ). Find codes with ",
      "maple_query(\"cimt_search_commodities\", query = \"crude petroleum\")."
    ))
  }
  partners <- chosen$partner %||% asked$partner %||% NA_character_
  provinces <- chosen$province %||% asked$province
  if (any(provinces %in% c("all", "provinces"))) {
    provinces <- all_provinces
  }

  published <- call_server_tool(
    query$client, "cimt_get_periods", list(), "full"
  )
  first <- month_number(paste0(published[["first_period"]], "-01"))
  latest <- month_number(paste0(published[["latest_period"]], "-01"))
  yearly <- asked$period == "year"
  to <- if (is.null(end)) latest else min(month_number(end), latest)
  from <- if (!is.null(start)) month_number(start) else first
  if (!is.null(tail_n) && is.null(start)) {
    from <- if (yearly) 12L * (to %/% 12L - tail_n + 1L) else to - tail_n + 1L
  }
  # A year is summed from all of its published months.
  if (yearly) {
    from <- 12L * (from %/% 12L)
    to <- min(12L * (to %/% 12L) + 11L, latest)
  }
  from <- max(from, first)
  if (from > to) {
    maplestats_abort(paste0(
      "StatCan publishes this trade from ", published[["first_period"]],
      " to ", published[["latest_period"]], "."
    ))
  }

  one <- expand.grid(
    partner = partners, hs_code = codes, stringsAsFactors = FALSE
  )
  if (nrow(one) > max_pages) {
    maplestats_abort("That is more series than a query fetches; narrow it.")
  }
  purrr::map2(one$hs_code, one$partner, \(hs_code, partner) {
    purrr::compact(list(
      direction = asked$direction,
      from_period = month_text(from),
      to_period = month_text(to),
      hs_code = hs_code,
      partner = if (!is.na(partner)) partner,
      provinces = if (length(provinces) > 0) I(provinces),
      hs_level = asked$hs_level,
      annualize = yearly,
      limit = 5000,
      lang = french(query)
    ))
  })
}

census_requests <- function(query, chosen) {
  asked <- query$arguments
  places <- chosen$geography %||% chosen$geo %||% asked$geography
  characteristics <- chosen$characteristic_code %||%
    as.character(asked$characteristic)
  if (length(places) == 0 || length(characteristics) == 0) {
    maplestats_abort(paste0(
      "Give characteristic and geography, or filter(characteristic_code == ) ",
      "and filter(geography == ). Find a characteristic with ",
      "maple_query(\"statcan_census_profile_search_characteristic\", ",
      "query = \"median income\")."
    ))
  }
  list(purrr::compact(list(
    geography_codes = I(as.character(places)),
    characteristic_codes = I(as.character(characteristics)),
    level = asked$level,
    gender = asked$gender,
    statistic = asked$statistic,
    lang = french(query)
  )))
}

climate_fields <- list(
  daily = c(
    temp_mean = "MEAN_TEMPERATURE", temp_min = "MIN_TEMPERATURE",
    temp_max = "MAX_TEMPERATURE", precip = "TOTAL_PRECIPITATION",
    rain = "TOTAL_RAIN", snow = "TOTAL_SNOW", snow_ground = "SNOW_ON_GROUND",
    temp_mean_flag = "MEAN_TEMPERATURE_FLAG",
    temp_min_flag = "MIN_TEMPERATURE_FLAG",
    temp_max_flag = "MAX_TEMPERATURE_FLAG",
    precip_flag = "TOTAL_PRECIPITATION_FLAG"
  ),
  monthly = c(
    temp_mean = "MEAN_TEMPERATURE", temp_min = "MIN_TEMPERATURE",
    temp_max = "MAX_TEMPERATURE", precip = "TOTAL_PRECIPITATION",
    snow = "TOTAL_SNOWFALL", snow_ground = "SNOW_ON_GROUND_LAST_DAY",
    temp_days = "DAYS_WITH_VALID_MEAN_TEMP",
    precip_days = "DAYS_WITH_VALID_PRECIP"
  )
)

# One request per station, the newest days first when only the latest are asked.
climate_requests <- function(query, start, end, tail_n) {
  asked <- query$arguments
  fields <- c(
    "LOCAL_DATE", "STATION_NAME", unname(climate_fields[[asked$frequency]])
  )
  span <- if (!is.null(start) || !is.null(end)) {
    paste0(start %||% "1800-01-01", "/", end %||% "2100-12-31")
  }
  purrr::map(asked$station, \(station) {
    purrr::compact(list(
      collection_id = paste0("climate-", asked$frequency),
      filters = list(CLIMATE_IDENTIFIER = station),
      datetime_filter = span,
      fields = I(fields),
      sortby = if (is.null(tail_n)) "LOCAL_DATE" else "-LOCAL_DATE",
      limit = 1000,
      lang = french(query)
    ))
  })
}

# The countries asked for in compare and in filter(country_code ...).
compared <- function(query) {
  filtered <- purrr::map(plan_query(query)$local, \(step) {
    purrr::map(step$conditions, \(condition) {
      pick <- picked(condition)
      if (identical(pick$column, "country_code")) pick$values
    })
  })
  setdiff(unique(c(query$arguments$compare, unlist(filtered))), "CAN")
}

worldbank_requests <- function(query, start, end, tail_n) {
  compare <- compared(query)
  dated <- !is.null(start) || !is.null(end)
  list(purrr::compact(list(
    indicator = query$arguments$indicator,
    compare_with = if (length(compare) > 0) I(compare),
    start_year = if (!is.null(start)) as.integer(substr(start, 1, 4)),
    end_year = if (!is.null(end)) as.integer(substr(end, 1, 4)),
    most_recent = if (!dated) tail_n,
    lang = french(query)
  )))
}

# Without a date or slice_tail() the server would send its own recent window,
# so the whole history is asked for.
oecd_requests <- function(query, start, end, tail_n) {
  compare <- compared(query)
  dated <- !is.null(start) || !is.null(end)
  list(purrr::compact(list(
    indicator = query$arguments$indicator,
    compare_with = if (length(compare) > 0) I(compare),
    start_period = if (dated || is.null(tail_n)) {
      substr(start %||% "1950", 1, 4)
    },
    end_period = if (!is.null(end)) substr(end, 1, 4),
    last_n = if (!dated) tail_n,
    lang = french(query)
  )))
}

# ---- Replies -----------------------------------------------------------------

# A trade request whose reply was cut is asked again in shorter periods, as
# many as the rows counted need.
trade_replies <- function(query, arguments, used) {
  if (used$n >= max_pages) {
    maplestats_abort(paste0(
      "This is more than a query fetches. Narrow hs_code, the dates or the ",
      "partner, or use period = \"year\"."
    ))
  }
  used$n <- used$n + 1L
  payload <- call_server_tool(query$client, query$tool, arguments, "full")
  if (!isTRUE(payload[["truncated"]]) && !trimmed(payload, NULL)) {
    return(list(payload))
  }

  from <- month_number(paste0(arguments$from_period, "-01"))
  to <- month_number(paste0(arguments$to_period, "-01"))
  unit <- if (arguments$annualize) 12L else 1L
  units <- ceiling((to - from + 1L) / unit)
  if (units <= 1) {
    maplestats_abort(paste0(
      "One ", if (unit > 1) "year" else "month", " of hs_code ",
      arguments$hs_code, " is more than the server sends at once. Give a ",
      "longer hs_code, or fewer provinces."
    ))
  }
  kept <- max(payload[["returned_count"]] %||% 1, 1)
  pieces <- min(units, max(2, ceiling(1.2 * payload[["total_count"]] / kept)))
  size <- ceiling(units / pieces) * unit
  purrr::map(seq(from, to, by = size), \(first) {
    arguments$from_period <- month_text(first)
    arguments$to_period <- month_text(min(first + size - 1, to))
    trade_replies(query, arguments, used)
  }) |>
    purrr::list_flatten()
}

fetch_trade <- function(query, requests) {
  used <- new.env(parent = emptyenv())
  used$n <- 0L
  payloads <- purrr::map(requests, \(a) trade_replies(query, a, used)) |>
    purrr::list_flatten()
  rows <- purrr::map(payloads, "rows") |>
    purrr::list_flatten()
  periods <- field_text(rows, "period")
  data <- tibble::tibble(
    ref_date = period_start(periods),
    hs_code = field_text(rows, "hs_code"),
    commodity = field_text(rows, "hs_description"),
    partner = field_text(rows, "partner"),
    province = field_text(rows, "province"),
    value = field_number(rows, "value_cad"),
    quantity = field_number(rows, "quantity"),
    unit = field_text(rows, "unit")
  )
  data$.series <- paste(data$hs_code, data$partner, data$province)
  if (query$arguments$period == "year") {
    data$months_covered <- as.integer(field_number(rows, "months_covered"))
    short <- unique(stringr::str_sub(
      as.character(data$ref_date[data$months_covered < 12]), 1, 4
    ))
    if (length(short) > 0) {
      rlang::warn(paste0(
        "Not a whole year: ", paste(short, collapse = ", "),
        " (see months_covered)."
      ), class = "maplestats_warning")
    }
  }
  data <- data[order(data$ref_date, -data$value), ]

  # Names that StatCan's code lists did not give are said so by the server.
  note <- unique(unlist(purrr::map(payloads, \(payload) {
    payload[["provenance"]][["limits"]]
  })))
  if (any(stringr::str_detect(note, "could not be loaded|charg\u00e9"))) {
    rlang::inform(paste0(
      "StatCan's code lists could not be loaded, so some names come from ",
      "stored lists and units may be missing (details in attr(x, \"note\"))."
    ), class = "maplestats_message")
  }
  list(data = data, payloads = payloads, note = note)
}

fetch_census <- function(query, requests) {
  arguments <- requests[[1]]
  payload <- call_server_tool(query$client, query$tool, arguments, "full")
  refuse_trimmed(payload, query$tool)
  rows <- payload[["values"]]
  data <- tibble::tibble(
    geography = stringr::str_remove(
      field_text(rows, "geography_name"), "\\s*\\[[^\\]]*\\]"
    ),
    geography_code = field_text(rows, "geography_code"),
    characteristic_code = field_text(rows, "characteristic_code"),
    characteristic = field_text(rows, "characteristic_name"),
    gender = field_text(rows, "gender"),
    statistic = field_text(rows, "statistic"),
    value = field_number(rows, "value"),
    ci_low = field_number(rows, "confidence_interval_low"),
    ci_high = field_number(rows, "confidence_interval_high"),
    flag = field_text(rows, "flag")
  )

  # Which place a name was read as, and any pair that has no value.
  note <- payload[["provenance"]][["coverage"]]
  asked <- length(arguments$geography_codes) *
    length(arguments$characteristic_codes)
  if (nrow(data) < asked) {
    rlang::warn(
      paste(nrow(data), "of", asked, "values came back.", note),
      class = "maplestats_warning"
    )
  } else if (length(note) > 0) {
    rlang::inform(note, class = "maplestats_message")
  }
  list(data = data, payloads = list(payload), note = note)
}

# Every item of a station, a page at a time; the server may send fewer than
# asked to fit its size budget, so the next page starts where this one ended.
station_replies <- function(query, arguments, latest) {
  payloads <- list()
  offset <- 0
  repeat {
    payload <- call_server_tool(
      query$client, query$tool, c(arguments, offset = offset), "full"
    )
    payloads <- c(payloads, list(payload))
    offset <- offset + length(payload[["items"]])
    matched <- payload[["number_matched"]]
    if (offset >= matched || (!is.null(latest) && offset >= latest)) {
      return(payloads)
    }
    if (length(payload[["items"]]) == 0 || length(payloads) >= max_pages) {
      maplestats_abort(paste0(
        matched, " records match, more than a query fetches. Narrow the ",
        "dates with filter(ref_date >= )."
      ))
    }
  }
}

fetch_climate <- function(query, requests, latest) {
  fields <- climate_fields[[query$arguments$frequency]]
  replies <- purrr::map(requests, \(a) station_replies(query, a, latest))
  payloads <- purrr::list_flatten(replies)
  items <- purrr::map(payloads, "items") |>
    purrr::list_flatten()
  stations <- purrr::map2(requests, replies, \(arguments, got) {
    count <- sum(lengths(purrr::map(got, "items")))
    rep(arguments$filters$CLIMATE_IDENTIFIER, count)
  }) |>
    unlist()
  values <- purrr::map(items, "properties")
  day <- stringr::str_sub(field_text(values, "LOCAL_DATE"), 1, 10)
  if (query$arguments$frequency == "monthly") {
    day <- paste0(day, "-01")
  }
  data <- tibble::tibble(
    ref_date = as.Date(day),
    station_id = as.character(stations),
    station = field_text(values, "STATION_NAME")
  )
  for (column in names(fields)) {
    name <- fields[[column]]
    data[[column]] <- if (stringr::str_ends(column, "_flag")) {
      field_text(values, name)
    } else {
      field_number(values, name)
    }
  }
  data$.series <- data$station_id
  data <- data[order(match(data$station_id, query$arguments$station),
                     data$ref_date), ]
  empty <- unique(unlist(purrr::map(payloads, "note")))
  if (length(empty) > 0) {
    rlang::warn(paste(empty, collapse = " "), class = "maplestats_warning")
  }
  list(data = data, payloads = payloads, note = empty)
}

row_cap_words <- "of each series are returned|de chaque s\u00e9rie sont"

# A script fetches one page of 1,000 records; it is written only when that page
# holds everything asked.
check_one_page <- function(query, arguments, latest) {
  arguments$limit <- 1
  matched <- call_server_tool(
    query$client, query$tool, arguments, "full"
  )[["number_matched"]]
  if (matched > 1000 && (is.null(latest) || latest > 1000)) {
    maplestats_abort(paste0(
      matched, " records take several requests; narrow the dates with ",
      "filter(ref_date >= ) to get a script."
    ))
  }
}

# Canada first, then the others, one row per country and period.
country_rows <- function(payload) {
  countries <- payload[["countries"]]
  purrr::map(countries, \(country) {
    points <- country[["observations"]]
    periods <- if (length(points) > 0 && !is.null(points[[1]][["year"]])) {
      as.character(field_number(points, "year"))
    } else {
      field_text(points, "period")
    }
    rows <- tibble::tibble(
      ref_date = period_start(periods),
      country_code = country[["country_code"]] %||% country[["area_code"]],
      country = country[["country_name"]] %||% country[["area_name"]],
      value = field_number(points, "value")
    )
    if (!is.null(payload[["indicator_name"]])) {
      rows$indicator <- payload[["indicator_name"]]
    }
    if (!is.null(country[["unit"]])) {
      rows$unit <- country[["unit"]]
      rows$status <- field_text(points, "status")
    }
    rows$.series <- rows$country_code
    rows
  }) |>
    dplyr::bind_rows()
}

fetch_countries <- function(query, requests) {
  payload <- call_server_tool(query$client, query$tool, requests[[1]], "full")
  refuse_trimmed(payload, query$tool)
  note <- unique(unlist(payload[["notes"]]))

  # Past its row cap the server keeps the latest periods and says so in a note.
  if (any(stringr::str_detect(note, row_cap_words))) {
    maplestats_abort(paste(
      paste(note, collapse = " "), "Narrow it with filter(ref_date >= )."
    ))
  }
  if (length(note) > 0) {
    rlang::inform(
      paste(note, collapse = " "), class = "maplestats_message"
    )
  }
  list(data = country_rows(payload), payloads = list(payload), note = note)
}
