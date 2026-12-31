# Find data with the server's data_search tool, one search over every source.

# Source names this package took before data_search, as the server calls them.
# Only these lower-case spellings: "Alberta" asks every source of the province.
source_aliases <- c(alberta = "ab_economic", quebec = "isq")

# data_search ranks text matches, and the label of the policy rate (V39079) does
# not say "policy rate": it is put first when that is what was asked.
policy_rate_words <- paste0(
  "policy rate|overnight rate|target rate|",
  "taux directeur|financement a un jour"
)
policy_rate_titles <- c(
  en = "Target for the overnight rate (business daily)",
  fr = "Taux cible du financement \u00e0 un jour (quotidien ouvrable)"
)

#' Find data across every source
#'
#' One search over Statistics Canada, the Bank of Canada, CMHC, federal,
#' provincial and international catalogues and open-data portals. Each row says
#' which tool fetches it and with what arguments: `maple_query(found[1, ])` runs
#' it. The `id` of a `"statcan"` table also feeds [maple_table()], a `"boc"`
#' series [maple_series()], a `"cmhc"` row [maple_cmhc()] (as `series`, with
#' `survey`), and an `"ab_economic"` or `"isq"` table [maple_alberta()] or
#' [maple_quebec()]. To search the server's tools instead, use
#' [maple_search_tools()].
#'
#' City and regional portals are asked when the query names the place, or with
#' `source = "cities"`. Sources that did not answer are named in a warning
#' (class `maplestats_warning`) and kept in `attr(x, "failed")`; those not asked
#' are in `attr(x, "skipped")`, and the number of matches before the limits in
#' `attr(x, "total_matches")`.
#'
#' @param query Words or a table number, in English or French.
#' @param source Where to look, one or more of: a source (`"statcan"` tables,
#'   `"boc"`, `"cmhc"`, `"eurostat"`, `"ckan:on"`, `"socrata:calgary"`), a
#'   family (`"ckan"`, `"socrata"`, `"arcgis_hub"`, `"sdmx"`), a city or
#'   province name, or a group (`"statcan"`, `"federal"`, `"provincial"`,
#'   `"cities"`, `"international"`, `"tools"`). `"alberta"` is the Alberta
#'   Economic Dashboard and `"quebec"` the Institut de la statistique du Quebec.
#'   `NULL` (the default) searches all sources. With one source named, its own
#'   rows come first.
#' @param limit How many matches to return, at most 100.
#' @param per_source Most rows from one source. The default is 5 over all
#'   sources, and `limit` when `source` is given.
#' @param timeout_seconds Seconds each source has to answer, 2 to 40 (the
#'   server's default is 10).
#' @inheritParams maple_table
#' @return A tibble, best match first: `source`, `id`, `title`, `description`,
#'   `kind`, `tool`, `arguments` (a list column), `needs` (arguments of the tool
#'   that the search could not fill), `period`, `url`, `score` and `also_in`;
#'   CMHC rows add `survey`.
#' @examplesIf interactive()
#' found <- maple_search("building permits Ottawa")
#' attr(found, "failed")
#' maple_query(found[1, ])
#'
#' maple_search("consumer price index", source = "statcan", limit = 5)
#' maple_search("vacancy rate", source = "cmhc")
#' @export
maple_search <- function(query,
                         source = NULL,
                         limit = 20,
                         lang = c("en", "fr"),
                         client = maple_default_client(),
                         per_source = NULL,
                         timeout_seconds = NULL) {
  lang <- rlang::arg_match(lang)
  asked <- source
  renamed <- asked %in% names(source_aliases)
  asked[renamed] <- source_aliases[asked[renamed]]

  # A named source may fill the whole result, as a search of it did before.
  arguments <- purrr::compact(list(
    query = query,
    source = asked,
    limit = limit,
    lang = lang,
    per_source = per_source %||% if (!is.null(source)) limit,
    timeout_seconds = timeout_seconds
  ))
  result <- call_server_tool(client, "data_search", arguments, "full")

  hits <- result[["results"]]
  text <- function(field) {
    purrr::map_chr(hits, \(hit) hit[[field]] %||% NA_character_)
  }
  texts <- function(field) {
    purrr::map(hits, \(hit) as.character(unlist(hit[[field]])))
  }
  found <- tibble::tibble(
    source = text("source"),
    id = text("id"),
    title = text("title"),
    description = text("description"),
    kind = text("kind"),
    tool = text("tool"),
    arguments = purrr::map(hits, "arguments"),
    needs = texts("needs"),
    period = text("period"),
    url = text("url"),
    score = purrr::map_dbl(hits, "score"),
    also_in = texts("also_in")
  )

  # maple_cmhc() takes the series and survey names, not the server's joined id.
  cmhc <- which(found$source == "cmhc")
  if (length(cmhc) > 0) {
    level <- function(name) {
      purrr::map_chr(found$arguments[cmhc], name)
    }
    found$survey <- NA_character_
    found$survey[cmhc] <- level("category_level_1")
    found$id[cmhc] <- level("category_level_2")
  }

  # "statcan" is also a group and "cmhc" covers its Excel tables: the rows whose
  # id starts a query go first.
  if (length(asked) == 1) {
    main <- if (asked == "ab_economic") {
      found$kind == "table"
    } else {
      found$source == asked
    }
    found <- found[order(!main), ]
  }

  rate <- (is.null(asked) || "boc" %in% asked) &&
    stringr::str_detect(spelling(query), policy_rate_words)
  if (rate) {
    target <- tibble::tibble(
      source = "boc", id = "V39079", title = policy_rate_titles[[lang]],
      kind = "series", tool = "boc_get_observations",
      arguments = list(list(series_names = list("V39079"), recent = 12)),
      needs = list(character()), also_in = list(character())
    )
    others <- found[!(found$source == "boc" & found$id == "V39079"), ]
    found <- dplyr::bind_rows(target, others)
  }
  found <- utils::head(found, limit)

  # One row per source that gave no answer, or was not asked.
  issues <- function(field) {
    entries <- result[[field]]
    sources <- purrr::map(entries, \(entry) as.character(entry[["sources"]]))
    times <- lengths(sources)
    tibble::tibble(
      source = as.character(unlist(sources)),
      reason = rep(purrr::map_chr(entries, "reason"), times),
      detail = rep(
        purrr::map_chr(entries, \(entry) entry[["detail"]] %||% NA_character_),
        times
      )
    )
  }
  failed <- issues("failed")
  if (nrow(failed) > 0) {
    rlang::warn(
      paste0(
        "data_search: no answer from ",
        paste0(failed$source, " (", failed$reason, ")", collapse = ", "),
        ", so results may miss them. See attr(x, \"failed\")."
      ),
      class = "maplestats_warning"
    )
  }
  attr(found, "failed") <- failed
  attr(found, "skipped") <- issues("skipped")
  attr(found, "total_matches") <- result[["total_matches"]]
  found
}
