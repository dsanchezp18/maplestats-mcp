# The entry points of the pipeable interface. Each returns a query that the
# dplyr verbs in verbs.R fill in and collect() runs (run.R, sources.R). Nothing
# is sent before that.

new_query <- function(kind, tool, arguments, client, lang = "en") {
  structure(
    list(
      kind = kind, tool = tool, arguments = arguments, client = client,
      lang = lang, steps = list(), cache = new.env(parent = emptyenv())
    ),
    class = "maplestats_query"
  )
}

# The computations asked for, without the ones left at their default.
computations <- function(transform, frequency, aggregation, window,
                         index_base) {
  call <- rlang::caller_env()
  if (!is.null(frequency)) {
    frequency <- rlang::arg_match0(
      frequency, names(frequency_ppy),
      error_call = call
    )
  }
  if (!is.null(aggregation)) {
    aggregation <- rlang::arg_match0(
      aggregation, c("average", "sum", "end_of_period"),
      error_call = call
    )
  }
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
#' joins that start from the query, `$`, `[`, `nrow()` and `summary()` need no
#' `collect()`. Other `dplyr` verbs (`slice()`, `slice_head()`, `slice_min()`,
#' `slice_max()`, `slice_sample()`, `relocate()`, `rename_with()`,
#' `transmute()`, `reframe()`, `tally()`, `add_count()`, `rowwise()`,
#' `group_split()`, `semi_join()`, `anti_join()`, `cross_join()`,
#' `nest_join()`, `ungroup()`), `tidyr` verbs and functions such as `lm()` do:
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
#' Conditions on `ref_date` or `date` narrow the periods requested; `"2024"`,
#' `"2024-03"` and `"2024-Q1"` mean the whole period. Every other condition
#' (on `value`, or
#' mixing columns) is applied to the rows after they arrive.
#' `slice_tail(n = )` on a query keeps the latest `n` periods of each series,
#' not the last `n` rows as it does on a tibble (a message says so when there
#' are several series). Without it
#' and without a date condition, `collect()` returns the whole history, in
#' several requests when one is too large. The other verbs that need no
#' `collect()` run the query and then apply.
#'
#' `filter()` on the collected tibble takes the same dimension names and dates
#' (`ref_date >= "2024-03"`). There, as in `dplyr`, a column comes before a
#' variable of yours with the same name; write `.env$x` for the variable.
#'
#' A request for more than 300 series stops with an error: narrow it, or use
#' [maple_download()].
#'
#' Series go by their Bank of Canada Valet name (`"FXUSDCAD"`, `"V39079"`) or
#' their StatCan vector number (`41690973`, `"v41690973"`).
#'
#' @param table Table number (`"18-10-0004"`) or product id (`18100004`), as
#'   [maple_search()] returns it in the `id` of a `"statcan"` table.
#' @param series One or more series names or vector numbers.
#' @param source `"boc"` or `"statcan"`. `NULL` (the default) reads numbers,
#'   `"v41690973"` and `"V41690973"` as StatCan vectors and anything else as
#'   Bank of Canada series. An upper-case `V` name with six digits or fewer
#'   (`"V39079"`) is read as the Bank's. StatCan publishes those series under
#'   the same numbers.
#' @param transform A computation from the published levels:
#'   `"level"` (none), `"diff"`, `"pct_change"`, `"yoy_diff"`,
#'   `"yoy_pct_change"`, `"annualized_pct_change"`, `"index"` or
#'   `"moving_average"`. It comes back in `transformed_value`; `value` stays as
#'   published.
#' @param frequency `"monthly"`, `"quarterly"` or `"annual"`, to combine
#'   periods; `value` is then the combined level.
#' @param aggregation How periods combine: `"average"` (the default),
#'   `"sum"` or `"end_of_period"`.
#' @param window Periods in a moving average, or to average a change over.
#' @param index_base The period equal to 100, e.g. `"2020"`.
#' @param lang `"en"` or `"fr"`: the language of member names and labels.
#' @param client A client from [maple_client()]. These data are read from the
#'   publisher, without the MapleStats server; only [maple_code()] uses the
#'   client for them.
#' @return A query object (class `maplestats_query`). `collect()` on it gives a
#'   tibble, one row per series and period: `ref_date` (a Date), `date` (the
#'   same day, as `cansim` names it; a `date` column the result already has is
#'   kept), one column per dimension of a table,
#'   `value`, `unit`, `scale`, `status`, `symbol` and
#'   `vector_id` (Bank of Canada: `ref_date`, `date`,
#'   `series`, `value`, `label`,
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
#' rates$value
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
  if (length(series) == 0 || anyNA(series)) {
    maplestats_abort(
      "`series` is one or more series names or vector numbers, none missing."
    )
  }
  asked <-
    computations(transform, frequency, aggregation, window, index_base)

  # The Bank's Valet names use an upper-case V with five or six digits.
  vectors <- is.numeric(series) ||
    all(stringr::str_detect(series, "^(v\\d+|V\\d{7,})$"))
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
#' For sources without a function of their own. Needs the MapleStats server.
#' Give the tool's arguments here: they alone decide what is fetched.
#' `filter()`, `slice_tail()` and the other verbs then apply to the rows it
#' returns, as on a [maple_table()] query. Find tools and their arguments with
#' [maple_search_tools()].
#'
#' A row of [maple_search()] carries its tool and arguments, so it can be given
#' instead of a tool name; arguments in `...` are added to the row's, for those
#' it lists in `needs`.
#'
#' @inheritParams maple_call_tool
#' @param tool Tool name, or one row of [maple_search()].
#' @return A query object (class `maplestats_query`).
#' @examplesIf interactive()
#' maple_query("boc_search_series", query = "policy rate", limit = 5)
#' maple_query(maple_search("policy rate", source = "boc")[1, ])
#' @export
maple_query <- function(tool, ..., client = maple_default_client()) {
  # One row of maple_search(); anything else is a tool name.
  call <- if (is.data.frame(tool) && nrow(tool) == 1) {
    list(
      tool = tool$tool,
      arguments = utils::modifyList(tool$arguments[[1]], list(...))
    )
  } else if (is.data.frame(tool)) {
    maplestats_abort("Give one row of maple_search(), such as found[1, ].")
  } else {
    split_call(tool, list(...))
  }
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

#' The citation of a result
#'
#' @param x A query, a tibble from [dplyr::collect()] or [maple_get_data()], or
#'   the dataset from [maple_download()], before or after `filter()`,
#'   `select()`, `mutate()`, `arrange()` and the like. `summarise()` and
#'   `count()` drop the citation.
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
      "maple_download(). summarise() and count() drop it."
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
#' Needs the MapleStats server, which writes the script, for every source.
#'
#' @param x A query, or a tibble from [dplyr::collect()] or [maple_get_data()].
#' @param language `"r"`, `"python"`, `"stata"`, `"julia"`, `"sas"`,
#'   `"spss"`, `"matlab"`, `"excel"` or `"all"`. Not every tool has every
#'   language.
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
  local <- c(call$local, attr(x, "deflated"))
  note <- if (length(local) > 0) {
    paste0(
      "# Not in this script, apply after it: ",
      paste(local, collapse = "; "), "\n"
    )
  }
  code <- purrr::map_chr(scripts, \(script) paste0(note, script[["code"]]))
  if (language != "all") {
    return(code[[1]])
  }
  rlang::set_names(code, purrr::map_chr(scripts, "language"))
}
