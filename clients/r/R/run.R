# Run a query: decide what to ask the server for, fetch it (in pages when the
# server trims it to its size budget), then apply the rest of the steps here.

max_series <- 50
max_pages <- 30
first_day <- "1800-01-01"

# The server's words for a result it did not send whole.
trim_words <- paste0(
  "Trimmed to fit|Returned the most recent|",
  "R\u00e9ponse r\u00e9duite|Seules les"
)
computed_names <- c("transform", "frequency", "window", "index_base")

# ---- Dimensions and members -------------------------------------------------

# A name with case, accents and punctuation set aside, as the server compares.
spelling <- function(text) {
  text |>
    stringi::stri_trans_general("Latin-ASCII") |>
    stringr::str_to_lower() |>
    stringr::str_replace_all("[^0-9a-z]+", " ") |>
    stringr::str_trim()
}

# A table's dimensions with every member, kept for the session.
table_dimensions <- function(query) {
  table <- as.character(query$arguments$product_id)
  key <- paste(query$client$url, table)
  if (!is.null(the$tables[[key]])) {
    return(the$tables[[key]])
  }
  metadata <- function(...) {
    call_server_tool(
      query$client, "wds_get_cube_metadata",
      list(product_id = table, footnote_limit = 0, member_limit = 500, ...),
      "full"
    )
  }
  dimensions <- metadata()[["dimensions"]]

  # A large dimension (a geography or classification) comes in several pages.
  dimensions <- purrr::map(dimensions, \(dimension) {
    repeat {
      have <- length(dimension[["members"]])
      if (have >= (dimension[["member_count"]] %||% have)) {
        return(dimension)
      }
      page <- metadata(
        dimension = dimension[["dimension_position_id"]],
        member_offset = have
      )
      more <- page[["dimensions"]][[1]][["members"]]
      if (length(more) == 0) {
        maplestats_abort(paste0(
          "Could not read every member of ", dimension[["dimension_name_en"]],
          "; use maple_download(\"", table, "\")."
        ))
      }
      dimension[["members"]] <- c(dimension[["members"]], more)
    }
  })
  the$tables[[key]] <- dimensions
  dimensions
}

# The position of the dimension `name` means, or NA: its name, `geo` for the
# first, or the first word of just one of them.
match_dimension <- function(name, dimensions) {
  if (length(dimensions) == 0) {
    return(NA_integer_)
  }
  wanted <- spelling(name)
  english <- spelling(purrr::map_chr(dimensions, "dimension_name_en"))
  french <- spelling(purrr::map_chr(
    dimensions, \(d) d[["dimension_name_fr"]] %||% ""
  ))
  exact <- which(english == wanted | french == wanted)
  if (length(exact) > 0) {
    return(exact[[1]])
  }
  if (wanted == "geo") {
    return(1L)
  }
  other <- c(sex = "gender", gender = "sex", sexe = "genre", genre = "sexe")
  if (wanted %in% names(other)) {
    renamed <- which(english == other[wanted] | french == other[wanted])
    if (length(renamed) == 1) {
      return(renamed)
    }
  }
  start <- paste0(wanted, " ")
  prefixed <- which(startsWith(english, start) | startsWith(french, start))
  if (length(prefixed) == 1) prefixed else NA_integer_
}

member_names <- function(dimension, lang) {
  purrr::map_chr(dimension[["members"]], \(member) {
    member[[paste0("member_name_", lang)]] %||% member[["member_name_en"]]
  })
}

# ---- Conditions --------------------------------------------------------------

# `.data$x` and `.data[["x"]]` as plain `x`.
drop_pronoun <- function(expr) {
  if (!is.call(expr)) {
    return(expr)
  }
  pronoun <- length(expr) == 3 && identical(expr[[2]], quote(.data))
  if (pronoun && identical(expr[[1]], quote(`$`))) {
    return(expr[[3]])
  }
  if (pronoun && identical(expr[[1]], quote(`[[`))) {
    return(as.name(expr[[3]]))
  }
  as.call(purrr::map(as.list(expr), drop_pronoun))
}

# `a & b` as two conditions, so each can go where it can be done.
split_and <- function(expr) {
  if (is.call(expr) && identical(expr[[1]], quote(`(`))) {
    return(split_and(expr[[2]]))
  }
  if (is.call(expr) && identical(expr[[1]], quote(`&`))) {
    return(c(split_and(expr[[2]]), split_and(expr[[3]])))
  }
  list(expr)
}

result_columns <- c(
  "ref_date", "ref_period", "value", "status", "symbol", "vector_id",
  "decimals", "release_time", "transformed_value", "coordinate"
)

# The dimensions a condition names, and whether it also reads other columns. A
# dimension's own name hides a variable of yours, as a column would; a short
# name such as `products` yields to a variable that exists.
read_condition <- function(expr, env, dimensions) {
  names <- all.vars(expr)
  found <- purrr::map_int(names, \(name) {
    if (name %in% result_columns) {
      return(NA_integer_)
    }
    position <- match_dimension(name, dimensions)
    full <- !is.na(position) && spelling(name) %in% spelling(c(
      dimensions[[position]][["dimension_name_en"]],
      dimensions[[position]][["dimension_name_fr"]]
    ))
    variable <- rlang::env_get(env, name, default = NULL, inherit = TRUE)
    if (!full && !is.null(variable) && !is.function(variable)) {
      return(NA_integer_)
    }
    position
  })
  mine <- names[is.na(found)]
  columns <- purrr::keep(mine, \(name) {
    name %in% result_columns || !rlang::env_has(env, name, inherit = TRUE)
  })
  list(
    names = rlang::set_names(found[!is.na(found)], names[!is.na(found)]),
    other_columns = length(columns) > 0
  )
}

# Which members satisfy a condition on one dimension.
matching_members <- function(expr, env, names, dimension, lang) {
  labels <- member_names(dimension, lang)
  mask <- rlang::set_names(rep(list(labels), length(names)), names)

  # A value asked for by `==` or `%in%` that no member has would otherwise drop
  # out of the request without a word.
  exact <- is.call(expr) && length(expr) == 3 &&
    as.character(expr[[1]])[[1]] %in% c("==", "%in%") &&
    is.name(expr[[2]]) && as.character(expr[[2]]) %in% names
  if (exact) {
    asked <- as.character(rlang::eval_tidy(expr[[3]], env = env))
    unknown <- setdiff(asked, labels)
    if (length(unknown) > 0) {
      close <- unlist(purrr::map(unknown, \(value) {
        agrep(value, labels, value = TRUE, ignore.case = TRUE, max.distance = 2)
      }))
      maplestats_abort(paste0(
        "No member of ", dimension[["dimension_name_en"]], " is called ",
        paste0("\"", unknown, "\"", collapse = ", "), ".",
        if (length(close) > 0) {
          paste0(
            " Close: ",
            paste0("\"", utils::head(unique(close), 5), "\"", collapse = ", "),
            "."
          )
        }
      ))
    }
  }
  keep <- rlang::eval_tidy(expr, data = mask, env = env)
  which(rep_len(keep, length(labels)) %in% TRUE)
}

# A year, quarter or month written out as its first or last day.
as_day <- function(period, last) {
  period <- as.character(period)
  if (stringr::str_detect(period, "^\\d{4}$")) {
    return(paste0(period, if (last) "-12-31" else "-01-01"))
  }
  quarter <- stringr::str_match(period, "^(\\d{4})-Q([1-4])$")
  if (!is.na(quarter[[1]])) {
    month <- 3 * as.integer(quarter[[3]]) - if (last) 0 else 2
    return(as_day(sprintf("%s-%02d", quarter[[2]], month), last))
  }
  if (!stringr::str_detect(period, "^\\d{4}-\\d{2}$")) {
    return(period)
  }
  first <- as.Date(paste0(period, "-01"))
  if (!last) {
    return(format(first))
  }
  format(seq(first, by = "month", length.out = 2)[2] - 1)
}

comparisons <- c(">=", ">", "<=", "<", "==", "!=", "%in%")

# `ref_date <op> value`, with a year or month standing for the whole of it.
compare_period <- function(dates, op, value) {
  first <- as.Date(purrr::map_chr(as.character(value), as_day, last = FALSE))
  last <- as.Date(purrr::map_chr(as.character(value), as_day, last = TRUE))
  within <- purrr::map2(first, last, \(a, b) dates >= a & dates <= b) |>
    purrr::reduce(`|`)
  switch(op,
    ">=" = dates >= first,
    ">" = dates > last,
    "<=" = dates <= last,
    "<" = dates < first,
    "==" = ,
    "%in%" = within,
    "!=" = !within
  )
}

# The comparison a condition makes on `ref_date`, or NULL. Written with the
# date on either side.
date_comparison <- function(expr, env) {
  if (!is.call(expr) || length(expr) != 3) {
    return(NULL)
  }
  op <- as.character(expr[[1]])[[1]]
  is_date <- function(x) {
    is.name(x) && as.character(x) %in% c("ref_date", "ref_period")
  }
  if (!op %in% comparisons) {
    return(NULL)
  }
  value <- expr[[3]]
  if (!is_date(expr[[2]])) {
    mirrored <- c(">=" = "<=", ">" = "<", "<=" = ">=", "<" = ">")
    if (!is_date(expr[[3]]) || op == "%in%") {
      return(NULL)
    }
    op <- if (op %in% names(mirrored)) mirrored[[op]] else op
    value <- expr[[2]]
  }
  if (any(result_columns %in% all.vars(value))) {
    return(NULL)
  }
  list(op = op, value = rlang::eval_tidy(value, env = env))
}

# What a query asks of the server and what is left to do here: the members of
# each filtered dimension, a date range, a latest-n, and the local steps.
plan_query <- function(query) {
  dimensions <- if (query$kind == "table") table_dimensions(query) else list()
  chosen <- list()
  needed <- character()
  local <- list()
  start <- NULL
  end <- NULL
  latest <- NULL
  narrowed <- FALSE
  tailed <- FALSE

  # Steps are read in the order written: that order decides what the server may
  # do before a latest-n.
  for (step in query$steps) {
    if (step$type == "tail") {
      if (!tailed && !narrowed) latest <- step$n
      tailed <- TRUE
      local <- c(local, list(step))
      next
    }
    here <- list()
    for (quo in step$conditions) {
      env <- rlang::quo_get_env(quo)
      for (expr in split_and(drop_pronoun(rlang::quo_get_expr(quo)))) {
        read <- read_condition(expr, env, dimensions)
        positions <- unique(unname(read$names))

        if (length(positions) == 1 && !read$other_columns) {
          key <- as.character(positions)
          keep <- matching_members(
            expr, env, names(read$names), dimensions[[positions]], query$lang
          )
          before <- chosen[[key]]
          chosen[[key]] <- intersect(before %||% keep, keep)
          if (length(chosen[[key]]) == 0) {
            maplestats_abort(paste0(
              "No member of ", dimensions[[positions]][["dimension_name_en"]],
              " satisfies ", paste(deparse(expr), collapse = " "), "."
            ))
          }
          next
        }

        # A condition across dimensions needs all their members to choose from.
        needed <- c(needed, as.character(positions))
        date <- date_comparison(expr, env)
        if (!is.null(date) && !tailed && date$op %in% comparisons[1:5]) {
          if (date$op %in% c(">=", ">", "==")) {
            start <- max(start, as_day(date$value, date$op == ">"))
          }
          if (date$op %in% c("<=", "<", "==")) {
            end <- min(end, as_day(date$value, date$op != "<"))
          }
        }
        here <- c(here, list(list(expr = expr, env = env, read = read)))
      }
    }
    if (length(here) > 0) {
      narrowed <- TRUE
      local <- c(local, list(list(type = "filter", conditions = here)))
    }
  }
  for (key in setdiff(needed, names(chosen))) {
    chosen[[key]] <- seq_along(dimensions[[as.integer(key)]][["members"]])
  }
  list(
    dimensions = dimensions, chosen = chosen, start = start, end = end,
    latest = latest, local = local
  )
}

# ---- Requests ----------------------------------------------------------------

# The members to send for one dimension: names, or ids where a name repeats.
member_values <- function(dimension, picked, lang) {
  labels <- member_names(dimension, lang)
  ids <- purrr::map_chr(
    dimension[["members"]], \(m) as.character(m[["member_id"]])
  )
  repeated <- labels %in% labels[duplicated(labels)]
  unname(ifelse(repeated, ids, labels)[picked])
}

selected_members <- function(query, plan) {
  purrr::imap(plan$chosen, \(picked, key) {
    member_values(plan$dimensions[[as.integer(key)]], picked, query$lang)
  }) |>
    rlang::set_names(purrr::map_chr(
      names(plan$chosen),
      \(key) plan$dimensions[[as.integer(key)]][["dimension_name_en"]]
    ))
}

# One request: the tool and its arguments. `ids` or `members` say which series.
request <- function(query, members, ids, start, end, latest) {
  tool <- query$tool
  arguments <- query$arguments
  if (query$lang == "fr") {
    arguments$lang <- "fr"
  }
  if (query$kind == "table") {
    # An empty `members` makes the server list the dimensions it needs.
    arguments$members <- json_object(members)
    if (is.null(latest)) {
      arguments$start_period <- start %||% first_day
      arguments$end_period <- end
    } else {
      arguments$latest_n <- latest
    }
  }
  if (query$kind == "series") {
    if (is.null(latest)) {
      arguments$start_date <- start %||% first_day
      arguments$end_date <- end
    } else {
      arguments$recent <- latest
    }
  }
  if (query$kind == "vector") {
    arguments$vector_ids <- I(ids)
    if (is.null(latest)) {
      tool <- "wds_get_data_by_reference_period_range"
      arguments$start_ref_period <- start %||% first_day
      arguments$end_ref_period <- end %||% "2100-12-31"
    } else {
      arguments$latest_n <- latest
    }
  }
  list(tool = tool, arguments = arguments)
}

# One series (or set of Bank series), page by page from the newest until whole
# or until `latest` rows are in hand.
fetch_series <- function(query, members, id, plan) {
  end <- plan$end
  latest <- plan$latest
  pages <- list()

  repeat {
    call <- request(query, members, id, plan$start, end, latest)
    warnings <- list()
    page <- withCallingHandlers(
      rlang::try_fetch(
        get_rows(call$tool, call$arguments, query$client),
        maplestats_error = function(error) {
          table_error(error, query)
        }
      ),
      maplestats_warning = function(warning) {
        warnings <<- c(warnings, list(warning))
        rlang::cnd_muffle(warning)
      }
    )
    limits <- paste(attr(page, "provenance")[["limits"]], collapse = " ")
    trimmed <- stringr::str_detect(limits, trim_words)
    if (!trimmed) {
      purrr::walk(warnings, rlang::cnd_signal)
    }
    if (length(pages) == 0) {
      first <- page
    }
    pages <- c(pages, list(page))
    rows <- sum(purrr::map_int(pages, nrow))
    if (!trimmed || (!is.null(plan$latest) && rows >= plan$latest)) {
      break
    }

    dates <- page[["ref_period"]] %||% page[["ref_date"]]
    computed <- any(computed_names %in% names(query$arguments))
    if (computed || length(dates) == 0 || length(pages) >= max_pages) {
      maplestats_abort(paste0(
        "This is more than the server sends at once. Narrow the dates, e.g. ",
        "filter(ref_date >= \"2000\")",
        if (query$kind == "table") {
          paste0(
            ", or get the whole table with maple_download(\"",
            query$arguments$product_id, "\")"
          )
        },
        "."
      ))
    }
    end <- format(as.Date(min(dates)) - 1)
    latest <- NULL
  }

  data <- dplyr::bind_rows(rev(pages))
  list(data = data, first = first, paged = length(pages) > 1)
}

table_error <- function(error, query) {
  message <- conditionMessage(error)

  # The server's answer to a date range that holds no period.
  if (stringr::str_detect(message, "latest_n must be 1 or more")) {
    return(tibble::tibble())
  }
  unfiltered <- stringr::str_detect(message, "needs one member")
  if (query$kind == "table" && unfiltered) {
    maplestats_abort(paste0(
      message, "\nIn R, add them with filter(), e.g. ",
      "filter(products == \"All-items\")."
    ))
  }
  rlang::zap()
}

# A table series' member names, one column per dimension, from its coordinate.
dimension_titles <- function(dimensions, lang) {
  titles <- purrr::map_chr(dimensions, \(dimension) {
    dimension[[paste0("dimension_name_", lang)]] %||%
      dimension[["dimension_name_en"]]
  })
  clean_names(titles)
}

add_dimensions <- function(data, page, dimensions, lang) {
  coordinate <- attr(page, "left_out")[["coordinate"]]
  if (is.null(coordinate) || nrow(data) == 0) {
    return(data)
  }
  ids <- stringr::str_split_1(coordinate, "\\.")
  columns <- purrr::imap(dimensions, \(dimension, position) {
    every <- purrr::map_chr(
      dimension[["members"]], \(m) as.character(m[["member_id"]])
    )
    name <- member_names(dimension, lang)[match(ids[[position]], every)]
    rep(name, nrow(data))
  }) |>
    rlang::set_names(dimension_titles(dimensions, lang))

  taken <- names(data) %in% names(columns)
  names(data)[taken] <- paste0(names(data)[taken], "_value")
  dplyr::bind_cols(
    data["ref_date"],
    tibble::as_tibble(columns),
    data[names(data) != "ref_date"]
  )
}

# Every series the plan asks for.
fetch_all <- function(query, plan) {
  combos <- list(list())
  ids <- list(NULL)
  if (query$kind == "table") {
    members <- selected_members(query, plan)
    wanted <- prod(lengths(members))
    if (wanted > max_series) {
      maplestats_abort(paste0(
        "That is ", wanted, " series, more than the ", max_series,
        " a query fetches. Narrow the filter, or get the whole table with ",
        "maple_download(\"", query$arguments$product_id, "\")."
      ))
    }
    if (length(members) > 0) {
      grid <- expand.grid(members, stringsAsFactors = FALSE)
      combos <- purrr::map(
        seq_len(nrow(grid)), \(i) as.list(grid[i, , drop = FALSE])
      )
    }
  }
  if (query$kind == "vector") {
    ids <- as.list(as.numeric(query$arguments$vector_ids))
    if (length(ids) > max_series) {
      maplestats_abort(paste0("Ask for at most ", max_series, " series."))
    }
  }
  wanted <- expand.grid(combo = seq_along(combos), id = seq_along(ids))

  fetch_one <- function(combo, id) {
    got <- fetch_series(query, combos[[combo]], ids[[id]], plan)
    data <- got$data
    names(data)[names(data) == "ref_period"] <- "ref_date"
    if (query$kind == "table") {
      data <- add_dimensions(data, got$first, plan$dimensions, query$lang)
    }
    if (nrow(data) > 0) {
      data$.series <- paste(combo, id)
    }
    list(data = data, first = got$first, paged = got$paged)
  }
  rlang::try_fetch(
    purrr::pmap(wanted, fetch_one),
    purrr_error_indexed = function(error) rlang::cnd_signal(error$parent)
  )
}

# One local step, on the rows in hand.
apply_step <- function(data, step) {
  if (nrow(data) == 0) {
    return(data)
  }
  if (step$type == "tail") {
    if ("ref_date" %in% names(data)) {
      data <- data[order(data$ref_date), ]
    }
    if (!".series" %in% names(data)) {
      return(dplyr::slice_tail(data, n = step$n))
    }
    data <- data[order(match(data$.series, unique(data$.series))), ]
    return(dplyr::slice_tail(data, n = step$n, by = ".series"))
  }

  keeps <- purrr::map(step$conditions, \(condition) {
    mask <- as.list(data)
    if ("ref_date" %in% names(data)) {
      mask$ref_date <- as.Date(data$ref_date)
      mask$ref_period <- mask$ref_date
    }

    # The names you used for dimensions read the dimension columns.
    for (name in names(condition$columns)) {
      mask[[name]] <- data[[condition$columns[[name]]]]
    }
    date <- date_comparison(condition$expr, condition$env)
    keep <- if (!is.null(date) && !is.null(mask$ref_date)) {
      compare_period(mask$ref_date, date$op, date$value)
    } else {
      rlang::try_fetch(
        rlang::eval_tidy(condition$expr, data = mask, env = condition$env),
        error = function(error) {
          maplestats_abort(
            paste0(
              "Cannot apply ", paste(deparse(condition$expr), collapse = " "),
              ". The columns are ",
              paste(setdiff(names(data), ".series"), collapse = ", "), "."
            ),
            parent = error
          )
        }
      )
    }
    rep_len(keep, nrow(data)) %in% TRUE
  })
  data[purrr::reduce(keeps, `&`), ]
}

# Tell each local condition which column each dimension name of yours means.
name_columns <- function(local, titles) {
  purrr::map(local, \(step) {
    if (step$type == "filter") {
      step$conditions <- purrr::map(step$conditions, \(condition) {
        names <- condition$read$names
        condition$columns <-
          as.list(rlang::set_names(titles[names], names(names)))
        condition
      })
    }
    step
  })
}

run_query <- function(query) {
  if (query$kind %in% c("cmhc", "alberta", "quebec")) {
    return(run_source(query))
  }
  plan <- plan_query(query)
  if (query$kind == "tool") {
    data <- get_rows(query$tool, query$arguments, query$client)
    for (step in plan$local) {
      data <- apply_step(data, step)
    }
    return(data)
  }

  results <- fetch_all(query, plan)
  data <- dplyr::bind_rows(purrr::map(results, "data"))
  titles <- dimension_titles(plan$dimensions, query$lang)
  for (step in name_columns(plan$local, titles)) {
    data <- apply_step(data, step)
  }
  data <- data[names(data) != ".series"]

  firsts <- purrr::map(results, "first")
  provenance <- attr(firsts[[1]], "provenance")
  if (any(purrr::map_lgl(results, "paged"))) {
    # The note on the first page's cut no longer holds.
    provenance[["limits"]] <- NULL
  }
  attr(data, "citation") <-
    unique(unlist(purrr::map(firsts, attr, "citation")))
  attr(data, "provenance") <- provenance
  attr(data, "query") <- query
  data
}

# The single call maple_code() asks a script for, and the steps it cannot hold.
script_call <- function(query) {
  if (query$kind == "tool") {
    return(list(
      tool = query$tool, arguments = query$arguments,
      local = step_text(query$steps)
    ))
  }
  plan <- plan_query(query)
  exact <- !is.null(plan$latest) && length(plan$local) == 1
  call <- switch(query$kind,
    cmhc = list(tool = query$tool, arguments = cmhc_call(query)$arguments),
    alberta = list(
      tool = query$tool, arguments = alberta_request(query, plan)
    ),
    quebec = list(
      tool = query$tool,
      arguments = list(
        table = query$arguments$table, lang = query$lang, max_rows = 5000
      )
    ),
    request(
      query,
      if (query$kind == "table") selected_members(query, plan),
      as.numeric(query$arguments$vector_ids),
      plan$start, plan$end, plan$latest
    )
  )
  local <- if (exact && query$kind %in% c("table", "series", "vector")) {
    list()
  } else {
    plan$local
  }
  local <- purrr::map(local, \(step) {
    if (step$type == "filter") {
      step$conditions <- purrr::map(
        step$conditions, \(c) rlang::new_quosure(c$expr, c$env)
      )
    }
    step
  })
  text <- step_text(local)
  if (query$kind == "alberta") {
    text <- c(text, "the API returns at most the 2000 latest rows a request")
  }
  c(call, list(local = text))
}
