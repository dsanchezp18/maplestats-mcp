# Run a query: decide what to ask the source for, fetch it (in pages when the
# source trims it), then apply the rest of the steps here.

max_series <- 300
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

# A table's dimensions with every member, in the form of the server's metadata.
table_dimensions <- function(query) {
  cube <- table_metadata(table_id(query$arguments$product_id))
  purrr::map(cube$dimension, \(dimension) {
    list(
      dimension_position_id = dimension$dimensionPositionId,
      dimension_name_en = dimension$dimensionNameEn,
      dimension_name_fr = dimension$dimensionNameFr,
      member_count = length(dimension$member),
      members = purrr::map(dimension$member, \(member) {
        list(
          member_id = member$memberId,
          parent_member_id = member$parentMemberId,
          member_name_en = member$memberNameEn,
          member_name_fr = member$memberNameFr
        )
      })
    )
  })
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

# `.data$x`, `.data[["x"]]` and `.data[[name]]` as plain `x`.
drop_pronoun <- function(expr, env) {
  if (!is.call(expr)) {
    return(expr)
  }
  pronoun <- length(expr) == 3 && identical(expr[[2]], quote(.data))
  if (pronoun && identical(expr[[1]], quote(`$`))) {
    return(expr[[3]])
  }
  if (pronoun && identical(expr[[1]], quote(`[[`))) {
    return(as.name(rlang::eval_bare(expr[[3]], env)))
  }
  as.call(purrr::map(as.list(expr), \(part) drop_pronoun(part, env)))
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

compare_ops <- c("==", "!=", "%in%", "%nin%", "%notin%", "%!in%")
order_ops <- c(">=", ">", "<=", "<")

# The names a condition reads as data: not function names, not `.env$x`.
data_names <- function(expr) {
  if (is.name(expr)) {
    return(as.character(expr))
  }
  if (!is.call(expr)) {
    return(character())
  }
  head <- if (is.name(expr[[1]])) as.character(expr[[1]]) else ""
  if (head %in% c("$", "[[")) {
    if (identical(expr[[2]], quote(.env))) {
      return(character())
    }
    return(data_names(expr[[2]]))
  }
  if (head == "function") {
    return(character())
  }
  unique(unlist(purrr::map(as.list(expr)[-1], data_names))) %||% character()
}

# The variables a condition may use, copied when filter() is called, so that a
# loop or a later assignment does not change the query.
snapshot <- function(quo) {
  env <- rlang::quo_get_env(quo)
  expr <- own_values(rlang::quo_get_expr(quo), env)
  values <- list()
  for (name in data_names(expr)) {
    value <- rlang::env_get(env, name, default = NULL, inherit = TRUE)
    if (!is.null(value) && !is.function(value)) {
      values[[name]] <- value
    }
  }
  rlang::new_quosure(expr, rlang::env(env, !!!values))
}

# `.env$x` and `.env[["x"]]` as the value of your `x`.
own_values <- function(expr, env) {
  if (!is.call(expr)) {
    return(expr)
  }
  pronoun <- length(expr) == 3 && identical(expr[[2]], quote(.env))
  dollar <- list(quote(`$`), quote(`[[`))
  if (pronoun && list(expr[[1]]) %in% dollar) {
    name <- expr[[3]]
    if (identical(expr[[1]], quote(`[[`))) {
      name <- rlang::eval_bare(name, env)
    }
    return(rlang::env_get(env, as.character(name), inherit = TRUE))
  }
  as.call(purrr::map(as.list(expr), \(part) own_values(part, env)))
}

# On the right of a comparison, a variable of yours is your variable, even when
# a dimension or column goes by the same name: write its value into the
# condition. Names on the left are always the data's, and so are `columns`.
resolve <- function(expr, env, columns = result_columns) {
  if (!is.call(expr)) {
    return(expr)
  }
  head <- if (is.name(expr[[1]])) as.character(expr[[1]]) else ""
  if (head %in% c(compare_ops, order_ops) && length(expr) == 3) {
    expr[[2]] <- resolve(expr[[2]], env, columns)
    expr[[3]] <- if (length(data_names(expr[[2]])) > 0) {
      inline(expr[[3]], env, columns)
    } else {
      resolve(expr[[3]], env, columns)
    }
    return(expr)
  }
  as.call(purrr::map(as.list(expr), \(part) resolve(part, env, columns)))
}

inline <- function(expr, env, columns) {
  names <- setdiff(data_names(expr), columns)
  known <- purrr::keep(names, \(name) rlang::env_has(env, name, inherit = TRUE))
  if (length(known) == 0 || length(known) < length(data_names(expr))) {
    return(expr)
  }
  value <- rlang::eval_tidy(expr, env = env)
  if (is.function(value)) expr else value
}

# The dimensions a condition names, and whether it also reads other columns.
read_condition <- function(expr, env, dimensions) {
  names <- data_names(expr)
  found <- purrr::map_int(names, \(name) {
    if (name %in% result_columns) {
      return(NA_integer_)
    }
    match_dimension(name, dimensions)
  })
  mine <- names[is.na(found)]
  columns <- purrr::keep(mine, \(name) {
    name %in% result_columns || !rlang::env_has(env, name, inherit = TRUE) ||
      (name == "date" && is.function(rlang::env_get(env, name, inherit = TRUE)))
  })
  list(
    names = rlang::set_names(found[!is.na(found)], names[!is.na(found)]),
    other_columns = length(columns) > 0
  )
}

provinces <- c(
  "Newfoundland and Labrador", "Prince Edward Island", "Nova Scotia",
  "New Brunswick", "Quebec", "Ontario", "Manitoba", "Saskatchewan", "Alberta",
  "British Columbia", "Terre-Neuve-et-Labrador",
  "\u00cele-du-Prince-\u00c9douard", "Nouvelle-\u00c9cosse",
  "Nouveau-Brunswick", "Qu\u00e9bec", "Colombie-Britannique"
)

# Every value compared with a dimension must be one of its members, wherever
# the comparison sits (`!=`, `!`, `|`). "all" and "provinces" stand for those
# members.
check_compared <- function(expr, env, dimensions, lang) {
  if (!is.call(expr)) {
    return(expr)
  }
  head <- if (is.name(expr[[1]])) as.character(expr[[1]]) else ""
  if (!head %in% compare_ops || length(expr) != 3) {
    return(as.call(purrr::map(
      as.list(expr), \(part) check_compared(part, env, dimensions, lang)
    )))
  }
  sides <- list(expr[[2]], expr[[3]])
  position <- purrr::map_int(sides, \(side) {
    if (is.name(side) && !as.character(side) %in% result_columns) {
      match_dimension(as.character(side), dimensions)
    } else {
      NA_integer_
    }
  })
  at <- which(!is.na(position))
  if (length(at) == 0) {
    expr[[2]] <- check_compared(expr[[2]], env, dimensions, lang)
    expr[[3]] <- check_compared(expr[[3]], env, dimensions, lang)
    return(expr)
  }
  other <- sides[[3 - at[[1]]]]
  plain <- length(read_condition(other, env, dimensions)$names) == 0 &&
    !any(data_names(other) %in% result_columns)
  if (!plain) {
    return(expr)
  }
  dimension <- dimensions[[position[[at[[1]]]]]]
  title <- dimension[["dimension_name_en"]]
  labels <- member_names(dimension, lang)
  asked <- as.character(rlang::eval_tidy(other, env = env))
  if (head %in% c("==", "!=") && length(asked) != 1) {
    maplestats_abort(paste0(
      "Compare ", clean_name(title), " with several values using %in%."
    ))
  }
  special <- asked %in% c("all", "provinces") & !asked %in% labels
  if (!any(special)) {
    check_values(setdiff(asked, labels), labels, title)
    return(expr)
  }
  every <- unlist(purrr::map(asked[special], \(word) {
    if (word == "all") labels else labels[labels %in% provinces]
  }))
  check_values(setdiff(asked[!special], labels), labels, title)
  if (length(every) == 0) {
    maplestats_abort(paste0(title, " has no provinces among its members."))
  }
  member_of <- call("%in%", sides[[at[[1]]]], unique(c(asked[!special], every)))
  if (head %in% c("==", "%in%")) member_of else call("!", member_of)
}

check_values <- function(unknown, labels, what) {
  if (length(unknown) == 0) {
    return(invisible())
  }
  spelled <- unknown[!is.na(unknown) & nzchar(unknown)]
  close <- unlist(purrr::map(spelled, \(value) {
    agrep(value, labels, value = TRUE, ignore.case = TRUE, max.distance = 2)
  }))
  close <- utils::head(unique(close), 5)
  maplestats_abort(paste0(
    "No ", what, " is called ",
    paste0("\"", unknown, "\"", collapse = ", "), ".",
    if (length(close) > 0) {
      paste0(" Close: ", paste0("\"", close, "\"", collapse = ", "), ".")
    }
  ))
}

# Which members satisfy a condition on one dimension.
matching_members <- function(expr, env, names, dimension, lang) {
  labels <- member_names(dimension, lang)
  mask <- rlang::set_names(rep(list(labels), length(names)), names)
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

# What `ref_date` is compared with, as "2024", "2024-03", "2024-Q1" or
# "2024-03-15"; an error for anything else.
period_text <- function(value, op) {
  if (inherits(value, c("Date", "POSIXt"))) {
    value <- format(value, "%Y-%m-%d")
  }
  text <- stringr::str_replace_all(as.character(value), "/", "-")
  if (length(text) == 0 || (length(text) > 1 && op != "%in%")) {
    maplestats_abort(paste0(
      "ref_date ", op, " takes one date, not ", length(text),
      if (length(text) > 1) ": use %in% for several", "."
    ))
  }
  day <- dplyr::case_when(
    stringr::str_detect(text, "^\\d{4}$") ~ paste0(text, "-01-01"),
    stringr::str_detect(text, "^\\d{4}-\\d{2}$") ~ paste0(text, "-01"),
    stringr::str_detect(text, "^\\d{4}-Q[1-4]$") ~ "2000-01-01",
    stringr::str_detect(text, "^\\d{4}-\\d{1,2}-\\d{1,2}$") ~ text
  )
  day <- as.Date(day, format = "%Y-%m-%d")
  if (anyNA(day)) {
    maplestats_abort(paste0(
      "ref_date cannot be compared with ",
      paste0("\"", text[is.na(day)], "\"", collapse = ", "),
      ": write a date as \"2024\", \"2024-03\", \"2024-Q1\" or \"2024-03-15\"."
    ))
  }
  whole <- stringr::str_count(text, "-") == 2
  dplyr::if_else(whole, format(day), text)
}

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
# date on either side; a value that reads one of `columns` is none.
date_comparison <- function(expr, env, columns = result_columns,
                            column = c("ref_date", "ref_period", "date")) {
  if (!is.call(expr) || length(expr) != 3) {
    return(NULL)
  }
  op <- as.character(expr[[1]])[[1]]
  is_date <- function(x) {
    is.name(x) && as.character(x) %in% column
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
  if (any(columns %in% all.vars(value))) {
    return(NULL)
  }
  list(op = op, value = period_text(rlang::eval_tidy(value, env = env), op))
}

# A condition on fetched or downloaded rows with each `ref_date <op> "2024"` in
# it written as a comparison of days, as on a query. Dates, and values read from
# a column, are compared as dplyr does. `days` is the column as dates.
compare_days <- function(expr, env, columns, days = quote(ref_date),
                         column = "ref_date") {
  if (!is.call(expr) || !column %in% columns) {
    return(expr)
  }
  sides <- as.list(expr)[-1]
  named <- purrr::map_lgl(sides, identical, as.name(column))
  if (length(sides) != 2 || sum(named) != 1) {
    for (i in seq_along(expr)) {
      if (is.call(expr[[i]])) {
        expr[[i]] <- compare_days(expr[[i]], env, columns, days, column)
      }
    }
    return(expr)
  }
  other <- sides[[which(!named)]]
  written <- !any(columns %in% all.vars(other)) &&
    as.character(expr[[1]])[[1]] %in% comparisons
  if (!written) {
    return(expr)
  }
  value <- rlang::eval_tidy(other, env = env)
  text_days <- !identical(days, as.name(column))
  if (!text_days && !is.character(value) && !is.numeric(value)) {
    return(expr)
  }
  date <- date_comparison(expr, env, columns, column)
  if (is.null(date)) {
    return(expr)
  }
  first <- as.Date(purrr::map_chr(date$value, as_day, last = FALSE))
  last <- as.Date(purrr::map_chr(date$value, as_day, last = TRUE))
  within <- purrr::map2(first, last, \(a, b) {
    rlang::expr((!!days >= !!a & !!days <= !!b))
  }) |>
    purrr::reduce(\(x, y) rlang::expr((!!x | !!y)))
  switch(date$op,
    ">=" = rlang::expr(!!days >= !!first),
    ">" = rlang::expr(!!days > !!last),
    "<=" = rlang::expr(!!days <= !!last),
    "<" = rlang::expr(!!days < !!first),
    "!=" = call("!", within),
    within
  )
}

# What a query asks of the source and what is left to do here: the members of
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
  # The Bank of Canada's `recent` counts published observations, before they
  # are combined: with `frequency` the periods are cut here.
  combined <- query$kind == "series" && !is.null(query$arguments$frequency)

  # Steps are read in the order written: that order decides what the source may
  # do before a latest-n.
  for (step in query$steps) {
    if (step$type == "tail") {
      if (!tailed && !narrowed && !combined) latest <- step$n
      tailed <- TRUE
      local <- c(local, list(step))
      next
    }
    here <- list()
    for (quo in step$conditions) {
      env <- rlang::quo_get_env(quo)
      for (part in split_and(drop_pronoun(rlang::quo_get_expr(quo), env))) {
        expr <- check_compared(
          resolve(part, env), env, dimensions, query$lang
        )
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
        own_date <- query$kind %in% c("tool", "quebec") ||
          !is.na(match_dimension("date", dimensions))
        date <- date_comparison(
          expr, env,
          column = c("ref_date", "ref_period", if (!own_date) "date")
        )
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
    # An empty `members` gets the list of dimensions needed.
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

# What a reply left out, or NULL when it is whole. A latest-n reply saying it
# returned the latest rows is whole.
trimmed <- function(payload, latest) {
  limits <- paste(payload[["provenance"]][["limits"]], collapse = " ")
  words <- "Trimmed to fit|R\u00e9ponse r\u00e9duite"
  if (is.null(latest)) {
    words <- trim_words
  }
  stringr::str_detect(limits, words)
}

reply_series <- function(payload) {
  listed <- payload[["series"]]
  if (length(listed) > 0) listed else list(payload)
}

too_much <- function(query) {
  maplestats_abort(paste0(
    "This is more than the source sends at once. Narrow the dates, e.g. ",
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

# Every reply needed for the series asked: one request, split by series when
# the source trims it, and paged back by date when one series is too long.
fetch_replies <- function(query, members, ids, plan, end = plan$end,
                          latest = plan$latest, depth = 0) {
  call <- request(query, members, ids, plan$start, end, latest)
  payload <- rlang::try_fetch(
    call_publisher(call$tool, call$arguments),
    maplestats_error = function(error) table_error(error, query)
  )
  if (length(payload[["failed"]]) > 0 || isFALSE(payload[["complete"]])) {
    maplestats_abort(paste0(
      "The source could not return every series: ",
      paste(unlist(payload[["failed"]]), collapse = " ")
    ))
  }
  if (!trimmed(payload, latest)) {
    return(list(payload))
  }
  if (depth >= max_pages) {
    too_much(query)
  }

  # Ask for half the series at a time.
  halves <- function(x) split(x, seq_along(x) > length(x) / 2)
  again <- function(members, ids, query) {
    fetch_replies(query, members, ids, plan, end, latest, depth + 1)
  }
  if (length(ids) > 1) {
    return(unlist(
      purrr::map(halves(ids), \(half) again(members, half, query)), FALSE, FALSE
    ))
  }
  if (length(members) > 0 && max(lengths(members)) > 1) {
    widest <- which.max(lengths(members))
    return(unlist(purrr::map(halves(members[[widest]]), \(half) {
      members[[widest]] <- half
      again(members, ids, query)
    }), FALSE, FALSE))
  }
  names <- query$arguments$series_names
  if (length(names) > 1) {
    return(unlist(purrr::map(halves(unclass(names)), \(half) {
      query$arguments$series_names <- I(half)
      again(members, ids, query)
    }), FALSE, FALSE))
  }

  # One series: the newest part is in hand, ask for what comes before it.
  points <- unlist(
    purrr::map(reply_series(payload), "observations"),
    recursive = FALSE
  ) %||% payload[["observations"]]
  dates <- purrr::map_chr(points, \(p) p[["ref_period"]] %||% p[["ref_date"]])
  computed <- any(computed_names %in% names(query$arguments))
  if (computed || length(dates) == 0) {
    too_much(query)
  }
  if (!is.null(latest)) {
    latest <- latest - length(dates)
    if (latest <= 0) {
      return(list(payload))
    }
  }
  before <- format(as.Date(min(dates)) - 1)
  older <- fetch_replies(
    query, members, ids, plan, before, NULL, depth + 1
  )
  if (!is.null(latest)) {
    older <- purrr::map(older, \(reply) {
      reply$observations <- utils::tail(reply$observations, latest)
      reply
    })
  }
  c(older, list(payload))
}

table_error <- function(error, query) {
  message <- conditionMessage(error)

  missing <- stringr::str_detect(message, "needs one member named for")
  if (query$kind == "table" && missing) {
    missing_members(message, query)
  }
  rlang::zap()
}

# The list of dimensions without a member, as a call to paste.
missing_members <- function(message, query) {
  listed <- message |>
    stringr::str_remove("^[\\s\\S]*needs one member named for: ") |>
    stringr::str_remove("\\. Fix: [\\s\\S]*$") |>
    stringr::str_split_1(" \\| ")
  names <- clean_names(stringr::str_remove(listed, ":[\\s\\S]*$"))
  members <- purrr::map(listed, \(part) {
    stringr::str_match_all(part, "\"([^\"]+)\"")[[1]][, 2]
  })
  given <- purrr::map(
    purrr::keep(query$steps, \(step) step$type == "filter"),
    \(step) purrr::map_chr(step$conditions, rlang::as_label)
  )
  conditions <- c(
    unlist(given),
    paste0(names, " == \"", purrr::map_chr(members, 1), "\"")
  )
  table <- query$arguments$product_id
  maplestats_abort(paste0(
    "This table needs a member for: ", paste(names, collapse = ", "), ".\n",
    "  maple_table(\"", table, "\") |>\n    filter(",
    paste(conditions, collapse = ", "), ")\n",
    paste(purrr::map2_chr(names, members, \(name, values) {
      paste0(
        "  ", name, ": ",
        paste0("\"", utils::head(values, 4), "\"", collapse = ", "),
        if (length(values) > 4) ", ..."
      )
    }), collapse = "\n"),
    "\nmaple_members(\"", table, "\") lists every member."
  ))
}

# ---- Rows --------------------------------------------------------------------

cell <- function(points, name, type) {
  empty <- type(NA)
  purrr::map_vec(points, \(p) type(p[[name]] %||% empty), .ptype = empty)
}

# The quality flag of each value. One withheld for confidentiality (x) has the
# status "normal": the reason is its security level.
point_status <- function(points) {
  status <- cell(points, "status", as.character)
  plain <- is.na(status) |
    tolower(status) %in% c("", "normal", "normale", "none", "aucun")
  withheld <- cell(points, "security_level_code", as.integer) %in% 1:9
  reason <- cell(points, "security_level", as.character)
  dplyr::if_else(
    plain & withheld, dplyr::coalesce(reason, "suppressed"), status
  )
}

# StatCan series: period, one column per dimension, value, a few codes.
statcan_rows <- function(payload, query) {
  computed <- query$arguments
  combined <- !is.null(computed$frequency)
  changed <- !is.null(computed$transform) || !is.null(computed$window) ||
    !is.null(computed$index_base)

  purrr::map(reply_series(payload), \(series) {
    context <- series[["context"]]
    points <- series[["observations"]]
    derived <- series[["transformed"]][["points"]]
    if (combined) {
      points <- purrr::map(derived, \(d) {
        list(ref_period = d[["ref_date"]], value = d[["level"]])
      })
    }
    if (length(points) == 0) {
      return(NULL)
    }
    periods <- cell(points, "ref_period", as.character)
    rows <- tibble::tibble(ref_date = as.Date(periods))
    if (query$kind == "table") {
      for (member in context[["members"]]) {
        column <- clean_name(member[["dimension"]])
        if (column %in% c("ref_date", "value", "unit", "status")) {
          column <- paste0(column, "_dimension")
        }
        rows[[column]] <- member[["member"]]
      }
    }
    rows$value <- cell(points, "value", as.numeric)
    if (changed) {
      at <- match(format(rows$ref_date), purrr::map_chr(derived, "ref_date"))
      rows$transformed_value <- cell(derived, "value", as.numeric)[at]
    }
    rows$unit <- context[["unit"]] %||% NA_character_
    rows$scale <- context[["scale"]] %||% NA_character_
    rows$status <- point_status(points)
    rows$symbol <- cell(points, "symbol", as.character)
    rows$vector_id <- series[["vector_id"]] %||% NA_integer_
    if (query$kind == "vector") {
      rows$series_title <- context[["series_title"]] %||% NA_character_
    }

    # Census tables (98-10) have no vectors: each series is numbered 0.
    id <- series[["vector_id"]] %||% 0
    if (id == 0) {
      id <- series[["coordinate"]] %||% id
    }
    rows$.series <- as.character(id)
    rows
  }) |>
    dplyr::bind_rows()
}

# Bank of Canada series, long: one row per series and date.
boc_rows <- function(payload, query) {
  combined <- !is.null(query$arguments$frequency)
  observations <- payload[["observations"]]
  purrr::imap(payload[["series"]], \(about, name) {
    derived <- payload[["transformed"]][[name]][["points"]]
    if (combined) {
      rows <- tibble::tibble(
        ref_date = as.Date(cell(derived, "ref_date", as.character)),
        series = name,
        value = cell(derived, "level", as.numeric)
      )
    } else {
      has <- purrr::keep(observations, \(o) {
        name %in% c(names(o[["values"]]), names(o[["non_numeric"]]))
      })
      rows <- tibble::tibble(
        ref_date = as.Date(cell(has, "ref_date", as.character)),
        series = rep(name, length(has)),
        value = purrr::map_dbl(
          has, \(o) as.numeric(o[["values"]][[name]] %||% NA)
        )
      )
      text <- purrr::map_chr(
        has, \(o) as.character(o[["non_numeric"]][[name]] %||% NA)
      )
      if (!all(is.na(text))) {
        rows$non_numeric <- text
      }
    }
    if (length(query$arguments$transform) > 0) {
      at <- match(format(rows$ref_date), purrr::map_chr(derived, "ref_date"))
      rows$transformed_value <- cell(derived, "value", as.numeric)[at]
    }
    rows$label <- about[["label"]] %||% NA_character_
    rows$unit <- about[["unit"]] %||% NA_character_
    rows <- rows[order(rows$ref_date), ]
    rows$.series <- rep(name, nrow(rows))
    rows
  }) |>
    dplyr::bind_rows()
}

# What maple_deflate() needs to know of each series and the rows do not say.
about_series <- function(payload, query) {
  combined <- query$arguments$frequency
  months <- if (!is.null(combined)) 12 / frequency_ppy[[combined]]
  if (query$kind == "series") {
    return(purrr::imap(payload[["series"]], \(about, name) {
      word <- tolower(about[["dateFormat"]] %||% "")
      tibble::tibble(
        id = name,
        unit = about[["unit"]] %||% NA_character_,
        members = paste(c(about[["label"]], about[["description"]]),
          collapse = "; "
        ),
        title = "",
        months = months %||% unname(12 / valet_ppy[word]),
        two_ends = FALSE
      )
    }) |>
      dplyr::bind_rows())
  }
  purrr::map(reply_series(payload), \(series) {
    context <- series[["context"]]
    members <- context[["series_title"]] %||% purrr::map_chr(
      context[["members"]], \(member) member[["member"]] %||% ""
    )
    tibble::tibble(
      id = as.character(series[["vector_id"]] %||% 0),
      unit = context[["unit"]] %||% NA_character_,
      members = paste(members, collapse = "; "),
      title = context[["table_title"]] %||% "",
      place = context[["geography"]] %||% "",
      months = as.numeric(months %||% context[["months"]] %||% NA),
      two_ends = isTRUE(context[["two_ends"]])
    )
  }) |>
    dplyr::bind_rows()
}

# StatCan tables and vectors, and Bank of Canada series.
fetch_all <- function(query, plan) {
  members <- list()
  ids <- NULL
  wanted <- length(query$arguments$series_names)
  if (query$kind == "table") {
    members <- selected_members(query, plan)
    wanted <- prod(lengths(members))
  }
  if (query$kind == "vector") {
    ids <- as.numeric(query$arguments$vector_ids)
    wanted <- length(ids)
  }
  if (wanted > max_series) {
    maplestats_abort(paste0(
      "That is ", wanted, " series, more than the ", max_series,
      " a query fetches. Narrow the filter",
      if (query$kind == "table") {
        paste0(
          ", or get the whole table with maple_download(\"",
          query$arguments$product_id, "\")"
        )
      },
      "."
    ))
  }

  replies <- fetch_replies(query, members, ids, plan)
  rows <- if (query$kind == "series") boc_rows else statcan_rows
  data <- dplyr::bind_rows(purrr::map(replies, \(reply) rows(reply, query)))
  if (nrow(data) == 0) {
    data <- tibble::tibble(
      ref_date = as.Date(character()), value = numeric(),
      .series = character()
    )
  }
  # Pages arrive oldest first within a series; keep the series together.
  series <- match(data$.series, unique(data$.series))
  data <- data[order(series, data$ref_date), ]

  provenance <- if (length(replies) > 0) result_provenance(replies[[1]])
  if (length(replies) > 1) {
    provenance[["limits"]] <- NULL
  }
  list(
    data = data,
    citation = unique(unlist(purrr::map(replies, result_citation))),
    provenance = provenance,
    about = dplyr::distinct(
      dplyr::bind_rows(purrr::map(replies, about_series, query))
    )
  )
}

# Dates as they are; text such as "2026-Q1", "2026-03" or "2026" as its first
# day. Text that is not all periods stays text.
period_days <- function(periods) {
  if (!is.character(periods)) {
    return(as.Date(periods))
  }
  quarter <- stringr::str_match(periods, "^(\\d{4})-Q([1-4])$")
  month <- 3L * as.integer(quarter[, 3]) - 2L
  text <- dplyr::case_when(
    !is.na(month) ~ sprintf("%s-%02d-01", quarter[, 2], month),
    stringr::str_detect(periods, "^\\d{4}$") ~ paste0(periods, "-01-01"),
    stringr::str_detect(periods, "^\\d{4}-\\d{2}$") ~ paste0(periods, "-01"),
    stringr::str_detect(periods, "^\\d{4}-\\d{2}-\\d{2}") ~ periods
  )
  days <- as.Date(text, format = "%Y-%m-%d")
  if (anyNA(days[!is.na(periods)])) periods else days
}

# `date`, the day `ref_date` starts on, right after it. A `date` the result
# already has stays; periods that do not read as days, such as fiscal years,
# get none.
add_date <- function(data) {
  periods <- data[["ref_date"]]
  readable <- is.character(periods) || inherits(periods, "Date")
  if ("date" %in% names(data) || !readable) {
    return(data)
  }
  days <- period_days(periods)
  if (!inherits(days, "Date")) {
    return(data)
  }
  dplyr::mutate(data, date = days, .after = "ref_date")
}

# One local step, on the rows in hand.
apply_step <- function(data, step) {
  data <- add_date(data)
  if (nrow(data) == 0) {
    return(data)
  }
  if (step$type == "tail") {
    series <- length(unique(data[[".series"]]))
    if (series > 1) {
      rlang::inform(
        paste0(
          "slice_tail(n = ", step$n, ") on a query keeps the latest ", step$n,
          " periods of each of the ", series, " series."
        ),
        class = "maplestats_message"
      )
    }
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
      mask$ref_date <- period_days(data$ref_date)
      mask$ref_period <- mask$ref_date
    }

    # The names you used for dimensions read the dimension columns.
    for (name in names(condition$columns)) {
      mask[[name]] <- data[[condition$columns[[name]]]]
    }
    check_series(data, condition)
    date <- date_comparison(
      condition$expr, condition$env,
      column = c(
        "ref_date", "ref_period",
        if (inherits(data[["date"]], "Date")) "date"
      )
    )
    if (!is.null(date) && is.character(mask$ref_date)) {
      maplestats_abort(paste0(
        "`ref_date` is text here that does not read as dates (\"",
        mask$ref_date[[1]], "\"): collect() first, then filter the text."
      ))
    }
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

# A query is fetched once: printing it and then using it asks for it once.
run_query <- function(query) {
  if (is.null(query$cache$data)) {
    data <- add_date(plain_errors(compute_query(query)))

    # For maple_code(). No token and no second copy of the rows in what a user
    # may save with the result.
    kept <- query
    kept$cache <- new.env(parent = emptyenv())
    if (!is.null(kept$client$token)) {
      kept$client <- maple_client(
        url = query$client$url, timeout = query$client$timeout
      )
      kept$client$token <- NULL
    }

    # A plain list: str() of the rows must not run the query again.
    attr(data, "query") <- unclass(kept)
    class(data) <- union("maplestats_tbl", class(data))
    query$cache$data <- data
    query$cache$error <- NULL
  }
  query$cache$data
}

# The rows, for printing and for `$`, `[` and nrow(): a query that failed is not
# sent again until collect().
query_rows <- function(query) {
  cache <- .subset2(query, "cache")
  if (!is.null(cache$error)) {
    rlang::cnd_signal(cache$error)
  }
  rlang::try_fetch(
    run_query(query),
    maplestats_error = \(error) {
      cache$error <- error
      rlang::zap()
    }
  )
}

compute_query <- function(query) {
  if (query$kind %in% c("cmhc", "alberta", "quebec")) {
    return(run_source(query))
  }
  if (query$kind %in% federal_kinds) {
    return(run_federal(query))
  }
  plan <- plan_query(query)
  if (query$kind == "tool") {
    data <- as_dates(get_rows(query$tool, query$arguments, query$client))
    for (step in plan$local) {
      data <- apply_step(data, step)
    }
    return(data)
  }

  got <- fetch_all(query, plan)
  data <- got$data
  for (step in name_columns(plan$local, plan$dimensions, data)) {
    data <- apply_step(data, step)
  }
  dimensions <- dimension_columns(plan$dimensions, data, got$data, query)
  data <- data[names(data) != ".series"]
  attr(data, "citation") <- got$citation
  attr(data, "provenance") <- got$provenance
  attr(data, "dimensions") <- dimensions
  attr(data, "about") <- got$about
  data
}

# `ref_period` or `ref_date` as a Date column called ref_date.
as_dates <- function(data) {
  names(data)[names(data) == "ref_period"] <- "ref_date"
  dates <- "^\\d{4}-\\d{2}-\\d{2}"
  text <- data[["ref_date"]]
  readable <- all(stringr::str_detect(text, dates), na.rm = TRUE)
  if (is.character(text) && readable) {
    data$ref_date <- as.Date(stringr::str_sub(data$ref_date, 1, 10))
  }
  data
}

# A table's dimension columns, in the table's order.
dimension_columns <- function(dimensions, data, all, query) {
  if (query$kind != "table") {
    return(NULL)
  }
  after <- match("value", names(all))
  setdiff(names(all)[seq_len(max(after - 1, 0))], "ref_date")
}

# A Bank series that is filtered by name must be one of those fetched.
check_series <- function(data, condition) {
  expr <- condition$expr
  named <- is.call(expr) && length(expr) == 3 &&
    identical(expr[[2]], quote(series)) &&
    as.character(expr[[1]])[[1]] %in% compare_ops
  if (named && "series" %in% names(data)) {
    asked <- as.character(rlang::eval_tidy(expr[[3]], env = condition$env))
    check_values(setdiff(asked, data$series), unique(data$series), "series")
  }
}

# Tell each local condition which column each dimension name of yours means.
name_columns <- function(local, dimensions, data) {
  purrr::map(local, \(step) {
    if (step$type == "filter") {
      step$conditions <- purrr::map(step$conditions, \(condition) {
        names <- condition$read$names
        columns <- purrr::map_chr(names, \(position) {
          titles <- spelling(c(
            dimensions[[position]][["dimension_name_en"]],
            dimensions[[position]][["dimension_name_fr"]] %||% ""
          ))
          names(data)[spelling(names(data)) %in% titles][[1]]
        })
        condition$columns <- as.list(rlang::set_names(columns, names(names)))
        condition
      })
    }
    step
  })
}

# The single call maple_code() asks a script for, and the steps it cannot hold.
script_call <- function(query) {
  if (query$kind == "tool") {
    return(list(
      tool = query$tool, arguments = query$arguments,
      local = step_text(query$steps)
    ))
  }
  if (query$kind %in% federal_kinds) {
    return(federal_script(query))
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
  text <- step_text(local)
  if (query$kind == "alberta") {
    text <- c(text, "the API returns at most the 2000 latest rows a request")
  }
  c(call, list(local = text))
}
