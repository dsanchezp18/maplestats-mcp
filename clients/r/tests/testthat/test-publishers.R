# The parts that read a publisher directly, on hand-made answers. No network.

test_that("a change compares dates, and an unfinished year is left out", {
  days <- seq(as.Date("2024-01-01"), by = "month", length.out = 15)
  yearly <- transform_request(list(transform = "yoy_pct_change"))
  points <- transform_series(
    days[-2], c(100, 50, 4:14, 110), 12, yearly,
    rate_unit = FALSE, latest = 3
  )
  expect_equal(points$value, c(-87, NA, 120))

  annual <- transform_request(list(frequency = "annual"))
  points <- transform_series(days, 1:15, 12, annual, FALSE, latest = 1)
  expect_equal(points$day, as.Date("2024-01-01"))
  expect_equal(points$value, 6.5)
})

test_that("a CMHC export keeps its zeros, withheld values and total row", {
  lines <- c(
    "Title", "October 2025 Row / Apartment", ",Studio,,Total,",
    "Alberta,\"1,013\",a,**,", ",-,,++,", "", "Notes"
  )
  rows <- export_rows(lines, "en", total = "Canada", category = "Starts")
  expect_equal(rows[[1]]$values$Studio, list(value = 1013, flag = "a"))
  expect_equal(rows[[1]]$values$Total, list(value = NULL, flag = "**"))
  expect_equal(rows[[2]]$period, "Canada")
  expect_equal(rows[[2]]$values$Studio, list(value = 0, flag = NULL))
  expect_equal(export_period(lines[[2]]), "October 2025")
})

test_that("a publisher's browser check stops the call", {
  asked <- 0
  httr2::local_mocked_responses(\(req) {
    asked <<- asked + 1
    httr2::response(403, body = charToRaw("<title>Just a moment...</title>"))
  })
  expect_error(ask_wds("getCodeSets"), class = "maplestats_blocked")
  expect_equal(asked, 1)
})

test_that("slice_tail() keeps each series of a table without vectors", {
  series <- purrr::map(c("1.1", "2.1"), \(at) {
    list(
      vector_id = 0L, coordinate = at, context = list(),
      observations = list(list(ref_period = "2021-01-01", value = 1))
    )
  })
  rows <- statcan_rows(list(series = series), list(kind = "table"))
  expect_equal(rows$.series, c("1.1", "2.1"))
})

test_that("a CMHC page is kept only once it is the page expected", {
  the$read <- list()
  withr::defer(the$read <- list())
  page <- paste0(
    "<a data-type=\"Province\" data-id=\"24\">",
    "Qu&#xE9;bec &#233;t&#xe9; &amp;lt;</a>"
  )
  bodies <- c("<html>Maintenance</html>", page)
  httr2::local_mocked_responses(\(req) {
    body <- bodies[[1]]
    bodies <<- bodies[-1]
    httr2::response(200, body = charToRaw(body))
  })
  expect_error(cmhc_provinces(list(lang = "en")), "gave no list of provinces")
  found <- cmhc_provinces(list(lang = "en"))$provinces
  expect_equal(found[[1]]$name, "Qu\u00e9bec \u00e9t\u00e9 &lt;")
  expect_equal(cmhc_provinces(list(lang = "en"))$provinces, found)
})

test_that("maple_deflate() averages the index over each whole period", {
  months <- seq(as.Date("2020-01-01"), by = "month", length.out = 24)
  prices <- tibble::tibble(ref_date = months, value = c(1:12, 13:24))
  wages <- tibble::tibble(
    ref_date = as.Date(c("2020-01-01", "2021-01-01")), value = c(65, 185),
    unit = "Current dollars"
  )
  # The means are 6.5 in 2020, 18.5 in 2021 and 2 in the first quarter of 2020.
  expect_no_warning(real <- maple_deflate(wages, value, 2020, prices))
  expect_equal(real$value_real, c(65, 65))
  real <- maple_deflate(wages, value, "2020-Q1", prices)
  expect_equal(real$value_real, c(20, 20))
  expect_warning(
    real <- maple_deflate(wages, value, 2020, prices[-24, ]), "2021-01-01"
  )
  expect_equal(real$value_real, c(65, NA))
})

test_that("an occasional table's periods are those of its title, or not known", {
  expect_equal(code_months(21, "Population estimates, quarterly"), 3)
  expect_true(is.na(code_months(21, "Population estimates")))
  expect_equal(code_months(6, NULL), 1)
  expect_equal(
    unit_problem("Dollars", "Canada; Fisher Chained Price Index (2012)", ""),
    "other"
  )
  expect_equal(
    unit_problem(
      c("Index, 2012=100", "", "Poids de cent livres", "Dollars"),
      c("Import; Volume index", "Monthly BCPI Total", "Bl\u00e9", "Canada"),
      c("", "", "", "GDP in current and constant prices")
    ),
    c("real", "other", "other", "unknown")
  )
})

test_that("maple_deflate() warns of a real or unknown unit and goes on", {
  days <- seq(as.Date("2020-01-01"), by = "month", length.out = 12)
  prices <- tibble::tibble(ref_date = days, value = 2)
  data <- tibble::tibble(ref_date = days, value = 1, unit = "Dollars")
  attr(data, "citation") <- "Table 1, Output at 2017 prices."
  expect_warning(
    real <- maple_deflate(data, value, 2020, prices), "constant dollars"
  )
  expect_equal(real$value_real, data$value)
  expect_warning(maple_deflate(prices, value, 2020, prices), "unknown")
})
