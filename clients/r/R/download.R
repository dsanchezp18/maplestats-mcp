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

#' Download a whole StatCan table and read it without loading it
#'
#' Fetches the table's full CSV file from Statistics Canada once, keeps it on
#' disk as Parquet and returns it as an `arrow` dataset: `dplyr` verbs such as
#' `filter()`, `group_by()` and `summarise()` work on it, and only `collect()`
#' brings the result into memory. Columns are named as [maple_table()] names
#' them: `ref_date` (a Date), `geography`, the other dimensions, `value`,
#' `unit`, `scale` and `vector_id`; the rest of StatCan's columns keep their
#' names in snake_case, as text. `status` holds the file's symbols.
#'
#' Needs the `arrow` package. The files stay in the folder named by the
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
