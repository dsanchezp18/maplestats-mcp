# A whole StatCan table: the publisher's CSV file, kept once on disk as Parquet
# and read lazily with arrow, so it never has to fit in memory.

table_id <- function(table) {
  digits <- stringr::str_remove_all(as.character(table), "-")

  # A table number may carry a two-digit view suffix (14-10-0287-01).
  if (!stringr::str_detect(digits, "^\\d{8}(\\d{2})?$")) {
    maplestats_abort("`table` is a number such as \"14-10-0287\".")
  }
  stringr::str_sub(digits, 1, 8)
}

blocked <- function(url, table, why) {
  maplestats_abort(
    paste0(
      "Statistics Canada did not send the file (", why, "). It may be asking ",
      "for a check only a person can pass. Open ", url, " in your browser, ",
      "save the zip, then run maple_download(\"", table,
      "\", zip = \"path/to/the.zip\")."
    ),
    class = "maplestats_blocked",
    url = url
  )
}

# Streams the zip to `file`; nothing is held in memory.
fetch_zip <- function(url, file, table) {
  response <- httr2::request(url) |>
    httr2::req_user_agent(paste0("maplestats-r/", package_version)) |>
    httr2::req_timeout(3600) |>
    httr2::req_error(is_error = \(response) FALSE) |>
    httr2::req_perform(path = file)

  status <- httr2::resp_status(response)
  magic <- if (status == 200 && file.exists(file)) readBin(file, "raw", 2)
  if (!identical(magic, charToRaw("PK"))) {
    why <- if (status == 200) "a web page instead" else paste("HTTP", status)
    blocked(url, table, why)
  }
}

# The CSV in a StatCan zip as a Parquet folder. Text stays text; only the value
# column is read as a number, so a code never changes type half-way through.
zip_to_parquet <- function(zip, id, lang, folder) {
  inside <- utils::unzip(zip, list = TRUE)$Name
  data_file <- paste0(id, ".csv")
  metadata_file <- paste0(id, "_MetaData.csv")
  if (!data_file %in% inside) {
    maplestats_abort(paste0(
      zip, " is not the file of table ", id, ": it holds ",
      paste(inside, collapse = ", "), "."
    ))
  }
  work <- tempfile("maplestats-", tmpdir = dirname(folder))
  dir.create(work, recursive = TRUE)
  on.exit(unlink(work, recursive = TRUE))
  utils::unzip(zip, files = c(data_file, metadata_file), exdir = work)

  delimiter <- if (lang == "fr") ";" else ","
  csv <- file.path(work, data_file)
  header <- utils::read.table(
    csv,
    sep = delimiter, quote = "\"", nrows = 1, colClasses = "character",
    fileEncoding = "UTF-8-BOM"
  ) |>
    unlist(use.names = FALSE)
  columns <- clean_names(header)
  types <- purrr::map(columns, \(column) {
    if (column %in% c("value", "valeur")) arrow::float64() else arrow::utf8()
  })

  source <- arrow::open_delim_dataset(
    csv,
    delim = delimiter,
    schema = do.call(arrow::schema, rlang::set_names(types, columns)),
    skip = 1
  )
  parquet <- file.path(work, "parquet")
  arrow::write_dataset(source, parquet, format = "parquet")

  # The metadata file starts with the table's title.
  about <- utils::read.table(
    file.path(work, metadata_file),
    sep = delimiter, quote = "\"", nrows = 1, skip = 1,
    colClasses = "character", fill = TRUE, fileEncoding = "UTF-8"
  )
  writeLines(
    enc2utf8(about[[1]]), file.path(parquet, "_title.txt"),
    useBytes = TRUE
  )
  unlink(folder, recursive = TRUE)
  file.rename(parquet, folder)
}

#' Download a whole StatCan table and read it without loading it
#'
#' Fetches the table's full CSV file from Statistics Canada once, keeps it on
#' disk as Parquet and returns it as an `arrow` dataset: `dplyr` verbs such as
#' `filter()`, `group_by()` and `summarise()` work on it, and only `collect()`
#' brings the result into memory. Columns carry StatCan's names in snake_case
#' (`ref_date`, `geo`, `value`, `vector`, ...), all text except `value`.
#'
#' Needs the `arrow` package. The files stay in the user cache folder
#' ([tools::R_user_dir()]) until you delete them or pass `refresh = TRUE`; a
#' large table takes hundreds of megabytes while it is converted. StatCan
#' sometimes answers scripts with a check that only a person in a browser can
#' pass. The package does not try to get past it: the error gives the link, and
#' `zip` takes the file you saved.
#'
#' @inheritParams maple_table
#' @param zip A zip of this table already downloaded from StatCan, to use
#'   instead of downloading.
#' @param refresh `TRUE` to download again when a copy is cached.
#' @param cache_dir Where the Parquet copies are kept.
#' @return An `arrow` Dataset, with the citation as an attribute
#'   ([maple_citation()]).
#' @examplesIf interactive()
#' library(dplyr)
#' cpi <- maple_download("18-10-0004")
#' cpi |>
#'   filter(geo == "Canada", products_and_product_groups == "All-items") |>
#'   collect()
#' @export
maple_download <- function(table,
                           zip = NULL,
                           refresh = FALSE,
                           lang = c("en", "fr"),
                           cache_dir = tools::R_user_dir("maplestats", "cache"),
                           client = maple_default_client()) {
  rlang::check_installed("arrow", reason = "to use maple_download()")
  lang <- rlang::arg_match(lang)
  id <- table_id(table)
  folder <- file.path(cache_dir, paste0(id, "-", lang))

  if (!is.null(zip) || refresh || !dir.exists(folder)) {
    dir.create(cache_dir, recursive = TRUE, showWarnings = FALSE)
    if (is.null(zip)) {
      link <- call_server_tool(
        client, "wds_get_full_table_download",
        list(product_id = id, lang = lang), "full"
      )
      zip <- tempfile(fileext = ".zip")
      on.exit(unlink(zip))
      fetch_zip(link[["download_url"]], zip, table)
    }
    zip_to_parquet(zip, id, lang, folder)
  }

  # The title file sits beside the data and is not part of the dataset.
  files <- list.files(folder, "[.]parquet$", full.names = TRUE)
  data <- arrow::open_dataset(files, format = "parquet")
  title <- readLines(file.path(folder, "_title.txt"), encoding = "UTF-8")
  attr(data, "citation") <- paste0(
    "Statistics Canada. Table ", stringr::str_sub(id, 1, 2), "-",
    stringr::str_sub(id, 3, 4), "-", stringr::str_sub(id, 5, 8), ", ",
    title, ". Downloaded ", format(file.mtime(folder), "%Y-%m-%d"), "."
  )
  data
}
