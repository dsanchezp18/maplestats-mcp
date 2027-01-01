# Changes, growth rates, indexes, moving averages and aggregation of a published
# series. A port of src/maplestats_mcp/shared/transform.py and of
# modules/statcan/wds/transforms.py; keep them in step. A missing level gives a
# missing result, and lags are found by date, never by row.

frequency_ppy <- c(monthly = 12, quarterly = 4, annual = 1)

# A percent change of a percentage or rate becomes one in percentage points.
points_instead <- c(
  pct_change = "diff", yoy_pct_change = "yoy_diff",
  annualized_pct_change = "diff"
)
smoothable <- c(
  "diff", "pct_change", "yoy_diff", "yoy_pct_change", "annualized_pct_change"
)
max_window <- 120

# The computation a query's arguments ask for.
transform_request <- function(arguments) {
  request <- list(
    transform = arguments$transform %||% "level",
    frequency = arguments$frequency,
    aggregation = arguments$aggregation %||% "average",
    window = arguments$window,
    index_base = arguments$index_base
  )
  request$active <- request$transform != "level" ||
    length(purrr::compact(request[computed_names[-1]])) > 0
  check_window(request$transform, request$window)
  request
}

check_window <- function(transform, window) {
  in_range <- !is.null(window) && window >= 2 && window <= max_window
  if (transform == "moving_average" && !in_range) {
    maplestats_abort(paste0(
      "transform = \"moving_average\" needs `window`, the number of periods ",
      "averaged, from 2 to ", max_window, "."
    ))
  }
  if (is.null(window) || transform == "moving_average") {
    return(invisible())
  }
  if (!transform %in% smoothable) {
    maplestats_abort(paste0(
      "`window` applies to transform = \"moving_average\" or to a change (",
      paste(smoothable, collapse = ", "), ")."
    ))
  }
  if (!in_range) {
    maplestats_abort(paste0("`window` must be from 2 to ", max_window, "."))
  }
}

# ---- Periods -----------------------------------------------------------------

# Months since year 0, to count and shift in.
month_index <- function(day) {
  parts <- as.POSIXlt(day)
  (parts$year + 1900) * 12 + parts$mon
}

month_start <- function(index) {
  text <- sprintf("%04d-%02d-01", index %/% 12, index %% 12 + 1)
  as.Date(text)
}

shift_months <- function(day, months) {
  month_start(month_index(day) + months)
}

# A date's period counted from year 0, and a period's first and last day.
period_key <- function(day, ppy) {
  month_index(day) %/% (12 / ppy)
}

first_of_period <- function(day, ppy) {
  month_start(period_key(day, ppy) * 12 / ppy)
}

last_of_period <- function(start, ppy) {
  shift_months(start, 12 / ppy) - 1
}

# First day and periods a year of "2026", "2026-07", "2026-Q3", "2026-S2",
# "2026-W12" or "2026-07-15"; NULL for anything else.
parse_period <- function(text) {
  text <- stringr::str_trim(as.character(text))
  part <- stringr::str_match(
    text, "^(\\d{4})(?:-(?:(\\d{2})(?:-(\\d{2}))?|([QSW])(\\d{1,2})))?$"
  )
  year <- part[[2]]
  number <- as.integer(part[[6]])
  kind <- if (is.na(part[[1]])) {
    "none"
  } else if (!is.na(part[[4]])) {
    "day"
  } else if (!is.na(part[[3]])) {
    "month"
  } else {
    dplyr::coalesce(part[[5]], "year")
  }

  # The Monday of ISO week 1 is that of the week holding 4 January.
  january_4 <- as.Date(paste0(year, "-01-04"), optional = TRUE)
  monday <- january_4 - (as.POSIXlt(january_4)$wday + 6) %% 7
  first <- switch(kind,
    day = text,
    month = paste0(text, "-01"),
    year = paste0(year, "-01-01"),
    Q = if (number %in% 1:4) sprintf("%s-%02d-01", year, 3 * number - 2),
    S = if (number %in% 1:2) sprintf("%s-%02d-01", year, 6 * number - 5),
    W = if (number %in% 1:53) format(monday + 7 * (number - 1))
  )
  start <- as.Date(first %||% NA_character_, optional = TRUE)
  if (is.na(start)) {
    return(NULL)
  }
  ppy <- switch(kind,
    month = 12,
    Q = 4,
    S = 2,
    year = 1
  )
  list(start = start, ppy = ppy)
}

# The middle gap between dates, in days; NULL with fewer than two.
usual_gap <- function(days) {
  gaps <- sort(as.numeric(diff(days)))
  if (length(gaps) > 0) gaps[[length(gaps) %/% 2 + 1]]
}

# Periods a year from the spacing of the dates; NULL for daily or weekly data.
infer_ppy <- function(days) {
  gap <- usual_gap(sort(unique(days)))
  if (is.null(gap)) {
    return(NULL)
  }
  ppy <- dplyr::case_when(
    gap >= 27 & gap <= 32 ~ 12,
    gap >= 58 & gap <= 63 ~ 6,
    gap >= 88 & gap <= 93 ~ 4,
    gap >= 180 & gap <= 185 ~ 2,
    gap >= 364 & gap <= 367 ~ 1
  )
  if (!is.na(ppy)) ppy
}

ppy_name <- function(ppy) {
  names <- c(
    `12` = "monthly", `6` = "bimonthly", `4` = "quarterly",
    `2` = "semi-annual", `1` = "annual"
  )
  if (is.null(ppy)) "daily, weekly or irregular" else names[[as.character(ppy)]]
}

# ---- History a computation needs ---------------------------------------------

out_ppy <- function(request, source_ppy) {
  if (is.null(request$frequency)) {
    source_ppy
  } else {
    frequency_ppy[[request$frequency]]
  }
}

lag_periods <- function(transform, ppy, window = NULL) {
  smoothing <- if (transform %in% smoothable) (window %||% 1) - 1 else 0
  switch(transform,
    diff = ,
    pct_change = ,
    annualized_pct_change = 1 + smoothing,
    yoy_diff = ,
    yoy_pct_change = (ppy %||% 0) + smoothing,
    moving_average = (window %||% 1) - 1,
    0
  )
}

# Months to read before the first period asked for: the lag, and one output
# period so that the first aggregated period is whole.
extra_months <- function(request, ppy) {
  if (is.null(ppy)) {
    return(if (request$transform != "level") 1 else 0)
  }
  lag <- lag_periods(request$transform, ppy, request$window)
  (lag + !is.null(request$frequency)) * 12 / ppy
}

# Published periods to read so that `latest` computed ones come out.
periods_to_fetch <- function(latest, request, ppys) {
  needed <- purrr::map_dbl(ppys, \(source_ppy) {
    ppy <- out_ppy(request, source_ppy)
    lag <- lag_periods(request$transform, ppy, request$window)
    counted <- latest + lag
    if (!is.null(source_ppy) && !is.null(ppy)) {
      ratio <- source_ppy %/% ppy
      counted <- counted * ratio + ratio - 1
    }
    base <- if (!is.null(request$index_base)) parse_period(request$index_base)
    if (is.null(base)) {
      return(counted)
    }

    # Daily and weekly data have at most a row a day.
    months <- max(0, month_index(Sys.Date()) - month_index(base$start) + 1)
    max(counted, months * (source_ppy %||% 366) %/% 12 + 1)
  })
  max(latest, needed)
}

# The first date to read: `start`, moved back by the lag and to the index base.
start_to_fetch <- function(start, request, ppys) {
  months <- max(0, purrr::map_dbl(ppys, \(source_ppy) {
    extra_months(request, out_ppy(request, source_ppy))
  }))
  earliest <- if (months > 0) shift_months(start, -months) else start
  base <- if (!is.null(request$index_base)) parse_period(request$index_base)
  min(earliest, base$start)
}

# ---- Units -------------------------------------------------------------------

has_words <- function(text, pattern) {
  stringr::str_detect(text %||% "", paste0("(?i)", pattern))
}

# Whether a unit names a percentage or a rate in percent. Counts per head, such
# as crimes per 100,000 people, keep their percent change.
is_rate_unit <- function(unit, title = NULL) {
  unit <- tolower(stringr::str_trim(unit %||% ""))
  per_head <- paste0(
    "\\b(?:per|pour)\\s+(?:10{0,2}[,\\s]?000(?:[,\\s]?000)?|million)\\b"
  )
  vital <- paste0(
    "\\b(?:fertility|birth|death|mortality) rates?\\b|",
    "\\bf[\u00e9e]condit[\u00e9e]\\b|",
    "\\btaux de (?:natalit[\u00e9e]|mortalit[\u00e9e])"
  )
  counted <- has_words(title, per_head) || has_words(title, vital)
  has_words(unit, "percent|pourcent|\\bbasis points?\\b|points de base|^%$") ||
    (unit %in% c("rate", "taux") && !counted)
}

# Refuses a sum of values that do not add up over time: rates, indexes, values
# at annual rates and exchange rates.
check_sum <- function(rate_unit, unit, title) {
  annual <- has_words(
    paste(unit %||% "", title %||% ""),
    "\\bat annual rates?\\b|\\btaux annuels?\\b|\\bsaar\\b"
  )
  index <- if (is.null(unit)) {
    has_words(
      title, "\\b(?:BCPI|IPPB)\\b|\\bprice index\\b|\\bindice des prix\\b"
    )
  } else {
    has_words(unit, "=\\s*100\\b|\\bindex\\b|\\bindice\\b")
  }
  rate <- rate_unit || has_words(unit, "\\b(?:rates?|taux)\\b") || has_words(
    unit,
    paste0(
      "canadian dollars per (?!capita|person|head)|",
      "dollars? per canadian dollar|per unit of foreign currency|",
      "dollars canadiens par (?!habitant|personne|t[\u00eae]te)"
    )
  )
  what <- dplyr::case_when(
    annual ~ "is at annual rates (each value is already a year's worth)",
    index ~ "is an index",
    rate ~ "is a rate or a percentage"
  )
  if (!is.na(what)) {
    maplestats_abort(paste0(
      "aggregation = \"sum\" would give a wrong figure: this series ", what,
      ". Use aggregation = \"average\"."
    ))
  }
}

# ---- Aggregation -------------------------------------------------------------

# How far from a period's edge its first or last observation may be: weekly and
# quarterly data reach less close to it than daily data.
edge_days <- function(days) {
  usual <- usual_gap(days)
  if (is.null(usual)) {
    return(4)
  }
  max(4, if (usual > 27) usual + 1 else usual - 1)
}

# One level per target period. From monthly, quarterly or semi-annual data a
# period needs each of its sub-periods with a value. From daily or weekly data
# the observations present are combined, unless the data cover only part of the
# period or a hole in them is much longer than their usual spacing.
aggregate_levels <- function(levels, source_ppy, target_ppy, method) {
  if (nrow(levels) == 0) {
    return(levels)
  }
  days <- levels$day
  groups <- first_of_period(days, target_ppy)
  edge <- edge_days(days)
  gaps <- as.numeric(diff(days))
  hole <- gaps > max(8, 3 * (usual_gap(days) %||% 0))
  from <- utils::head(days, -1)[hole]
  to <- utils::tail(days, -1)[hole]

  starts <- unique(groups)
  combined <- purrr::map_dbl(seq_along(starts), \(i) {
    start <- starts[[i]]
    end <- last_of_period(start, target_ppy)
    inside <- groups == start
    values <- levels$value[inside]
    if (!is.null(source_ppy)) {
      parts <- unique(period_key(days[inside], source_ppy))
      if (length(parts) < source_ppy %/% target_ppy || anyNA(values)) {
        return(NA)
      }
    } else {
      cut_start <- i == 1 && days[[1]] - start > edge
      cut_end <- i == length(starts) && end - days[[length(days)]] > edge
      crossing <- from < end & to > start
      in_hole <- any(
        pmin(to[crossing], end) - pmax(from[crossing], start) > edge
      )
      present <- values[!is.na(values)]
      short <- method == "sum" && length(present) < length(values)
      if (cut_start || cut_end || in_hole || short || length(present) == 0) {
        return(NA)
      }
      values <- present
    }
    switch(method,
      sum = sum(values),
      end_of_period = values[[length(values)]],
      sum(values) / length(values)
    )
  })
  tibble::tibble(day = starts, value = combined)
}

# ---- Computation -------------------------------------------------------------

# The average level of the period set to 100.
base_level <- function(levels, index_base, ppy) {
  base <- parse_period(index_base)
  if (is.null(base)) {
    maplestats_abort(paste0(
      "`index_base` = \"", index_base, "\" is not a period: use 2020, ",
      "2020-Q1, 2020-01 or 2020-01-15."
    ))
  }
  if (!is.null(base$ppy) && !is.null(ppy) && base$ppy > ppy) {
    maplestats_abort(paste0(
      "`index_base` = \"", index_base, "\" is shorter than one period of ",
      "this ", ppy_name(ppy), " series; use a whole period or a year."
    ))
  }
  end <- if (is.null(base$ppy)) {
    base$start
  } else {
    last_of_period(base$start, base$ppy)
  }
  inside <- levels[levels$day >= base$start & levels$day <= end, ]
  expected <- if (!is.null(ppy) && !is.null(base$ppy)) ppy %/% base$ppy else 1

  # Daily and weekly data have no fixed count: they must reach both ends.
  edge <- edge_days(levels$day)
  partial <- is.null(ppy) && !is.null(base$ppy) && nrow(inside) > 0 &&
    (min(inside$day) - base$start > edge || end - max(inside$day) > edge)
  if (nrow(inside) < expected || anyNA(inside$value) || partial) {
    maplestats_abort(paste0(
      "`index_base` = \"", index_base, "\" has no complete data in this ",
      "series: pick a period it covers."
    ))
  }
  sum(inside$value) / nrow(inside)
}

# A change from `before` to `level`. A percent change is only defined from a
# positive level.
change <- function(transform, level, before, ppy) {
  if (transform %in% c("diff", "yoy_diff")) {
    return(level - before)
  }
  ratio <- dplyr::if_else(before > 0, level / before, NA)
  if (transform != "annualized_pct_change") {
    return(100 * (ratio - 1))
  }
  dplyr::if_else(ratio < 0, NA, 100 * (ratio^ppy - 1))
}

# Each period's mean over it and the periods before it, found by date; missing
# when one of them is.
trailing_mean <- function(days, values, window, ppy) {
  keys <- period_key(days, ppy)
  total <- purrr::map(seq_len(window) - 1, \(k) {
    values[match(keys - k, keys)]
  }) |>
    purrr::reduce(`+`)
  total / window
}

# Published levels to computed points, cut to the periods asked for: `first` and
# `last` dates, or the `latest` n periods. Returns one row per period with the
# `level` and the computed `value`.
transform_series <- function(days, values, source_ppy, request, rate_unit,
                             unit = NULL, title = NULL, first = NULL,
                             last = NULL, latest = NULL) {
  transform <- request$transform
  ppy <- out_ppy(request, source_ppy)
  levels <- tibble::tibble(day = days, value = as.numeric(values))
  levels <- levels[order(levels$day), ]
  published <- levels$day

  if (!is.null(request$frequency)) {
    finer <- !is.null(source_ppy) && (ppy > source_ppy || source_ppy %% ppy > 0)
    if (finer) {
      maplestats_abort(paste0(
        "This ", ppy_name(source_ppy), " series cannot be aggregated to ",
        "frequency = \"", request$frequency, "\"."
      ))
    }
    if (request$aggregation == "sum" && !isTRUE(ppy == source_ppy)) {
      check_sum(rate_unit, unit, title)
    }
    levels <- aggregate_levels(levels, source_ppy, ppy, request$aggregation)
  } else if (!is.null(ppy)) {
    levels$day <- first_of_period(levels$day, ppy)
  }
  if (!is.null(request$index_base) && transform != "index") {
    maplestats_abort("`index_base` only applies to transform = \"index\".")
  }
  if (transform == "index" && is.null(request$index_base)) {
    maplestats_abort(paste(
      "transform = \"index\" needs `index_base`, the period set to 100",
      "(e.g. 2020 or \"2020-01\")."
    ))
  }

  applied <- if (rate_unit && transform %in% names(points_instead)) {
    points_instead[[transform]]
  } else {
    transform
  }
  smoothing <- applied %in% smoothable && !is.null(request$window)
  calendar <- c(
    "yoy_diff", "yoy_pct_change", "annualized_pct_change", "moving_average"
  )
  if ((applied %in% calendar || smoothing) && is.null(ppy)) {
    maplestats_abort(paste0(
      "transform = \"", transform, "\" needs a monthly, quarterly or annual ",
      "series; this one is daily, weekly or irregular. Add ",
      "frequency = \"monthly\" (or quarterly, annual) to aggregate it first."
    ))
  }

  level <- levels$value
  value <- if (applied == "index") {
    base <- base_level(levels, request$index_base, ppy)
    if (base == 0) rep(NA_real_, length(level)) else 100 * level / base
  } else if (applied == "level" || nrow(levels) == 0) {
    level
  } else if (applied == "moving_average") {
    trailing_mean(levels$day, level, request$window, ppy)
  } else if (is.null(ppy)) {
    change(applied, level, dplyr::lag(level), NULL)
  } else {
    keys <- period_key(levels$day, ppy)
    before <- level[match(keys - lag_periods(applied, ppy), keys)]
    changed <- change(applied, level, before, ppy)
    if (smoothing) {
      trailing_mean(levels$day, changed, request$window, ppy)
    } else {
      changed
    }
  }
  points <- tibble::tibble(
    day = levels$day, level = level, value = round(value, 10)
  )

  if (!is.null(first)) {
    from <- if (is.null(ppy)) first else first_of_period(first, ppy)
    points <- points[points$day >= from, ]
  }
  if (!is.null(last)) {
    points <- points[points$day <= last, ]
  }
  if (!is.null(latest)) {
    # The latest n count whole periods: one the data end inside is left out.
    newest <- if (length(published) > 0) published[[length(published)]]
    combined <- !is.null(request$frequency) && !is.null(source_ppy) &&
      source_ppy != ppy
    if (combined && nrow(points) > 0) {
      running <- period_key(shift_months(newest, 12 / source_ppy), ppy) ==
        period_key(newest, ppy)
      unfinished <- points$day == first_of_period(newest, ppy)
      if (running && unfinished[[nrow(points)]]) {
        points <- utils::head(points, -1)
      }
    }
    points <- utils::tail(points, latest)
  }
  points
}

# Computed points as the server sends them.
point_records <- function(points) {
  purrr::pmap(
    list(format(points$day), points$level, points$value),
    \(day, level, value) list(ref_date = day, level = level, value = value)
  )
}
