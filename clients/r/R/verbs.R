# The dplyr verbs a query accepts. filter() and slice_tail() are recorded and
# run at collect(), so what the server can do is asked of it. Every other verb
# runs the query first and then applies to the tibble.

add_step <- function(query, step) {
  query$steps <- c(query$steps, list(step))
  query
}

#' @exportS3Method dplyr::filter
filter.maplestats_query <- function(.data, ..., .by = NULL, .preserve = FALSE) {
  conditions <- rlang::enquos(...)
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

#' @export
print.maplestats_query <- function(x, ...) {
  arguments <- purrr::imap_chr(purrr::compact(x$arguments), \(value, name) {
    value <- if (inherits(value, "AsIs")) unclass(value) else value
    paste0(name, " = ", paste(deparse(value), collapse = " "))
  })
  cat("<maplestats_query> ", x$tool, "\n", sep = "")
  cat(paste0("  ", c(arguments, step_text(x$steps))), sep = "\n")
  cat("Run with dplyr::collect(); get the script with maple_code().\n")
  invisible(x)
}

step_text <- function(steps) {
  purrr::map_chr(steps, \(step) {
    if (step$type == "tail") {
      return(paste0("slice_tail(n = ", step$n, ")"))
    }
    paste0(
      "filter(",
      paste(purrr::map_chr(step$conditions, rlang::as_label), collapse = ", "),
      ")"
    )
  })
}
