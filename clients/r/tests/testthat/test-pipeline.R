# A query against hand-made server answers: what it asks for and what it does
# with the rows. No network.

dimensions <- list(
  list(
    dimension_position_id = 1, dimension_name_en = "Geography",
    member_count = 2,
    members = list(
      list(member_id = 2, member_name_en = "Canada"),
      list(member_id = 3, member_name_en = "Alberta")
    )
  ),
  list(
    dimension_position_id = 2,
    dimension_name_en = "Products and product groups", member_count = 1,
    members = list(list(member_id = 2, member_name_en = "All-items"))
  )
)

# A server reply with one series of monthly values.
reply <- function(value = c(1, 3), dates = c("2025-01-01", "2025-02-01"),
                  geography = "Alberta", limits = NULL) {
  list(
    vector_id = 1L,
    context = list(members = list(
      list(dimension = "Geography", member = geography)
    ), citation = paste("Citation", geography)),
    observations = unname(Map(
      \(d, v) list(ref_period = d, value = v), dates, value
    )),
    provenance = list(limits = limits)
  )
}

# A Bank of Canada reply.
rates <- function(dates, limits = NULL) {
  list(
    series = list(FXUSDCAD = list(label = "USD/CAD", unit = "CAD")),
    observations = lapply(dates, \(d) {
      list(ref_date = d, values = list(FXUSDCAD = 1))
    }),
    provenance = list(limits = limits)
  )
}

test_that("dplyr verbs choose members, dates and the local condition", {
  asked <- list()
  local_mocked_bindings(
    table_dimensions = function(query) dimensions,
    call_publisher = function(tool, arguments) {
      asked[[length(asked) + 1]] <<- arguments
      reply()
    }
  )
  # A variable called `geo` or `products` is a value, never the dimension.
  geo <- "Canada"
  products <- "All-items"
  result <- maple_table("18-10-0004", client = test_client()) |>
    filter(geo != .env$geo, products == products) |>
    filter(ref_date >= "2025", value > 2) |>
    slice_tail(n = 1) |>
    collect()

  expect_length(asked, 1)
  expect_equal(asked[[1]]$members$Geography, "Alberta")
  expect_equal(asked[[1]]$start_period, "2025-01-01")
  # A latest-n is not asked of the server once `value` narrows the rows.
  expect_null(asked[[1]]$latest_n)
  expect_equal(result$value, 3)
  expect_equal(result$ref_date, as.Date("2025-02-01"))

  # The result still takes the query's dimension names, and dates as text.
  expect_equal(nrow(dplyr::filter(result, geo == "Alberta")), 1)
  expect_equal(nrow(filter(result, !ref_date == "2025-01")), 1)
  expect_error(filter(result, ref_date > "soon"), class = "maplestats_error")

  # A column comes before a variable of the same name, as in dplyr.
  geography <- "Canada"
  expect_equal(nrow(filter(result, "Alberta" == geography)), 1)
  expect_equal(nrow(filter(result, geo == geography)), 1)

  # Every compared value is checked, also in `!=` and `|`.
  for (bad in list(
    quote(geo != "Canda"), quote(geo == "Canada" | geo == "Albrta"),
    quote(!geo %in% "Canda")
  )) {
    expect_error(
      maple_table(18100004, client = test_client()) |>
        filter(!!bad) |>
        collect(),
      "No Geography is called"
    )
  }
})

test_that("a join cites both tables", {
  local_mocked_bindings(
    table_dimensions = function(query) dimensions,
    call_publisher = function(tool, arguments) {
      reply(geography = unlist(arguments$members$Geography))
    }
  )
  query <- maple_table("18-10-0004", client = test_client())
  one <- function(place) {
    query |> filter(geo == place, products == "All-items")
  }
  both <- dplyr::left_join(one("Canada"), one("Alberta"), by = "ref_date")
  expect_equal(maple_citation(both), c("Citation Canada", "Citation Alberta"))
  expect_error(maple_code(both), class = "maplestats_error")
})

test_that("a trimmed reply is paged back, not returned short", {
  local_mocked_bindings(
    call_publisher = function(tool, arguments) {
      if (is.null(arguments$end_date)) {
        rates("2021-01-01", "Trimmed to fit the budget")
      } else {
        rates("2020-01-01")
      }
    }
  )
  result <- maple_series("FXUSDCAD", client = test_client()) |>
    collect()

  expect_equal(result$ref_date, as.Date(c("2020-01-01", "2021-01-01")))
  expect_named(
    result, c("ref_date", "date", "series", "value", "label", "unit")
  )
})

test_that("a query runs once; `$` and nrow() run it; a failure is kept", {
  calls <- 0
  local_mocked_bindings(
    call_publisher = function(tool, arguments) {
      calls <<- calls + 1
      if (identical(arguments$series_names, I("BAD"))) {
        maplestats_abort("No such series.")
      }
      rates(c("2025-01-01", "2025-01-02"))
    }
  )
  query <- maple_series("FXUSDCAD", client = test_client())
  expect_output(print(query), "2025-01-02")
  expect_equal(nrow(query), 2)
  expect_equal(query$value, c(1, 1))
  expect_equal(nrow(tibble::as_tibble(query)), 2)
  # Looking inside a result must not send anything.
  expect_output(utils::str(query), "ref_date")
  expect_output(utils::str(collect(query)), "ref_date")
  expect_equal(calls, 1)
  expect_equal(nrow(collect(slice_tail(query, n = 1))), 1)
  expect_equal(calls, 2)

  bad <- maple_series("BAD", source = "boc", client = test_client())
  expect_output(print(bad), "No such series")
  expect_output(print(bad), "No such series")
  expect_error(bad$value, "No such series")
  expect_equal(calls, 3)
})

test_that("a missing dimension gives a call to paste", {
  local_mocked_bindings(
    table_dimensions = function(query) dimensions,
    call_publisher = function(tool, arguments) {
      maplestats_abort(paste0(
        "Table 1 needs one member named for: Geography: \"Canada\" | ",
        "Sex: \"Both sexes\", \"Men+\". Fix: add each."
      ))
    }
  )
  expect_error(
    collect(maple_table("14-10-0287", client = test_client())),
    'filter\\(geography == "Canada", sex == "Both sexes"\\)'
  )
})

test_that("maple_download() reads a zip of a table, and says when blocked", {
  skip_if_not_installed("arrow")
  folder <- withr::local_tempdir()
  zip <- test_path("fixtures", "table_99100001.zip")

  data <- maple_download(
    "99-10-0001",
    zip = zip, cache_dir = file.path(folder, "cache")
  )
  rows <- dplyr::collect(data)
  expect_equal(rows$value, c(1.5, NA))
  expect_equal(rows$ref_date, as.Date(c("2025-01-01", "2025-02-01")))
  later <- dplyr::collect(dplyr::filter(data, date > "2025-01"))
  expect_equal(later$date, as.Date("2025-02-01"))
  expect_s3_class(data, "Dataset")
  twice <- dplyr::left_join(data, data, by = "ref_date")
  expect_equal(names(dplyr::collect(twice))[1:2], c("ref_date", "date"))
  expect_false("date.x" %in% names(twice))
  kept <- dplyr::filter(data, ref_date == "2025-02")
  expect_match(maple_citation(kept), "99-10-0001, A test table")
  kept <- dplyr::collect(kept)
  expect_equal(kept$ref_date, as.Date("2025-02-01"))
  expect_match(maple_citation(kept), "99-10-0001, A test table")

  # arrow's own slice_tail() returned the oldest periods.
  store <- file.path(folder, "two-series")
  arrow::write_dataset(
    tibble::tibble(
      ref_date = as.Date("2025-01-01") + c(59, 31, 0, 31, 0),
      vector_id = c(1L, 1L, 1L, 2L, 2L), value = 1:5
    ),
    store
  )
  newest <- still_download(arrow::open_dataset(store)) |>
    dplyr::filter(value > 0) |>
    slice_tail(n = 1)
  expect_equal(dplyr::collect(newest)$value, c(1, 4))
  by_date <- still_download(arrow::open_dataset(store)) |>
    dplyr::summarise(value = sum(value), .by = "ref_date")
  expect_error(slice_tail(by_date, n = 1), class = "maplestats_error")

  httr2::local_mocked_responses(list(httr2::response(
    status_code = 200, body = charToRaw("<html>captcha</html>")
  )))
  expect_error(
    fetch_zip("https://example.test/x.zip", tempfile(), "99-10-0001"),
    class = "maplestats_blocked"
  )
})

test_that("a search row is fetchable and a failed source is reported", {
  server <- local_fake_server()
  server$override <- answer_with(list(
    total_matches = 1,
    results = list(list(
      source = "cmhc", id = "Primary Rental Market/Vacancy Rate (%)",
      title = "Vacancy Rate", kind = "table", tool = "cmhc_get_table_options",
      arguments = list(
        category_level_1 = "Primary Rental Market",
        category_level_2 = "Vacancy Rate (%)"
      ),
      needs = list(), score = 1, also_in = list()
    )),
    failed = list(list(reason = "timeout", sources = list("abs", "ilo"))),
    skipped = list()
  ))

  expect_warning(
    found <- maple_search("vacancy", client = test_client()),
    "abs \\(timeout\\)",
    class = "maplestats_warning"
  )
  expect_equal(attr(found, "failed")$source, c("abs", "ilo"))
  expect_equal(found$id, "Primary Rental Market/Vacancy Rate (%)")
  query <- maple_query(found[1, ], client = test_client())
  expect_equal(query$tool, "cmhc_get_table_options")
  expect_equal(query$arguments, found$arguments[[1]])
})

test_that("a verb that needs rows says to collect() first", {
  query <- maple_series("FXUSDCAD", client = test_client())
  expect_error(dplyr::slice_head(query), "collect", class = "maplestats_error")
})

test_that("a misspelled aggregation is an error, not an average", {
  expect_error(
    maple_series("v41690973", frequency = "annual", aggregation = "summ"),
    "aggregation"
  )
})

test_that("a query that ran after a failure forgets the failure", {
  down <- TRUE
  local_mocked_bindings(call_publisher = function(tool, arguments) {
    if (down) maplestats_abort("Down.")
    rates("2025-01-01")
  })
  query <- maple_series("FXUSDCAD", client = test_client())
  expect_error(query$value, "Down")
  down <- FALSE
  collect(query)
  expect_equal(query$value, 1)
})

test_that("slice_tail() after frequency is not sent as `recent`", {
  query <- maple_series(
    "FXUSDCAD",
    frequency = "monthly", client = test_client()
  )
  plan <- maplestats:::plan_query(dplyr::slice_tail(query, n = 12))
  expect_null(plan$latest)
})

test_that("an IRCC query sends single values and an empty group_by", {
  query <- maple_ircc("T", group_by = character(), client = test_client()) |>
    dplyr::filter(province_territory == "Alberta", ref_date >= "2025")
  request <- maplestats:::federal_plan(query)$requests[[1]]
  expect_equal(request$filters, list(province_territory = "Alberta"))
  expect_equal(request$group_by, I(character()))
  expect_equal(request$year_from, 2025L)
})

test_that("a French Alberta page cut by the server is paged back", {
  server <- local_fake_server()
  page <- function(dates, total) {
    list(
      rows = lapply(dates, \(d) list(Date = d, Value = 1)),
      total_rows = total, returned_count = length(dates),
      provenance = list(limits = "1 lignes renvoyées sur 2, les plus récentes")
    )
  }
  server$override <- function(request) {
    body <- sent_body(request)
    if (identical(body$params$arguments$name, "ab_economic_get_table_fields") ||
          identical(body$params$name, "ab_economic_get_table_fields")) {
      return(answer_with(list(columns = list()))(request))
    }
    if (body$method != "tools/call") {
      return(NULL)
    }
    older <- !is.null(body$params$arguments$end_date) ||
      !is.null(body$params$arguments$arguments$end_date)
    answer_with(if (older) {
      page("2025-01-01", 1)
    } else {
      page(c("2025-02-01", "2025-03-01"), 3)
    })(request)
  }
  query <- maple_alberta("T", lang = "fr", client = test_client())
  data <- dplyr::collect(query)
  expect_equal(min(data$ref_date), as.Date("2025-01-01"))
})

test_that("maple_code() of a federal query names the filters run here", {
  query <- maple_ircc("T", client = test_client()) |>
    dplyr::filter(value > 1, ref_date >= "2025-03")
  left <- maplestats:::script_call(query)$local
  expect_match(left, "value > 1, ref_date >= \"2025-03\"", fixed = TRUE)
})

test_that("a tail of every OSFI institution is not sent as latest_n", {
  query <- maple_osfi(
    "banks:M4",
    data_point = "0488", institution = "all", client = test_client()
  ) |>
    dplyr::slice_tail(n = 1)
  expect_null(maplestats:::federal_plan(query)$requests[[1]]$latest_n)
})

test_that("an IRCC year total is not passed off as part of the year", {
  data <- tibble::tibble(ref_date = as.Date("2024-01-01"), value = 1)
  step <- list(type = "filter", conditions = list(list(
    expr = quote(dplyr::between(
      ref_date, as.Date("2024-01-01"), as.Date("2024-06-30")
    )),
    env = environment(), columns = list()
  )))
  expect_error(
    maplestats:::refuse_partial(data, "year", list(step)),
    "keeps only part of a year"
  )
})

test_that("a trade reply that was cut is asked again in shorter periods", {
  server <- local_fake_server()
  server$override <- function(request) {
    params <- sent_body(request)$params
    if (identical(params$arguments$name, "cimt_get_periods")) {
      return(answer_with(list(
        first_period = "2026-01", latest_period = "2026-04"
      ))(request))
    }
    asked <- params$arguments$arguments
    if (is.null(asked$from_period)) {
      return(NULL)
    }
    whole <- asked$from_period == "2026-01" && asked$to_period == "2026-04"
    answer_with(list(
      rows = list(list(period = asked$from_period, value_cad = 1)),
      truncated = whole, returned_count = 1, total_count = 2
    ))(request)
  }
  query <- maple_trade("imports", "87", client = test_client())
  data <- suppressMessages(dplyr::collect(query))
  expect_equal(format(data$ref_date, "%m"), c("01", "03"))
})

test_that("census, climate and country queries ask what filter() says", {
  plan <- function(query) maplestats:::federal_plan(query)$requests[[1]]
  census <- maple_census(1, client = test_client()) |>
    dplyr::filter(geography == "Calgary")
  expect_equal(plan(census)$geography_codes, I("Calgary"))
  climate <- maple_climate("3031092", client = test_client()) |>
    dplyr::slice_tail(n = 5)
  expect_equal(plan(climate)$sortby, "-LOCAL_DATE")
  world <- maple_worldbank("X", compare = "G7", client = test_client()) |>
    dplyr::slice_tail(n = 3)
  expect_equal(plan(world)$most_recent, 3)
  oecd <- maple_oecd("inflation", client = test_client())
  expect_equal(plan(oecd)$start_period, "1950")
})

test_that("trade dates with nothing published are an error, not a crash", {
  server <- local_fake_server()
  server$override <- answer_with(list(
    first_period = "2026-01", latest_period = "2026-04"
  ))
  query <- maple_trade("imports", "87", client = test_client()) |>
    dplyr::filter(ref_date >= "2030")
  expect_error(dplyr::collect(query), "from 2026-01 to 2026-04")
})

test_that("World Bank rows name the indicator, which states the unit", {
  server <- local_fake_server()
  server$override <- answer_with(list(
    indicator_name = "Population, total",
    countries = list(list(
      country_code = "CAN", country_name = "Canada",
      observations = list(list(year = 2025, value = 1))
    ))
  ))
  query <- maple_worldbank("SP.POP.TOTL", client = test_client())
  expect_equal(dplyr::collect(query)$indicator, "Population, total")
})

test_that("CMHC periods are dated in every form it writes", {
  written <- c(
    "2026/Q3", "2026/T3", "2026 October", "Oct 2026", "f\u00e9vr. 1990",
    "2009", "2026/Q5", "2026 jui", "Before 1960"
  )
  expect_equal(period_date(written), c(
    "2026-07-01", "2026-07-01", "2026-10-01", "2026-10-01", "1990-02-01",
    "2009-01-01", NA, NA, NA
  ))
})

test_that("a value withheld for confidentiality says so in `status`", {
  points <- list(
    list(status = "use with caution", security_level_code = 0L),
    list(
      status = "normal", security_level_code = 1L, security_level = "withheld"
    )
  )
  expect_equal(point_status(points), c("use with caution", "withheld"))
})

test_that("date repeats ref_date, narrows as it does, and never replaces one", {
  asked <- list()
  local_mocked_bindings(
    call_publisher = function(tool, arguments) {
      asked <<- arguments
      rates(c("2024-01-02", "2024-02-01"))
    }
  )
  rows <- maple_series("FXUSDCAD", client = test_client()) |>
    filter(date >= "2024-02") |>
    collect()
  expect_equal(asked$start_date, "2024-02-01")
  expect_equal(names(rows)[1:2], c("ref_date", "date"))
  expect_equal(rows$date, as.Date("2024-02-01"))
  expect_equal(nrow(filter(rows, date == "2024")), 1)

  own <- tibble::tibble(ref_date = "2024", date = "as published")
  expect_equal(add_date(own), own)
})

test_that("a join by ref_date keeps one date, and another date of yours", {
  days <- as.Date(c("2025-01-01", "2025-02-01"))
  a <- structure(
    tibble::tibble(ref_date = days, date = days, a = 1:2),
    class = c("maplestats_tbl", "tbl_df", "tbl", "data.frame")
  )
  b <- tibble::tibble(ref_date = days[2] + c(0, 28), b = 3:4)
  both <- dplyr::full_join(a, b, by = dplyr::join_by(ref_date))
  expect_named(both, c("ref_date", "date", "a", "b"))
  expect_equal(both$date, both$ref_date)

  mine <- dplyr::mutate(b, date = as.Date("2000-01-01"))
  kept <- dplyr::inner_join(a, mine, by = "ref_date")
  expect_equal(kept$date.y, as.Date("2000-01-01"))
})
