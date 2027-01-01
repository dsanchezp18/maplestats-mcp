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
