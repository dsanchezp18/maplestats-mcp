# The entry points of the pipeable interface. Each returns a query that the
# dplyr verbs in verbs.R fill in and collect() runs (run.R, sources.R). Nothing
# is sent to the server before that.

new_query <- function(kind, tool, arguments, client, lang = "en") {
  structure(
    list(
      kind = kind, tool = tool, arguments = arguments, client = client,
      lang = lang, steps = list(), cache = new.env(parent = emptyenv())
    ),
    class = "maplestats_query"
  )
}

# The server computations asked for, without the ones left at their default.
computations <- function(transform, frequency, aggregation, window,
                         index_base) {
  asked <- purrr::compact(list(
    transform = transform,
    frequency = frequency,
    aggregation = aggregation,
    window = window,
    index_base = index_base
  ))
  if (identical(asked$transform, "level")) {
    asked$transform <- NULL
  }
  asked
}

transforms <- c(
  "level", "diff", "pct_change", "yoy_diff", "yoy_pct_change",
  "annualized_pct_change", "index", "moving_average"
)

#' A Statistics Canada table, or time series, as a query
#'
#' Start a pipeline and narrow it with `dplyr` verbs. It runs when it is
#' printed or used, and keeps what it fetched; build the query again to fetch
#' newer data.
#'
#' `ggplot2::ggplot()`, `as.data.frame()`, `as_tibble()`, `write.csv()`,
#' `head()`, `tail()`, [maple_citation()], `mutate()`, `select()`, `rename()`,
#' `arrange()`, `group_by()`, `summarise()`, `count()`, `distinct()`, `pull()`
#' and joins that start from the query need no `collect()`. Code that reads the
#' object itself (`$`, `[`, `nrow()`, `summary()`, `lm()`) does:
#' [dplyr::collect()] gives the tibble.
#'
#' `filter()` conditions on a dimension of a table (`geo == "Canada"`,
#' `geography %in% c("Ontario", "Quebec")`, `str_detect(products, "^Food")`)
#' are matched against the table's member list, and only those series are
#' requested. A dimension goes by its English or French name, its first word
#' (`products` for "Products and product groups") or, for the first one, `geo`.
#' A dimension that is not filtered takes its total or headline member; when it
#' has none, `collect()` says so and lists the members.
#'
#' Conditions on `ref_date` narrow the periods requested; `"2024"`, `"2024-03"`
#' and `"2024-Q1"` mean the whole period. Every other condition (on `value`, or
#' mixing columns) is applied to the rows after they arrive.
#' `slice_tail(n = )` on a query keeps the latest `n` periods of each series,
#' not the last `n` rows as it does on a tibble (a message says so when there
#' are several series). Without it
#' and without a date condition, `collect()` returns the whole history, in
#' several requests when one is too large. Other verbs (`mutate()`,
#' `summarise()`, `arrange()` and so on) run the query and then apply.
#'
#' A request for more than 300 series stops with an error: narrow it, or use
#' [maple_download()].
#'
#' Series go by their Bank of Canada Valet name (`"FXUSDCAD"`, `"V39079"`) or
#' their StatCan vector number (`41690973`, `"v41690973"`).
#'
#' @param table Table number (`"18-10-0004"`) or product id (`18100004`), as
#'   [maple_search()] returns it in `id`.
#' @param series One or more series names or vector numbers.
#' @param source `"boc"` or `"statcan"`. `NULL` (the default) reads numbers,
#'   `"v41690973"` and `"V41690973"` as StatCan vectors and anything else as
#'   Bank of Canada series. An upper-case `V` name with six digits or fewer
#'   (`"V39079"`) is read as the Bank's. StatCan publishes those series under
#'   the same numbers.
#' @param transform A computation the server does from the published levels:
#'   `"level"` (none), `"diff"`, `"pct_change"`, `"yoy_diff"`,
#'   `"yoy_pct_change"`, `"annualized_pct_change"`, `"index"` or
#'   `"moving_average"`. It comes back in `transformed_value` (Bank of Canada:
#'   `transformed_<series>`); `value` stays as published.
#' @param frequency `"monthly"`, `"quarterly"` or `"annual"`, to combine
#'   periods.
#' @param aggregation How periods combine: `"average"` (the server's default),
#'   `"sum"` or `"end_of_period"`.
#' @param window Periods in a moving average.
#' @param index_base The period equal to 100, e.g. `"2020"`.
#' @param lang `"en"` or `"fr"`: the language of member names and labels.
#' @param client A client from [maple_client()].
#' @return A query object (class `maplestats_query`). `collect()` on it gives a
#'   tibble, one row per series and period: `ref_date` (a Date), one column per
#'   dimension of a table, `value`, `unit`, `scale`, `status`, `symbol` and
#'   `vector_id` (Bank of Canada: `ref_date`, `series`, `value`, `label`,
#'   `unit`), and the citation and provenance as
#'   attributes.
#' @examplesIf interactive()
#' library(dplyr)
#'
#' # Printing runs the query
#' cpi <- maple_table("18-10-0004") |>
#'   filter(
#'     geo %in% c("Canada", "Alberta"),
#'     products == "All-items",
#'     ref_date >= "2024"
#'   )
#' cpi
#' maple_citation(cpi)
#'
#' maple_series("v41690973", transform = "yoy_pct_change") |>
#'   slice_tail(n = 12)
#'
#' # A tibble, for code that needs the columns themselves
#' rates <- maple_series("FXUSDCAD") |>
#'   slice_tail(n = 5) |>
#'   collect()
#' rates$values_fxusdcad
#' @export
maple_table <- function(table,
                        transform = "level",
                        frequency = NULL,
                        aggregation = NULL,
                        window = NULL,
                        index_base = NULL,
                        lang = c("en", "fr"),
                        client = maple_default_client()) {
  transform <- rlang::arg_match0(transform, transforms)
  new_query(
    "table",
    "wds_get_data_from_cube_coord",
    c(
      list(product_id = table),
      computations(transform, frequency, aggregation, window, index_base)
    ),
    client,
    rlang::arg_match(lang)
  )
}

#' @rdname maple_table
#' @export
maple_series <- function(series,
                         source = NULL,
                         transform = "level",
                         frequency = NULL,
                         aggregation = NULL,
                         window = NULL,
                         index_base = NULL,
                         lang = c("en", "fr"),
                         client = maple_default_client()) {
  lang <- rlang::arg_match(lang)
  transform <- rlang::arg_match0(transform, transforms)
  asked <-
    computations(transform, frequency, aggregation, window, index_base)

  # The Bank's Valet names use an upper-case V with five or six digits.
  vectors <- is.numeric(series) ||
    all(stringr::str_detect(series, "^(v\\d{5,}|V\\d{7,})$"))
  source <- source %||% if (vectors) "statcan" else "boc"
  source <- rlang::arg_match0(source, c("boc", "statcan"))

  if (source == "boc") {
    arguments <- c(list(series_names = I(as.character(series))), asked)
    return(new_query(
      "series", "boc_get_observations", arguments, client, lang
    ))
  }
  ids <- suppressWarnings(
    as.numeric(stringr::str_remove(as.character(series), "^[vV]"))
  )
  if (anyNA(ids)) {
    maplestats_abort(paste0(
      "A StatCan series is a vector number such as 41690973 or \"v41690973\". ",
      "For a table use maple_table()."
    ))
  }
  new_query(
    "vector", "wds_get_data_from_vectors",
    c(list(vector_ids = I(ids)), asked), client, lang
  )
}

#' A query for any of the server's tools
#'
#' For sources without a function of their own. Give the tool's arguments here;
#' `dplyr` verbs then apply to what it returns, after [dplyr::collect()]. Find
#' tools and their arguments with [maple_search_tools()].
#'
#' @inheritParams maple_call_tool
#' @return A query object (class `maplestats_query`).
#' @examplesIf interactive()
#' maple_query("boc_search_series", query = "policy rate", limit = 5)
#' @export
maple_query <- function(tool, ..., client = maple_default_client()) {
  call <- split_call(tool, list(...))
  new_query("tool", call$tool, call$arguments, client)
}

#' The members of a StatCan table
#'
#' Every dimension and member name, to use in `filter()`.
#'
#' @inheritParams maple_table
#' @return A tibble: `dimension` (the column name in results), `member`,
#'   `member_id` and `parent_member_id`.
#' @examplesIf interactive()
#' maple_members("14-10-0287")
#' @export
maple_members <- function(table, lang = c("en", "fr"),
                          client = maple_default_client()) {
  query <- maple_table(table, lang = rlang::arg_match(lang), client = client)
  purrr::map(table_dimensions(query), \(entry) {
    members <- entry[["members"]]
    tibble::tibble(
      dimension = clean_name(
        entry[[paste0("dimension_name_", query$lang)]] %||%
          entry[["dimension_name_en"]]
      ),
      member = member_names(entry, query$lang),
      member_id = cell(members, "member_id", as.integer),
      parent_member_id = cell(members, "parent_member_id", as.integer)
    )
  }) |>
    dplyr::bind_rows()
}

#' Find data to start a query from
#'
#' The `id` column feeds [maple_table()] (`"statcan"`), [maple_series()]
#' (`"boc"`), [maple_cmhc()] as `series` (`"cmhc"`, with `survey`),
#' [maple_alberta()] or [maple_quebec()]. To search the server's tools instead,
#' use [maple_search_tools()].
#'
#' @param query Words or a table number, in English or French.
#' @param source Where to look: `"statcan"` tables, `"boc"` Bank of Canada
#'   series, `"cmhc"` housing series, `"alberta"` Economic Dashboard tables or
#'   `"quebec"` tables of the Institut de la statistique du Quebec.
#' @param limit How many matches to return.
#' @inheritParams maple_table
#' @return A tibble: `id`, `title`, then the fields the server sends.
#' @examplesIf interactive()
#' maple_search("consumer price index", limit = 5)
#' maple_search("vacancy", source = "cmhc")
#' @export
maple_search <- function(query,
                         source = c(
                           "statcan", "boc", "cmhc", "alberta", "quebec"
                         ),
                         limit = 20,
                         lang = c("en", "fr"),
                         client = maple_default_client()) {
  source <- rlang::arg_match(source)
  lang <- rlang::arg_match(lang)
  call <- switch(source,
    statcan = list("wds_search_cubes", query = query, limit = limit),
    boc = list("boc_search_series", query = query, limit = limit),
    cmhc = list("cmhc_list_categories"),
    alberta = list("ab_economic_list_tables", query = query),
    quebec = list("isq_search_tables", query = query, limit = limit)
  )

  # A search stops at `limit` by design, so that warning says nothing new.
  found <- withCallingHandlers(
    get_rows(call[[1]], c(call[-1], lang = lang), client),
    maplestats_warning = function(warning) rlang::cnd_muffle(warning)
  )

  # CMHC has no search: its categories are matched on the words here.
  if (source == "cmhc" && nrow(found) > 0) {
    text <- spelling(paste(found$category_level_1, found$category_level_2))
    words <- stringr::str_split_1(spelling(query), " ")
    hit <- purrr::map(words, \(word) stringr::str_detect(text, word)) |>
      purrr::reduce(`&`)
    found <- found[hit, ]
    found$survey <- found$category_level_1
  }
  column <- switch(source,
    statcan = c("product_id", paste0("cube_title_", lang)),
    boc = c("name", "label"),
    cmhc = c("category_level_2", "category_level_2"),
    alberta = c("table", "table"),
    quebec = c("table", "title")
  )
  id <- found[[column[[1]]]]

  # With no match the result has counts and no rows of data sets.
  if (is.null(id) || length(id) == 0) {
    return(tibble::tibble(id = character(), title = character()))
  }
  title <- found[[column[[2]]]]
  found <- found[setdiff(names(found), c("id", "title", column[[1]]))]
  found <- tibble::add_column(found, id = id, title = title, .before = 1)
  if (source == "boc") {
    found <- boc_order(found, query, lang, client)
  }
  utils::head(found, limit)
}

# Discontinued series go last, and the policy rate itself, which the server's
# word search misses, goes first when that is what was asked.
boc_order <- function(found, query, lang, client) {
  if (!is.null(found[["status"]])) {
    found <- found[order(found$status == "discontinued"), ]
  }
  asked <- stringr::str_detect(
    spelling(query),
    paste0(
      "policy rate|overnight rate|target rate|",
      "taux directeur|financement a un jour"
    )
  )
  if (asked) {
    target <- call_server_tool(
      client, "boc_get_observations",
      list(series_names = I("V39079"), recent = 1, lang = lang), "full"
    )[["series"]][["V39079"]]
    first <- tibble::tibble(
      id = "V39079", title = target[["label"]], name = "V39079",
      label = target[["label"]], status = target[["status"]]
    )
    found <- dplyr::bind_rows(first, found[found$id != "V39079", ])
  }
  found
}

#' The citation of a result
#'
#' @param x A query, a tibble from [dplyr::collect()] or [maple_get_data()], or
#'   the dataset from [maple_download()].
#' @return A character vector, one element per distinct citation.
#' @examplesIf interactive()
#' library(dplyr)
#' maple_series("FXUSDCAD") |>
#'   slice_tail(n = 5) |>
#'   collect() |>
#'   maple_citation()
#' @export
maple_citation <- function(x) {
  if (inherits(x, "maplestats_query")) {
    x <- run_query(x)
  }
  citation <- attr(x, "citation")
  if (is.null(citation)) {
    maplestats_abort(paste0(
      "No citation here: pass the result of collect(), maple_get_data() or ",
      "maple_download() itself. summarise() and joins drop it."
    ))
  }
  citation
}

#' A script that fetches the same data straight from the publisher
#'
#' The script does not go through MapleStats, so it suits a replication
#' package. It works on a query and on a collected tibble. Steps that ran on
#' your machine (a condition on `value`, for example) are not in the script:
#' they are listed in a comment at its top.
#'
#' @param x A query, or a tibble from [dplyr::collect()] or [maple_get_data()].
#' @param language `"r"`, `"python"`, `"stata"`, `"julia"`, `"sas"`,
#'   `"excel"` or `"all"`. Not every tool has every language.
#' @param lang `"en"` or `"fr"` for the notes.
#' @param client A client from [maple_client()]. Defaults to the query's.
#' @return The script as one string, ready for [writeLines()]; with `"all"`, a
#'   character vector named by language.
#' @examplesIf interactive()
#' library(dplyr)
#' script <- maple_series("FXUSDCAD") |>
#'   slice_tail(n = 5) |>
#'   maple_code("r")
#' cat(script)
#' @export
maple_code <- function(x, language = "r", lang = c("en", "fr"),
                       client = NULL) {
  lang <- rlang::arg_match(lang)
  query <- if (inherits(x, "maplestats_query")) x else attr(x, "query")

  if (!is.null(query)) {
    call <- script_call(query)
    client <- client %||% query$client
  } else if (!is.null(attr(x, "tool"))) {
    call <- list(tool = attr(x, "tool"), arguments = attr(x, "arguments"))
    client <- client %||% maple_default_client()
  } else {
    maplestats_abort(paste0(
      "maple_code() takes a query or a tibble from collect() or ",
      "maple_get_data(); summarise() and joins drop what it needs."
    ))
  }

  result <- maple_reproduce_code(
    call$tool, call$arguments, language, lang, client
  )
  scripts <- result[["scripts"]]
  if (length(scripts) == 0) {
    maplestats_abort(paste0(
      "No ", language, " script for ", call$tool, ". ",
      paste(unlist(result[["notes"]]), collapse = " ")
    ))
  }
  note <- if (length(call$local) > 0) {
    paste0(
      "# Not in this script, apply after it: ",
      paste(call$local, collapse = "; "), "\n"
    )
  }
  code <- purrr::map_chr(scripts, \(script) paste0(note, script[["code"]]))
  if (language != "all") {
    return(code[[1]])
  }
  rlang::set_names(code, purrr::map_chr(scripts, "language"))
}
