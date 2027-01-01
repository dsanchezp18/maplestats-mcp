# Turn a tool result into rows, the way the server's reproduce_workbook does.
# A port of rows_and_left_out() in
# src/maplestats_mcp/modules/reproduce/workbook.py; keep the two in step.
# JSON objects arrive as named lists and arrays as unnamed lists
# (jsonlite::fromJSON(simplifyVector = FALSE)).

is_object <- function(x) {
  is.list(x) && !is.null(names(x))
}

# The text a "shared_notes[i]" reference stands for, else the value itself.
swap_note <- function(node, notes) {
  if (is.list(node)) {
    return(purrr::modify(node, swap_note, notes = notes))
  }
  if (!is.character(node) || length(node) != 1) {
    return(node)
  }

  index <- stringr::str_match(node, "^shared_notes\\[(\\d+)\\]$")[, 2]
  index <- as.integer(index) + 1L
  if (is.na(index) || index > length(notes)) node else notes[[index]]
}

# The payload with each "shared_notes[i]" replaced by its text. The server
# states a note, caveat, footnote or licence shared by two or more items of a
# list once, in a top-level `shared_notes` list, and puts "shared_notes[i]" in
# each item (shared/brief.py, share_repeated_notes), in brief and in full
# results alike. The references are replaced wherever they stand as a whole
# value or list item, and `shared_notes` is dropped, so it is not reported as
# left out. A payload without `shared_notes` comes back as it is.
resolve_shared_notes <- function(payload) {
  notes <- if (is_object(payload)) payload[["shared_notes"]] else NULL
  if (!is.list(notes) || length(notes) == 0) {
    return(payload)
  }

  payload[names(payload) != "shared_notes"] |>
    swap_note(notes = unlist(notes))
}

# The ways a row names its period: WDS and the Bank by date, SDMX by period.
row_periods <- function(row) {
  unlist(row[names(row) %in% c("ref_period", "ref_date", "period")])
}

# Whether each computed value has its own published row, among `periods`. A
# quarter's average does not: its date is the quarter's first month.
all_matched <- function(computed, periods) {
  combined <- !is.null(computed[["aggregation"]]) && !identical(
    computed[["periods_per_year"]],
    computed[["source_periods_per_year"]]
  )
  !combined && all(purrr::map_lgl(
    computed[["points"]],
    \(point) is.null(point[["value"]]) || any(row_periods(point) %in% periods)
  ))
}

# One object whose `transformed` values are put on its rows.
with_computed <- function(node) {
  computed <- node[["transformed"]]
  rows <- node[["observations"]]
  if (!is_object(computed) || !is_record_list(rows)) {
    return(node)
  }

  # StatCan has one computed series per object, the Bank one per series code.
  one <- "points" %in% names(computed)
  parts <- if (one) list(value = computed) else computed
  if (!all(purrr::map_lgl(parts, \(part) is_record_list(part[["points"]])))) {
    return(node)
  }
  about <- purrr::imap(parts, \(part, name) {
    prefix <- if (one) "transformed." else paste0("transformed.", name, ".")
    flatten_record(part[names(part) != "points"], prefix)
  }) |>
    unname() |>
    purrr::list_flatten()

  has_series <- function(row, name) one || name %in% names(row[["values"]])
  matched <- purrr::imap_lgl(parts, \(part, name) {
    published <- purrr::keep(rows, has_series, name = name)
    all_matched(part, unlist(purrr::map(published, row_periods)))
  })
  places <- purrr::map(parts, \(part) {
    periods <- purrr::map(part[["points"]], row_periods)
    rlang::set_names(rep(seq_along(periods), lengths(periods)), unlist(periods))
  })
  own_value <- function(row, name) {
    place <- purrr::discard(places[[name]][row_periods(row)], is.na)
    if (length(place) > 0) {
      parts[[name]][["points"]][[place[[1]]]][["value"]]
    }
  }

  node[["observations"]] <- if (all(matched)) {
    purrr::map(rows, \(row) {
      held <- purrr::keep(names(parts), \(name) has_series(row, name))
      values <- purrr::map(held, \(name) own_value(row, name))
      c(row, list(transformed = rlang::set_names(values, held)))
    })
  } else if (one) {
    # Quarters or years made of months: the computed periods are the rows.
    purrr::map(computed[["points"]], \(point) {
      list(
        ref_date = point[["ref_date"]],
        transformed = point[names(point) != "ref_date"]
      )
    })
  } else {
    combined_rows(parts)
  }
  c(node[names(node) != "transformed"], about)
}

# One row per date of the Bank's computed series, with a value per series code.
combined_rows <- function(parts) {
  dated <- purrr::map(parts, \(part) {
    dates <- purrr::map_chr(part[["points"]], "ref_date")
    rlang::set_names(purrr::map(part[["points"]], "value"), dates)
  })
  days <- sort(unique(unlist(purrr::map(dated, names))))
  purrr::map(days, \(day) {
    held <- purrr::keep(dated, \(values) day %in% names(values))
    list(ref_date = day, transformed = purrr::map(held, day))
  })
}

# The payload with the values of `transform` or `frequency` on its rows. The
# server states them apart from the published ones, in `transformed.points`,
# which the row rule would write as text. Each goes on its published row, as
# `transformed.value` (or `transformed.<series code>` for the Bank's series),
# and `value` stays as published. Quarters or years combined from shorter
# periods have no published row: they are the rows then, without a published
# `value`.
with_computed_values <- function(payload) {
  if (!is_object(payload)) {
    return(payload)
  }
  if (is_record_list(payload[["series"]])) {
    payload[["series"]] <- purrr::map(payload[["series"]], with_computed)
  }
  with_computed(payload)
}

is_record_list <- function(x) {
  is.list(x) && is.null(names(x)) && length(x) > 0 &&
    all(purrr::map_lgl(x, is_object))
}

without_provenance <- function(x) {
  x[names(x) != "provenance"]
}

# Fields that describe the result, never its rows: the search does not enter
# them.
not_searched <- c("provenance", "context", "failed")

is_cell_row <- function(row, size) {
  is.list(row) && is.null(names(row)) && length(row) == size
}

# Whether an object holds a query result: its column names once, and each row
# as a list of cells. `rows` may be empty: the query then matched nothing.
is_query_table <- function(node) {
  columns <- node[["columns"]]
  rows <- node[["rows"]]
  is.list(columns) && is.null(names(columns)) && length(columns) > 0 &&
    all(purrr::map_lgl(columns, is.character)) &&
    is.list(rows) && is.null(names(rows)) &&
    all(purrr::map_lgl(rows, is_cell_row, size = length(columns)))
}

# The keys of every object in the payload and up to two levels inside it, the
# outer levels first. The payload itself has no keys.
object_paths <- function(payload) {
  inner_paths <- function(paths) {
    paths |>
      purrr::map(\(path) {
        node <- purrr::pluck(payload, !!!path)
        names(purrr::keep(node[!names(node) %in% not_searched], is_object)) |>
          purrr::map(\(key) c(path, key))
      }) |>
      purrr::list_flatten()
  }

  if (!is_object(payload)) {
    return(list())
  }
  purrr::accumulate(
    1:2,
    \(paths, level) inner_paths(paths),
    .init = list(character())
  ) |>
    purrr::list_flatten()
}

# The keys of the query result with most rows, the first met on a tie. NULL
# when there is none.
query_table_path <- function(payload) {
  found <- object_paths(payload) |>
    purrr::keep(\(path) is_query_table(purrr::pluck(payload, !!!path)))
  if (length(found) == 0) {
    return(NULL)
  }
  sizes <- purrr::map_int(
    found,
    \(path) length(purrr::pluck(payload, !!!path)[["rows"]])
  )
  found[[which.max(sizes)]]
}

# A query result's column names, with a repeated one numbered.
query_columns <- function(payload, path) {
  columns <- purrr::pluck(payload, !!!path)[["columns"]]
  number_repeats(unlist(columns))
}

# The values one level down from every object in the frontier.
next_frontier <- function(frontier) {
  frontier |>
    purrr::keep(is_object) |>
    purrr::map(\(node) unname(node[!names(node) %in% not_searched])) |>
    purrr::list_flatten()
}

# Every list of objects in the payload, three levels deep, the fields in
# `not_searched` aside.
record_lists <- function(payload) {
  levels <- purrr::accumulate(
    1:3,
    \(frontier, level) next_frontier(frontier),
    .init = list(payload)
  )

  levels |>
    purrr::list_flatten() |>
    purrr::keep(is_record_list)
}

scalar_text <- function(value) {
  if (is.null(value)) "" else cell_text(value)
}

# Nested objects become dotted names; lists become text.
flatten_record <- function(record, prefix = "") {
  record <- without_provenance(record)

  record |>
    purrr::imap(\(value, key) {
      name <- paste0(prefix, key)

      # Each JSON type takes a different path; this is not row-level recoding.
      if (is_object(value)) {
        return(flatten_record(value, paste0(name, ".")))
      }
      if (is.list(value)) {
        scalar <- !any(purrr::map_lgl(value, is.list))
        text <- if (scalar) {
          paste(purrr::map_chr(value, scalar_text), collapse = "; ")
        } else {
          # toJSON() rounds to 4 decimals (metres on a map) without digits = NA.
          jsonlite::toJSON(
            value,
            auto_unbox = TRUE, null = "null", digits = NA
          ) |>
            as.character()
        }
        return(rlang::set_names(list(text), name))
      }
      rlang::set_names(list(value %||% NA), name)
    }) |>
    unname() |>
    purrr::list_flatten()
}

holds <- function(node, best) {
  if (identical(node, best)) {
    return(TRUE)
  }
  is_object(node) &&
    any(purrr::map_lgl(without_provenance(node), \(v) holds(v, best)))
}

# The result's fields outside the rows, by dotted name. `failed` (the series
# the source refused, with the reasons) is kept whole; any other list or object
# is named only.
left_out <- function(node, best, prefix = "") {
  if (!is_object(node)) {
    return(list())
  }

  # A query result's names are in its rows.
  if (is_query_table(node)) {
    node <- node[names(node) != "columns"]
  }
  node |>
    without_provenance() |>
    purrr::discard(\(value) identical(value, best)) |>
    purrr::imap(\(value, key) {
      name <- paste0(prefix, key)

      if (key == "failed") {
        return(rlang::set_names(list(value %||% NA), name))
      }

      # Same JSON-type dispatch as flatten_record().
      if (is_object(value) && holds(value, best)) {
        return(left_out(value, best, paste0(name, ".")))
      }
      marker <- if (is_object(value)) {
        "[object]"
      } else if (is.list(value)) {
        "[list]"
      } else {
        value %||% NA
      }
      rlang::set_names(list(marker), name)
    }) |>
    unname() |>
    purrr::list_flatten()
}

unwrap_result <- function(payload) {
  if (!is_object(payload)) {
    return(payload)
  }
  result <- payload[["result"]]
  if (is_plain_list(result)) result else sheet_table(payload)
}

is_plain_list <- function(x) is.list(x) && is.null(names(x))

# A sheet's `header` and rows of cells as a query result. A cell without a
# heading is column_N, and a short row is filled with blanks.
sheet_table <- function(payload) {
  cells <- payload[["cells"]]

  # A static ISQ table: its lines are `cells`, and none of them is the heading.
  in_cells <- identical(payload[["rows"]], list()) &&
    is_plain_list(cells) && length(cells) > 0 &&
    all(purrr::map_lgl(cells, is_plain_list))
  if (in_cells) {
    payload <- payload[!names(payload) %in% c("cells", "columns", "rows")]
    payload <- c(payload, list(rows = cells, header = list(NULL)))
  }
  rows <- payload[["rows"]]
  above <- payload[["header_rows"]]
  last_above <- if (is_plain_list(above) && length(above) > 0) {
    above[[length(above)]]
  }
  header <- payload[["header"]] %||% last_above
  is_sheet <- is_plain_list(header) && length(header) > 0 &&
    is.null(payload[["columns"]]) && is_plain_list(rows) &&
    all(purrr::map_lgl(rows, is_plain_list))
  if (!is_sheet) {
    return(payload)
  }
  width <- max(lengths(c(list(header), rows)))
  columns <- purrr::imap(header[seq_len(width)], \(name, i) {
    if (is.null(name) || identical(name, "")) {
      paste0("column_", i)
    } else {
      as.character(name)
    }
  })
  sheet <- payload[!names(payload) %in% c("header", "header_rows")]
  sheet[["columns"]] <- columns
  sheet[["rows"]] <- purrr::map(rows, \(row) row[seq_len(width)])
  sheet
}

# The names tools give the list that is the data, whatever describes it beside
# it (its columns, flags, files or series), best first.
table_names <- c(
  "rows", "records", "observations", "ranked", "awards", "projects",
  "occurrences", "candidates", "groups", "averages"
)

# The list the result names as its data, else its longest list of objects, or
# NULL. Until 2026-12-25 a short result lost to the longer list that describes
# it. A named list that is empty means that nothing was found.
main_list <- function(payload, lists) {
  named <- if (is_object(payload)) payload else list()
  filled <- purrr::keep(table_names, \(name) is_record_list(named[[name]]))
  if (length(filled) > 0) {
    return(named[[filled[[1]]]])
  }
  by_series <- is_record_list(named[["series"]])
  empty <- purrr::keep(
    c("rows", "records", if (!by_series) "observations"),
    \(name) is.list(named[[name]]) && length(named[[name]]) == 0
  )
  if (length(empty) > 0) {
    return(list())
  }
  if (length(lists) == 0) {
    return(NULL)
  }
  lists[[which.max(purrr::map_int(lists, length))]]
}

# Inner lists that are the data of their parent: a repeated parent is wanted.
data_lists <- c("observations", "values", "points", "data", "rows", "series")

# The warning that a figure of the outer objects is on several rows, or NULL. An
# award listed once per co-applicant has its amount on each of those rows.
repeated_text <- function(payload) {
  payload <- unwrap_result(payload)
  is_query <- !is.null(query_table_path(payload))
  lists <- if (is_query) list() else record_lists(payload)
  best <- if (!is_query) main_list(payload, lists)
  if (length(best) == 0) {
    return(NULL)
  }
  keys <- best |>
    purrr::map(\(row) names(row)[purrr::map_lgl(row, is_record_list)]) |>
    unlist() |>
    unique()
  if (length(keys) == 0) {
    return(NULL)
  }
  inner_size <- function(row, key) {
    if (is_record_list(row[[key]])) length(row[[key]]) else 0L
  }
  sizes <- purrr::map_int(
    keys,
    \(key) sum(purrr::map_int(best, inner_size, key = key))
  )
  key <- keys[[which.max(sizes)]]
  figures <- best |>
    purrr::keep(\(row) inner_size(row, key) > 1) |>
    purrr::map(\(row) names(row)[purrr::map_lgl(row, is.numeric)]) |>
    unlist() |>
    unique()
  if (key %in% data_lists || length(figures) == 0) {
    return(NULL)
  }
  paste0(
    "Each of the ", length(best), " items has one row per entry of its `", key,
    "`, so its own figures (", paste(utils::head(figures, 3), collapse = ", "),
    ") repeat: keep one row per item before a sum."
  )
}

# The table a result holds and what it leaves out. A query result (`columns`
# with `rows` as lists of cells) is the table when there is one, else the
# result's `rows`, else its largest list of objects. When each object holds its
# own list of objects (a series and its observations), every inner object is one
# row carrying the outer fields; an outer object without any keeps one row. A
# result whose only filled list is `failed` has no rows.
rows_and_left_out <- function(payload) {
  payload <- unwrap_result(payload)
  path <- query_table_path(payload)
  main <- if (is.null(path)) main_list(payload, record_lists(payload)) else NULL
  failed <- if (is_object(payload)) payload[["failed"]] else NULL

  if (!is.null(path)) {
    # A query result is the data, however long the lists beside it, and even
    # empty. The mark tells its rows from an equal list elsewhere.
    at <- as.list(c(path, "rows"))
    source <- structure(purrr::pluck(payload, !!!at), is_table = TRUE)
    payload <- purrr::assign_in(payload, at, source)
    best <- purrr::map(
      purrr::pluck(payload, !!!at),
      rlang::set_names,
      nm = query_columns(payload, path)
    )
  } else if (!is.null(main)) {
    best <- main
    source <- if (length(best) > 0) best else structure(list(), is_table = TRUE)
  } else if (is_record_list(failed)) {
    # The source refused every series: there is no row, and `failed` says why.
    no_rows <- structure(list(), is_table = TRUE)
    return(list(rows = list(), left_out = left_out(payload, no_rows)))
  } else {
    # A result with no list of objects is one row, or none.
    single <- if (is_object(payload)) without_provenance(payload) else list()
    rows <- if (length(single) > 0) list(flatten_record(single)) else list()
    return(list(rows = rows, left_out = list()))
  }
  left <- left_out(payload, source)

  # Any object may hold the inner list: the first series can be the empty one.
  child_keys <- best |>
    purrr::map(\(row) names(row)[purrr::map_lgl(row, is_record_list)]) |>
    unlist() |>
    unique()

  # Rows without inner lists of objects are flattened as they are.
  if (length(child_keys) == 0) {
    return(list(rows = purrr::map(best, flatten_record), left_out = left))
  }

  children <- function(row, key) {
    if (is_record_list(row[[key]])) row[[key]] else list()
  }
  child_sizes <- purrr::map_int(
    child_keys,
    \(key) sum(purrr::map_int(best, \(row) length(children(row, key))))
  )
  key <- child_keys[[which.max(child_sizes)]]

  outers <- purrr::map(
    best,
    \(parent) flatten_record(parent[names(parent) != key])
  )
  taken <- unique(unlist(purrr::map(outers, names)))

  rows <- purrr::map2(best, outers, \(parent, outer) {
    inner <- children(parent, key)

    # An object with no inner rows keeps one row, so the series stays visible.
    if (length(inner) == 0) {
      return(list(outer))
    }
    # An inner field with an outer field's name is told apart by its list.
    purrr::map(inner, \(child) {
      fields <- flatten_record(child)
      shared <- names(fields) %in% taken
      names(fields)[shared] <- paste0(key, ".", names(fields)[shared])
      c(outer, fields)
    })
  }) |>
    purrr::list_flatten()

  list(rows = rows, left_out = left)
}

# snake_case, ASCII only, as janitor::clean_names() does.
clean_name <- function(name) {
  # NFKD splits accents and subscripts from their letters and digits (CO2),
  # then what is still not ASCII is dropped, as the Python client does.
  plain <- name |>
    stringi::stri_trans_nfkd() |>
    stringr::str_replace_all("[^\\x01-\\x7F]", "")

  cleaned <- plain |>
    stringr::str_replace_all("([a-z0-9])([A-Z])", "\\1_\\2") |>
    stringr::str_to_lower() |>
    stringr::str_replace_all("[^0-9a-z]+", "_") |>
    stringr::str_replace_all("^_+|_+$", "")

  replace(cleaned, is.na(cleaned) | cleaned == "", "x")
}

# The names, with a repeated one given the first free number from 2.
number_repeats <- function(names) {
  purrr::reduce(names, \(taken, name) {
    numbered <- paste0(name, "_", seq_len(length(taken) + 1) + 1)
    c(taken, setdiff(c(name, numbered), taken)[[1]])
  }, .init = character())
}

# clean_name() for each, with names that clean alike numbered from 2
# (a, a_2, a_3), as janitor does.
clean_names <- function(names) {
  number_repeats(clean_name(names))
}

# A number as the JSON text wrote it, not as 1e+05; TRUE as True, as the
# Python client writes it.
cell_text <- function(value) {
  if (is.numeric(value) && !is.na(value)) {
    return(format(value, digits = 15, scientific = FALSE))
  }
  if (is.logical(value) && !is.na(value)) {
    return(if (value) "True" else "False")
  }
  as.character(value)
}

# One column's cells as a vector. Text mixed with numbers becomes text, as in
# the Python client.
column_vector <- function(cells) {
  if (any(purrr::map_lgl(cells, is.character))) {
    return(purrr::map_chr(cells, cell_text))
  }
  purrr::list_simplify(cells, strict = FALSE)
}

# The rows' field names in first-seen order; a query without rows still has
# them.
column_names <- function(payload, rows) {
  payload <- unwrap_result(payload)
  path <- if (length(rows) == 0) query_table_path(payload) else NULL
  if (!is.null(path)) {
    return(query_columns(payload, path))
  }
  unique(unlist(purrr::map(rows, names)))
}

# A list of flat records as a tibble, one column per name.
rows_to_tibble <- function(rows, columns = column_names(NULL, rows)) {
  if (length(columns) == 0) {
    return(tibble::tibble())
  }
  if (length(rows) == 0) {
    empty <- purrr::map(columns, \(column) logical())
    return(tibble::as_tibble(rlang::set_names(empty, clean_names(columns))))
  }

  values <- columns |>
    purrr::map(\(column) {
      purrr::map(rows, \(row) row[[column]] %||% NA) |>
        column_vector()
    }) |>
    rlang::set_names(clean_names(columns))

  tibble::as_tibble(values)
}

# The result's provenance, or its first item's for a list result.
result_provenance <- function(payload) {
  payload <- unwrap_result(payload)
  if (is_record_list(payload)) {
    payload <- payload[[1]]
  }
  found <- if (is_object(payload)) payload[["provenance"]] else NULL
  if (is_object(found)) found else list()
}

# The fields that say rows were cut, as the server's result models name them.
# A flag decides alone; without one, the count of matches is compared with the
# rows returned.
cut_flags <- c(
  "truncated", "has_more", "more_groups", "more_hits",
  "exceeded_transfer_limit"
)
matched_counts <- c(
  "matching_rows", "total_matched", "total_matches", "total_matching",
  "rows_matched", "records_matched", "number_matched", "matched_count",
  "reports_matched", "total_count", "total_rows"
)
returned_counts <- c(
  "returned_count", "returned", "rows_returned", "records_returned",
  "number_returned"
)

# The server's words for rows it left out, in either language. A result trimmed
# to the response budget says so only in `provenance.limits`, with no flag.
cut_words <- paste0(
  "(?i)Trimmed to fit|Returned the most recent|cut at|",
  "R\u00e9ponse r\u00e9duite|Seules les"
)

# FALSE when the server stopped before the end of the source, or a period asked
# for is not published: what is missing is not in its counts.
complete_flags <- c("complete", "scan_complete")

# How the result says that rows were cut, or NULL when it does not.
cut_text <- function(payload) {
  flags <- payload[intersect(cut_flags, names(payload))] |>
    purrr::keep(is.logical)
  if (length(flags) > 0) {
    cut <- names(purrr::keep(flags, isTRUE))
    return(if (length(cut) > 0) {
      paste0("The server cut the result (", cut[[1]], " is true).")
    })
  }

  matched <- payload[intersect(matched_counts, names(payload))] |>
    purrr::keep(is.numeric)
  returned <- payload[intersect(returned_counts, names(payload))] |>
    purrr::keep(is.numeric)
  if (length(returned) == 0 && is.list(payload[["rows"]])) {
    returned <- list(length(payload[["rows"]]))
  }
  counted <- length(matched) > 0 && length(returned) > 0
  if (counted && returned[[1]] < matched[[1]]) {
    paste0(
      cell_text(returned[[1]]), " of ", cell_text(matched[[1]]),
      " rows returned."
    )
  }
}

# What the caller must know of a partial result: the series the server could
# not return, with the reasons, and rows it cut. NULL when there is neither.
# `provenance.limits` alone is no reason to warn: it can state a tool's standing
# caps. It is quoted when rows were cut or not read, and when the result has no
# rows (`empty`): it can then say which argument is missing, such as a
# workbook's sheet.
warning_text <- function(payload, empty = FALSE) {
  if (!is_object(payload)) {
    return(NULL)
  }
  failed <- payload[["failed"]]
  refused <- if (is_record_list(failed)) {
    named <- purrr::map_chr(utils::head(failed, 5), \(item) {
      fields <- item[names(item) != "reason"]
      reason <- item[["reason"]] %||% "no reason given"
      which <- paste(names(fields), purrr::map_chr(fields, \(field) {
        paste(purrr::map_chr(unlist(field), cell_text), collapse = ", ")
      }))
      paste0(paste(which, collapse = " "), ": ", reason)
    })
    more <- length(failed) - length(named)
    paste0(
      length(failed), " series not returned (", paste(named, collapse = "; "),
      if (more > 0) paste0("; and ", more, " more"), ")."
    )
  }

  source <- result_provenance(payload)
  flags <- payload[intersect(complete_flags, names(payload))]
  unread <- names(purrr::keep(flags, isFALSE))
  said <- c(
    cut_text(payload),
    if (length(unread) > 0) {
      c(
        paste0(
          "The result does not cover all that was asked for (", unread[[1]],
          " is false)."
        ),
        if (length(source[["coverage"]]) > 0) {
          paste("Coverage:", source[["coverage"]])
        }
      )
    }
  )
  has_limits <- length(source[["limits"]]) > 0
  trimmed <- has_limits &&
    any(stringr::str_detect(source[["limits"]], cut_words))
  if (trimmed && length(said) == 0) {
    said <- "The server left out part of the result."
  }
  if (empty && has_limits && length(c(refused, said)) == 0) {
    said <- "No rows returned."
  }
  if (has_limits && length(said) > 0) {
    said <- c(said, paste("Limits:", source[["limits"]]))
  }
  parts <- c(refused, said)
  if (length(parts) > 0) paste(parts, collapse = " ") else NULL
}

# Every `citation` string anywhere in the result.
find_citations <- function(node) {
  if (!is.list(node)) {
    return(character())
  }
  own <- if (is_object(node) && is.character(node[["citation"]])) {
    node[["citation"]]
  } else {
    character()
  }
  c(own, unlist(purrr::map(unname(node), find_citations)))
}

# Each distinct citation in the result, else one built from provenance.
result_citation <- function(payload) {
  found <- unique(find_citations(payload))
  if (length(found) > 0) {
    return(found)
  }

  source <- result_provenance(payload)
  if (length(source) == 0) {
    return(character())
  }
  parts <- c(
    paste0("Source: ", source[["source"]] %||% "unknown", "."),
    source[["url"]],
    if (!is.null(source[["queried_at"]])) {
      paste0("(queried ", source[["queried_at"]], ")")
    }
  )
  paste(parts, collapse = " ")
}
