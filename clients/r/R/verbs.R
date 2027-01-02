# What a query accepts. filter() and slice_tail() are recorded and run with it,
# so what the source can do is asked of it. Printing, collect() and the other
# verbs and conversions below run the query and then apply to the tibble.

add_step <- function(query, step) {
  query$steps <- c(query$steps, list(step))
  # A changed query has its own result to fetch.
  query$cache <- new.env(parent = emptyenv())
  query
}

#' @exportS3Method dplyr::filter
filter.maplestats_query <- function(.data, ..., .by = NULL, .preserve = FALSE) {
  conditions <- purrr::map(rlang::enquos(...), snapshot)
  if (any(rlang::names2(conditions) != "")) {
    maplestats_abort("filter() takes conditions: use `==`, not `=`.")
  }
  if (!rlang::quo_is_null(rlang::enquo(.by))) {
    return(dplyr::filter(run_query(.data), !!!conditions, .by = {{ .by }}))
  }
  add_step(.data, list(type = "filter", conditions = conditions))
}

#' @exportS3Method dplyr::slice_tail
slice_tail.maplestats_query <- function(.data, ..., n, prop, by = NULL) {
  grouped <- !rlang::quo_is_null(rlang::enquo(by))
  n <- if (missing(n)) 1 else n

  # A share of the rows, groups or a negative n need the rows first.
  if (!missing(prop)) {
    return(dplyr::slice_tail(run_query(.data), prop = prop, by = {{ by }}))
  }
  if (grouped || !rlang::is_integerish(n, n = 1, finite = TRUE) || n < 1) {
    return(dplyr::slice_tail(run_query(.data), n = n, by = {{ by }}))
  }
  add_step(.data, list(type = "tail", n = n))
}

#' @exportS3Method dplyr::collect
collect.maplestats_query <- function(x, ...) {
  run_query(x)
}

#' @exportS3Method dplyr::mutate
mutate.maplestats_query <- function(.data, ...) {
  dplyr::mutate(run_query(.data), ...)
}

#' @exportS3Method dplyr::select
select.maplestats_query <- function(.data, ...) {
  dplyr::select(run_query(.data), ...)
}

#' @exportS3Method dplyr::rename
rename.maplestats_query <- function(.data, ...) {
  dplyr::rename(run_query(.data), ...)
}

#' @exportS3Method dplyr::arrange
arrange.maplestats_query <- function(.data, ...) {
  dplyr::arrange(run_query(.data), ...)
}

#' @exportS3Method dplyr::group_by
group_by.maplestats_query <- function(.data, ...) {
  dplyr::group_by(run_query(.data), ...)
}

#' @exportS3Method dplyr::summarise
summarise.maplestats_query <- function(.data, ...) {
  dplyr::summarise(run_query(.data), ...)
}

#' @exportS3Method dplyr::distinct
distinct.maplestats_query <- function(.data, ...) {
  dplyr::distinct(run_query(.data), ...)
}

#' @exportS3Method dplyr::count
count.maplestats_query <- function(x, ...) {
  dplyr::count(run_query(x), ...)
}

#' @exportS3Method dplyr::pull
pull.maplestats_query <- function(.data, ...) {
  dplyr::pull(run_query(.data), ...)
}

# Verbs that are not run for a query: say so rather than "no applicable method".
needs_rows <- function(verb) {
  maplestats_abort(paste0(
    verb, "() works on rows: collect() the query first, then ", verb, "()."
  ))
}

#' @exportS3Method dplyr::slice
slice.maplestats_query <- function(.data, ...) needs_rows("slice")

#' @exportS3Method dplyr::slice_head
slice_head.maplestats_query <- function(.data, ...) needs_rows("slice_head")

#' @exportS3Method dplyr::relocate
relocate.maplestats_query <- function(.data, ...) needs_rows("relocate")

#' @exportS3Method dplyr::slice_min
slice_min.maplestats_query <- function(.data, ...) needs_rows("slice_min")

#' @exportS3Method dplyr::slice_max
slice_max.maplestats_query <- function(.data, ...) needs_rows("slice_max")

#' @exportS3Method dplyr::slice_sample
slice_sample.maplestats_query <- function(.data, ...) {
  needs_rows("slice_sample")
}

#' @exportS3Method dplyr::transmute
transmute.maplestats_query <- function(.data, ...) needs_rows("transmute")

#' @exportS3Method dplyr::reframe
reframe.maplestats_query <- function(.data, ...) needs_rows("reframe")

#' @exportS3Method dplyr::rename_with
rename_with.maplestats_query <- function(.data, ...) needs_rows("rename_with")

#' @exportS3Method dplyr::tally
tally.maplestats_query <- function(x, ...) needs_rows("tally")

#' @exportS3Method dplyr::add_count
add_count.maplestats_query <- function(x, ...) needs_rows("add_count")

#' @exportS3Method dplyr::rowwise
rowwise.maplestats_query <- function(data, ...) needs_rows("rowwise")

#' @exportS3Method dplyr::group_split
group_split.maplestats_query <- function(.tbl, ...) needs_rows("group_split")

#' @exportS3Method dplyr::cross_join
cross_join.maplestats_query <- function(x, y, ...) needs_rows("cross_join")

#' @exportS3Method dplyr::nest_join
nest_join.maplestats_query <- function(x, y, ...) needs_rows("nest_join")

#' @exportS3Method dplyr::semi_join
semi_join.maplestats_query <- function(x, y, ...) needs_rows("semi_join")

#' @exportS3Method dplyr::anti_join
anti_join.maplestats_query <- function(x, y, ...) needs_rows("anti_join")

#' @exportS3Method dplyr::ungroup
ungroup.maplestats_query <- function(x, ...) needs_rows("ungroup")

# A join may have a query on either side once the first is a query.
rows_of <- function(x) {
  if (inherits(x, "maplestats_query")) run_query(x) else x
}

#' @exportS3Method dplyr::left_join
left_join.maplestats_query <- function(x, y, ...) {
  joined(dplyr::left_join, x, y, ...)
}

#' @exportS3Method dplyr::right_join
right_join.maplestats_query <- function(x, y, ...) {
  joined(dplyr::right_join, x, y, ...)
}

#' @exportS3Method dplyr::inner_join
inner_join.maplestats_query <- function(x, y, ...) {
  joined(dplyr::inner_join, x, y, ...)
}

#' @exportS3Method dplyr::full_join
full_join.maplestats_query <- function(x, y, ...) {
  joined(dplyr::full_join, x, y, ...)
}

#' @export
as.data.frame.maplestats_query <- function(x, row.names = NULL, # nolint
                                           optional = FALSE, ...) {
  as.data.frame(run_query(x), row.names = row.names, optional = optional, ...)
}

#' @exportS3Method tibble::as_tibble
as_tibble.maplestats_query <- function(x, ...) {
  run_query(x)
}

# Without these, head() and tail() would cut up the query itself.
#' @exportS3Method utils::head
head.maplestats_query <- function(x, ...) {
  utils::head(run_query(x), ...)
}

#' @exportS3Method utils::tail
tail.maplestats_query <- function(x, ...) {
  utils::tail(run_query(x), ...)
}

# ggplot2 turns data it does not know into a data frame with fortify().
#' @exportS3Method ggplot2::fortify
fortify.maplestats_query <- function(model, data, ...) {
  run_query(model)
}

# Printing runs the query. One that cannot run says what it still needs, and is
# not sent again until you collect() it.
#' @export
print.maplestats_query <- function(x, ...) {
  arguments <- purrr::imap_chr(purrr::compact(x$arguments), \(value, name) {
    value <- if (inherits(value, "AsIs")) unclass(value) else value
    paste0(name, " = ", paste(deparse(value), collapse = " "))
  })
  cat("# maplestats query: ", x$tool, "\n", sep = "")
  cat(paste0("#   ", c(arguments, step_text(x$steps))), sep = "\n")
  data <- rlang::try_fetch(query_rows(x), maplestats_error = \(error) error)
  if (inherits(data, "maplestats_error")) {
    cat("Cannot run: ", conditionMessage(data), "\n", sep = "")
    cat("Change the query, or collect() to try again.\n")
  } else {
    print(data, ...)
  }
  invisible(x)
}

# A query answers `$`, `[[`, `[`, nrow() and summary() with its rows, never
# with a silent NULL. Its own fields stay reachable.
query_fields <- c(
  "kind", "tool", "arguments", "client", "lang", "steps", "cache"
)

#' @export
`$.maplestats_query` <- function(x, name) {
  if (name %in% query_fields) .subset2(x, name) else query_rows(x)[[name]]
}

#' @export
`[[.maplestats_query` <- function(x, i, ...) {
  if (is.character(i) && i %in% query_fields) {
    return(.subset2(x, i))
  }
  query_rows(x)[[i, ...]]
}

#' @export
`[.maplestats_query` <- function(x, ...) {
  data <- query_rows(x)
  data[...]
}

#' @export
dim.maplestats_query <- function(x) {
  dim(query_rows(x))
}

#' @exportS3Method utils::str
str.maplestats_query <- function(object, ...) {
  utils::str(query_rows(object), ...)
}

#' @export
dimnames.maplestats_query <- function(x) {
  dimnames(query_rows(x))
}

#' @export
summary.maplestats_query <- function(object, ...) {
  summary(query_rows(object), ...)
}

# ---- The result --------------------------------------------------------------

# filter() on a fetched result still takes the query's dimension names (`geo`,
# `products`) and dates written as text. Otherwise it compares as dplyr does: a
# column comes before a variable of the same name.
#' @exportS3Method dplyr::filter
filter.maplestats_tbl <- function(.data, ..., .by = NULL, .preserve = FALSE) {
  titles <- attr(.data, "dimensions")
  dimensions <- purrr::map(titles, \(title) list(dimension_name_en = title))
  columns <- names(.data)
  rewrite <- function(expr) {
    if (is.name(expr)) {
      name <- as.character(expr)
      position <- if (!name %in% columns) match_dimension(name, dimensions)
      found <- !is.null(position) && !is.na(position)
      return(if (found) as.name(titles[[position]]) else expr)
    }
    if (!is.call(expr)) {
      return(expr)
    }
    if (identical(expr[[1]], quote(`$`))) {
      return(expr)
    }
    as.call(c(expr[[1]], purrr::map(as.list(expr)[-1], rewrite)))
  }

  # OSFI's fiscal quarters are text ("2026-Q1").
  quarters <- is.character(.data[["ref_date"]]) &&
    all(stringr::str_detect(.data[["ref_date"]], "^\\d{4}-Q[1-4]$"))
  days <- if (quarters) {
    rlang::call2(period_days, quote(ref_date))
  } else {
    quote(ref_date)
  }
  dated <- quarters || inherits(.data[["ref_date"]], "Date")
  day_column <- inherits(.data[["date"]], "Date")
  conditions <- rlang::enquos(...)
  for (i in seq_along(conditions)) {
    quo <- snapshot(conditions[[i]])
    env <- rlang::quo_get_env(quo)
    expr <- drop_pronoun(rlang::quo_get_expr(quo), env)
    expr <- rewrite(resolve(expr, env, columns))
    if (dated) {
      expr <- compare_days(expr, env, columns, days)
    }
    if (day_column) {
      expr <- compare_days(expr, env, columns, quote(date), "date")
    }
    conditions[[i]] <- rlang::new_quosure(expr, env)
  }
  kept <- class(.data)
  class(.data) <- setdiff(kept, "maplestats_tbl")
  out <- dplyr::filter(
    .data, !!!conditions,
    .by = {{ .by }}, .preserve = .preserve
  )
  class(out) <- union("maplestats_tbl", class(out))
  out
}

# ---- `date` in joins ---------------------------------------------------------

# Whether `by` matches `ref_date` with `ref_date`, and not on `date`. NULL is
# every column the two tables share.
on_ref_date <- function(by) {
  if (is.null(by)) {
    return(TRUE)
  }
  if (inherits(by, "dplyr_join_by")) {
    same <- by$x == "ref_date" & by$y == "ref_date" & by$condition == "=="
    return(any(same) && !"date" %in% c(by$x, by$y))
  }
  left <- rlang::names2(by)
  right <- unname(unlist(by))
  left[left == ""] <- right[left == ""]
  any(left == "ref_date" & right == "ref_date") &&
    !"date" %in% c(left, right)
}

# Whether `data` has a `ref_date` of days and no `date` other than those days,
# so that `date` can be left out and written again from `ref_date`.
only_own_day <- function(data) {
  if (!"ref_date" %in% names(data)) {
    return(FALSE)
  }
  if (is.data.frame(data)) {
    days <- period_days(data[["ref_date"]])
    if (!inherits(days, "Date")) {
      return(FALSE)
    }
    date <- data[["date"]]
    same <- inherits(date, "Date") &&
      identical(as.numeric(date), as.numeric(days))
    return(is.null(date) || same)
  }
  if (!"date" %in% names(data)) {
    return(TRUE)
  }
  empty <- dplyr::collect(utils::head(data, 0))
  if (!inherits(empty$date, "Date") || !inherits(empty$ref_date, "Date")) {
    return(FALSE)
  }

  # A downloaded table: look for one day that differs.
  other <- data |>
    dplyr::ungroup() |>
    dplyr::select("ref_date", "date") |>
    dplyr::filter(date != ref_date | is.na(date) != is.na(ref_date)) |>
    utils::head(1) |>
    dplyr::collect()
  nrow(other) == 0
}

# Two results joined by `ref_date` keep one `date`, after it, not `date.x` and
# `date.y`. A `date` that says something else is left to dplyr.
one_date <- function(join, x, y, ...) {
  asked <- list(...)
  by <- asked[["by"]]
  if (is.null(by) && length(asked) > 0 && rlang::names2(asked)[[1]] == "") {
    by <- asked[[1]]
  }
  rewrite <- ("date" %in% names(x) || "date" %in% names(y)) &&
    !isTRUE(asked[["keep"]]) && on_ref_date(by) &&
    only_own_day(x) && only_own_day(y)
  if (!rewrite) {
    return(join(x, y, ...))
  }
  out <- join(
    dplyr::select(x, -dplyr::any_of("date")),
    dplyr::select(y, -dplyr::any_of("date")),
    ...
  )
  if (is.data.frame(out)) {
    return(add_date(out))
  }
  dplyr::mutate(out, date = .data$ref_date, .after = "ref_date")
}

# A join cites both tables. The script of one of them would not rebuild the
# result, so maple_code() refuses it.
joined <- function(join, x, y, ...) {
  x <- rows_of(x)
  y <- rows_of(y)
  citation <- unique(c(attr(x, "citation"), attr(y, "citation")))
  about <- dplyr::distinct(dplyr::bind_rows(attr(x, "about"), attr(y, "about")))
  class(x) <- setdiff(class(x), "maplestats_tbl")
  out <- one_date(join, x, y, ...)
  for (name in c("tool", "arguments", "query", "note", "provenance")) {
    attr(out, name) <- NULL
  }
  attr(out, "citation") <- citation
  attr(out, "about") <- about
  out
}

#' @exportS3Method dplyr::left_join
left_join.maplestats_tbl <- function(x, y, ...) {
  joined(dplyr::left_join, x, y, ...)
}

#' @exportS3Method dplyr::right_join
right_join.maplestats_tbl <- function(x, y, ...) {
  joined(dplyr::right_join, x, y, ...)
}

#' @exportS3Method dplyr::inner_join
inner_join.maplestats_tbl <- function(x, y, ...) {
  joined(dplyr::inner_join, x, y, ...)
}

#' @exportS3Method dplyr::full_join
full_join.maplestats_tbl <- function(x, y, ...) {
  joined(dplyr::full_join, x, y, ...)
}

# ---- Re-exports --------------------------------------------------------------

#' @export
dplyr::filter

#' @export
dplyr::slice_tail

#' @export
dplyr::collect

# A condition is a quosure, or once planned a list holding its expression.
condition_label <- function(condition) {
  if (rlang::is_quosure(condition)) {
    return(rlang::as_label(condition))
  }
  rlang::as_label(condition$expr)
}

step_text <- function(steps) {
  purrr::map_chr(steps, \(step) {
    if (step$type == "tail") {
      return(paste0("slice_tail(n = ", step$n, ")"))
    }
    paste0(
      "filter(",
      paste(purrr::map_chr(step$conditions, condition_label), collapse = ", "),
      ")"
    )
  })
}
