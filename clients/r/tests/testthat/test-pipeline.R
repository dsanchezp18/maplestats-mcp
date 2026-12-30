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

test_that("dplyr verbs choose members, dates and the local condition", {
  asked <- list()
  local_mocked_bindings(
    table_dimensions = function(query) dimensions,
    get_rows = function(tool, arguments, client) {
      asked[[length(asked) + 1]] <<- arguments
      tibble::tibble(
        ref_period = c("2025-01-01", "2025-02-01"), value = c(1, 3)
      )
    }
  )
  result <- maple_table("18-10-0004", client = test_client()) |>
    dplyr::filter(geo != "Canada", products == "All-items") |>
    dplyr::filter(ref_date >= "2025", value > 2) |>
    dplyr::slice_tail(n = 1) |>
    dplyr::collect()

  expect_length(asked, 1)
  expect_equal(asked[[1]]$members$Geography, "Alberta")
  expect_equal(asked[[1]]$start_period, "2025-01-01")
  # A latest-n is not asked of the server once `value` narrows the rows.
  expect_null(asked[[1]]$latest_n)
  expect_equal(result$value, 3)
  expect_error(
    maple_table(18100004, client = test_client()) |>
      dplyr::filter(geo == "Canda") |>
      dplyr::collect(),
    "Close"
  )
})

test_that("a trimmed reply is paged back, not returned short", {
  local_mocked_bindings(
    get_rows = function(tool, arguments, client) {
      older <- !is.null(arguments$end_date)
      rows <- tibble::tibble(
        ref_date = if (older) "2020-01-01" else "2021-01-01", value = 1
      )
      attr(rows, "provenance") <- list(
        limits = if (!older) "Trimmed to fit the budget"
      )
      rows
    }
  )
  result <- maple_series("FXUSDCAD", client = test_client()) |>
    dplyr::collect()

  expect_equal(result$ref_date, c("2020-01-01", "2021-01-01"))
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
  expect_equal(rows$ref_date, c("2025-01", "2025-02"))
  expect_match(maple_citation(data), "99-10-0001, A test table")

  httr2::local_mocked_responses(list(httr2::response(
    status_code = 200, body = charToRaw("<html>captcha</html>")
  )))
  expect_error(
    fetch_zip("https://example.test/x.zip", tempfile(), "99-10-0001"),
    class = "maplestats_blocked"
  )
})
