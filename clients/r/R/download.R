# A whole StatCan table: the publisher's CSV file, kept once on disk as Parquet
# and read lazily with arrow, so it never has to fit in memory.

# MAPLESTATS_CACHE, as in the Python and Julia clients, else R's own user cache.
download_cache <- function() {
  set_by_user <- Sys.getenv("MAPLESTATS_CACHE")
  if (nzchar(set_by_user)) {
    set_by_user
  } else {
    tools::R_user_dir("maplestats", "cache")
  }
}

# Only the folders maple_download() writes: the folder may hold other files.
cached_folders <- function(cache_dir) {
  folders <- list.dirs(cache_dir, recursive = FALSE)
  ours <- stringr::str_detect(basename(folders), "^\\d{8}-(en|fr)$") &
    file.exists(file.path(folders, "_title.txt"))
  folders[ours]
}

table_id <- function(table) {
  digits <- stringr::str_remove_all(as.character(table), "-")

  # A table number may carry a two-digit view suffix (14-10-0287-01).
  if (!isTRUE(stringr::str_detect(digits, "^\\d{8}(\\d{2})?$"))) {
    maplestats_abort("`table` is one number such as \"14-10-0287\".")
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

# StatCan's CSV column names, as the names maple_table() gives the same things.
same_names <- list(
  en = c(
    geo = "geography", uom = "unit", scalar_factor = "scale",
    vector = "vector_id"
  ),
  fr = c(
    periode_de_reference = "ref_date", geo = "geographie",
    unite_de_mesure = "unit", facteur_scalaire = "scale",
    vecteur = "vector_id", valeur = "value", statut = "status",
    symbole = "symbol"
  )
)

# Streams the zip to `file`; nothing is held in memory.
fetch_zip <- function(url, file, table) {
  response <- httr2::request(url) |>
    httr2::req_user_agent(paste0("maplestats-r/", package_version)) |>
    httr2::req_timeout(3600) |>
    httr2::req_error(is_error = \(response) FALSE) |>
    httr2::req_retry(max_tries = 3, retry_on_failure = TRUE)
  response <- rlang::try_fetch(
    httr2::req_perform(response, path = file),
    httr2_failure = \(error) {
      maplestats_abort(
        paste0(
          "The download of ", url, " failed after 3 tries. Check the ",
          "connection and run maple_download(\"", table, "\") again, or save ",
          "the zip in a browser and pass it as `zip`."
        ),
        class = "maplestats_download",
        parent = error
      )
    }
  )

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
  renamed <- same_names[[lang]][columns]
  columns[!is.na(renamed)] <- renamed[!is.na(renamed)]
  types <- purrr::map(columns, \(column) {
    if (column == "value") arrow::float64() else arrow::utf8()
  })

  source <- arrow::open_delim_dataset(
    csv,
    delim = delimiter,
    schema = do.call(arrow::schema, rlang::set_names(types, columns)),
    skip = 1
  )
  parquet <- file.path(work, "parquet")

  # "2026", "2026-11" or "2026-11-30" as the Date maple_table() gives; a fiscal
  # year "2025/2026" as the start of its first year.
  dated <- source |>
    dplyr::mutate(ref_date = as.Date(dplyr::case_when(
      stringr::str_length(ref_date) == 10 ~ ref_date,
      stringr::str_length(ref_date) == 7 &
        stringr::str_sub(ref_date, 5, 5) == "-" ~ paste0(ref_date, "-01"),
      TRUE ~ paste0(stringr::str_sub(ref_date, 1, 4), "-01-01")
    )))
  if (!"date" %in% columns) {
    dated <- dplyr::mutate(dated, date = ref_date, .after = "ref_date")
  }
  if ("vector_id" %in% columns) {
    dated <- dated |>
      dplyr::mutate(
        vector_id = as.integer(stringr::str_sub(.data$vector_id, 2, 20))
      )
  }
  arrow::write_dataset(dated, parquet, format = "parquet")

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

# A copy cached before 0.1.4 has no `date`: it is written again with it, once,
# keeping the time it was downloaded.
add_cached_date <- function(folder) {
  files <- list.files(folder, "[.]parquet$", full.names = TRUE)
  data <- arrow::open_dataset(files, format = "parquet")
  if ("date" %in% names(data)) {
    return(invisible())
  }
  downloaded <- file.mtime(folder)
  work <- tempfile("maplestats-", tmpdir = dirname(folder))
  on.exit(unlink(work, recursive = TRUE))
  data |>
    dplyr::mutate(date = .data$ref_date, .after = "ref_date") |>
    arrow::write_dataset(work, format = "parquet")
  file.copy(file.path(folder, "_title.txt"), work)
  rm(data)
  unlink(folder, recursive = TRUE)
  file.rename(work, folder)
  Sys.setFileTime(folder, downloaded)
}

#' Download a whole StatCan table and read it without loading it
#'
#' Fetches the table's full CSV file from Statistics Canada once, keeps it on
#' disk as Parquet and returns it as an `arrow` dataset: `dplyr` verbs such as
#' `filter()`, `group_by()` and `summarise()` work on it, and only `collect()`
#' brings the result into memory. Columns are named as [maple_table()] names
#' them: `ref_date` (a Date), `date` (the same day), `geography`,
#' the other dimensions, `value`,
#' `unit`, `scale` and `vector_id`; the rest of StatCan's columns keep their
#' names in snake_case, as text. `status` holds the file's symbols.
#'
#' `slice_tail(n = )` and `tail()` keep the latest `n` periods of each series,
#' as on a [maple_table()] query, so they need the `ref_date` and `vector_id`
#' columns. After `arrange()` they keep the last rows in that order.
#'
#' `filter()` reads dates written as text (`ref_date >= "2024-03"` or
#' `date >= "2024-03"`), as on a
#' query. Dimensions go by their column names only, not by `geo`.
#'
#' Needs the `arrow` package, and not the MapleStats server.
#'
#' The files stay in the folder named by the
#' `MAPLESTATS_CACHE` environment variable, else in the user cache folder
#' (`tools::R_user_dir("maplestats", "cache")`), until you remove them with
#' [maple_cache_clear()] or pass `refresh = TRUE`; a large table takes hundreds
#' of megabytes while it is converted. StatCan
#' sometimes answers scripts with a check that only a person in a browser can
#' pass. The package does not try to get past it: the error gives the link, and
#' `zip` takes the file you saved.
#'
#' @inheritParams maple_table
#' @param zip A zip of this table already downloaded from StatCan, to use
#'   instead of downloading.
#' @param refresh `TRUE` to download again when a copy is cached.
#' @param cache_dir Where the Parquet copies are kept.
#' @param client Not used: the file comes from Statistics Canada.
#' @return An `arrow` Dataset, with the citation as an attribute
#'   ([maple_citation()]).
#' @examplesIf interactive()
#' library(dplyr)
#' cpi <- maple_download("18-10-0004")
#' cpi |>
#'   filter(
#'     geography == "Canada",
#'     products_and_product_groups == "All-items"
#'   ) |>
#'   collect()
#' @export
maple_download <- function(table,
                           zip = NULL,
                           refresh = FALSE,
                           lang = c("en", "fr"),
                           cache_dir = download_cache(),
                           client = maple_default_client()) {
  rlang::check_installed("arrow", reason = "to use maple_download()")
  lang <- rlang::arg_match(lang)
  id <- table_id(table)
  folder <- file.path(cache_dir, paste0(id, "-", lang))

  if (!is.null(zip) || refresh || !dir.exists(folder)) {
    if (is.null(zip)) {
      link <- table_file_url(id, lang)
      zip <- tempfile(fileext = ".zip")
      on.exit(unlink(zip))
      fetch_zip(link, zip, table)
    }
    zip_to_parquet(zip, id, lang, folder)
  }

  add_cached_date(folder)

  # The title file sits beside the data and is not part of the dataset.
  files <- list.files(folder, "[.]parquet$", full.names = TRUE)
  data <- arrow::open_dataset(files, format = "parquet")
  class(data) <- c("maplestats_download", class(data))
  title <- readLines(file.path(folder, "_title.txt"), encoding = "UTF-8")
  attr(data, "citation") <- paste0(
    "Statistics Canada. Table ", stringr::str_sub(id, 1, 2), "-",
    stringr::str_sub(id, 3, 4), "-", stringr::str_sub(id, 5, 8), ", ",
    title, ". Downloaded ", format(file.mtime(folder), "%Y-%m-%d"), "."
  )
  data
}

# ---- Latest periods of a download --------------------------------------------

# arrow keeps no row order, so its own slice_tail() and tail() returned the
# oldest periods. arrow's verbs make a new object of a dataset: these keep the
# class that leads to the methods below, and the citation of `from`.
still_download <- function(x, from = NULL) {
  class(x) <- union("maplestats_download", class(x))
  attr(x, "citation") <- attr(from, "citation")
  attr(x, "sorted") <- attr(from, "sorted")
  x
}

#' @exportS3Method dplyr::filter
filter.maplestats_download <- function(.data, ...) {
  asked <- rlang::enquos(...)
  conditions <- asked
  day_column <- "date" %in% names(.data) &&
    inherits(dplyr::collect(utils::head(.data, 0))[["date"]], "Date")
  for (i in which(rlang::names2(asked) == "")) {
    env <- rlang::quo_get_env(asked[[i]])
    expr <- drop_pronoun(rlang::quo_get_expr(asked[[i]]), env)
    dated <- compare_days(expr, env, names(.data))
    if (day_column) {
      dated <- compare_days(dated, env, names(.data), quote(date), "date")
    }
    if (!identical(dated, expr)) {
      conditions[[i]] <- rlang::new_quosure(dated, env)
    }
  }
  if (identical(conditions, asked)) {
    return(still_download(NextMethod(), .data))
  }

  # A dataset is an environment, whose class would change for everyone: select()
  # makes it a query of its own.
  query <- dplyr::select(.data, dplyr::everything())
  class(query) <- setdiff(class(query), "maplestats_download")
  still_download(rlang::inject(dplyr::filter(query, !!!conditions)), .data)
}

#' @exportS3Method dplyr::mutate
mutate.maplestats_download <- function(.data, ...) {
  still_download(NextMethod(), .data)
}

#' @exportS3Method dplyr::select
select.maplestats_download <- function(.data, ...) {
  still_download(NextMethod(), .data)
}

#' @exportS3Method dplyr::rename
rename.maplestats_download <- function(.data, ...) {
  still_download(NextMethod(), .data)
}

download_join <- function(join, x, y, ...) {
  y <- rows_of(y)

  # As in filter(): a query of its own, which arrow's methods join.
  query <- dplyr::select(x, dplyr::everything())
  class(query) <- setdiff(class(query), "maplestats_download")
  out <- still_download(one_date(join, query, y, ...), x)
  attr(out, "citation") <- unique(c(attr(x, "citation"), attr(y, "citation")))
  out
}

#' @exportS3Method dplyr::left_join
left_join.maplestats_download <- function(x, y, ...) {
  download_join(dplyr::left_join, x, y, ...)
}

#' @exportS3Method dplyr::right_join
right_join.maplestats_download <- function(x, y, ...) {
  download_join(dplyr::right_join, x, y, ...)
}

#' @exportS3Method dplyr::inner_join
inner_join.maplestats_download <- function(x, y, ...) {
  download_join(dplyr::inner_join, x, y, ...)
}

#' @exportS3Method dplyr::full_join
full_join.maplestats_download <- function(x, y, ...) {
  download_join(dplyr::full_join, x, y, ...)
}

#' @exportS3Method dplyr::semi_join
semi_join.maplestats_download <- function(x, y, ...) {
  still_download(NextMethod(), x)
}

# Totals have no series: the class makes slice_tail() on them an error.
#' @exportS3Method dplyr::group_by
group_by.maplestats_download <- function(.data, ...) {
  still_download(NextMethod(), .data)
}

#' @exportS3Method dplyr::summarise
summarise.maplestats_download <- function(.data, ...) {
  still_download(NextMethod())
}

#' @exportS3Method dplyr::count
count.maplestats_download <- function(x, ...) {
  still_download(NextMethod())
}

#' @exportS3Method dplyr::distinct
distinct.maplestats_download <- function(.data, ...) {
  still_download(NextMethod(), .data)
}

# Sorted rows have an order of their own, which arrow's slice_tail() follows.
#' @exportS3Method dplyr::arrange
arrange.maplestats_download <- function(.data, ...) {
  out <- still_download(NextMethod(), .data)
  attr(out, "sorted") <- TRUE
  out
}

#' @exportS3Method dplyr::collect
collect.maplestats_download <- function(x, ...) {
  out <- NextMethod()
  class(out) <- union("maplestats_tbl", class(out))
  attr(out, "citation") <- attr(x, "citation")
  out
}

# Only two columns are read into memory, to find the first day a series keeps.
latest_periods <- function(data, n) {
  if (!rlang::is_integerish(n, n = 1, finite = TRUE) || n < 1) {
    maplestats_abort("`n` is a whole number of periods, 1 or more.")
  }
  grouped <- length(dplyr::group_vars(data)) > 0
  if (grouped || !all(c("ref_date", "vector_id") %in% names(data))) {
    maplestats_abort(paste(
      "slice_tail() and tail() on a downloaded table keep the latest periods",
      "of each series, by `ref_date` and `vector_id`: use them before",
      "group_by(), summarise() or select(), or arrange() or collect() first."
    ))
  }
  first_days <- data |>
    dplyr::select("vector_id", "ref_date") |>
    dplyr::collect() |>
    dplyr::slice_max(.data$ref_date, n = n, by = "vector_id") |>
    dplyr::summarise(.first_day = min(.data$ref_date), .by = "vector_id")
  data |>
    dplyr::inner_join(first_days, by = "vector_id") |>
    dplyr::filter(.data$ref_date >= .data$.first_day) |>
    dplyr::select(-".first_day") |>
    dplyr::arrange(!!!rlang::syms(c("vector_id", "ref_date"))) |>
    still_download(data)
}

#' @exportS3Method dplyr::slice_tail
slice_tail.maplestats_download <- function(.data, ..., n = 1, prop,
                                           by = NULL) {
  if (isTRUE(attr(.data, "sorted"))) {
    return(still_download(NextMethod(), .data))
  }
  if (!missing(prop) || !rlang::quo_is_null(rlang::enquo(by))) {
    maplestats_abort(paste(
      "slice_tail() on a downloaded table takes `n`, the latest periods of",
      "each series: collect() first to use `prop` or `by`."
    ))
  }
  latest_periods(.data, n)
}

#' @exportS3Method utils::tail
tail.maplestats_download <- function(x, n = 6L, ...) {
  if (isTRUE(attr(x, "sorted"))) {
    return(still_download(NextMethod(), x))
  }
  latest_periods(x, n)
}

#' List or remove the tables maple_download() keeps on disk
#'
#' The copies stay until you remove them. They are in the folder named by the
#' `MAPLESTATS_CACHE` environment variable, else in
#' `tools::R_user_dir("maplestats", "cache")`.
#'
#' @param cache_dir Where the Parquet copies are kept.
#' @return `maple_cache_list()` gives a tibble with one row per copy: `table`,
#'   `lang`, `title`, `size_mb`, `downloaded` and `path`.
#'   `maple_cache_clear()` returns the removed paths, invisibly.
#' @examples
#' maple_cache_list()
#' @export
maple_cache_list <- function(cache_dir = download_cache()) {
  folders <- cached_folders(cache_dir)
  tibble::tibble(
    table = stringr::str_sub(basename(folders), 1, 8),
    lang = stringr::str_sub(basename(folders), 10, 11),
    title = purrr::map_chr(folders, \(folder) {
      readLines(file.path(folder, "_title.txt"), n = 1, encoding = "UTF-8")
    }),
    size_mb = purrr::map_dbl(folders, \(folder) {
      files <- list.files(folder, recursive = TRUE, full.names = TRUE)
      sum(file.size(files)) / 1e6
    }),
    downloaded = as.Date(file.mtime(folders)),
    path = folders
  )
}

#' @rdname maple_cache_list
#' @param table A table number such as `"18-10-0004"` to remove only that
#'   table, or `NULL` for every copy.
#' @export
maple_cache_clear <- function(table = NULL, cache_dir = download_cache()) {
  folders <- cached_folders(cache_dir)
  if (!is.null(table)) {
    id <- table_id(table)
    folders <- folders[stringr::str_starts(basename(folders), id)]
  }
  unlink(folders, recursive = TRUE)
  invisible(folders)
}
