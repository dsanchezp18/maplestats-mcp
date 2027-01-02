# StatCan tables and vectors from its Web Data Service (WDS), as the MapleStats
# tools wds_get_data_from_cube_coord, wds_get_data_from_vectors and
# wds_get_data_by_reference_period_range give them (a port of the server's
# modules/statcan/wds).

wds_url <- "https://www150.statcan.gc.ca/t1/wds/rest/"

# WDS refuses longer lists. The other two are the server's own limits for one
# request: periods of several series, and values altogether.
wds_max_list <- 300
wds_max_periods <- 3000
wds_max_values <- 60000
max_vector_id <- 2147483647

# WDS frequency codes as periods a year: to compute with, and to count how many
# periods lie between two dates.
wds_ppy <- c(`6` = 12, `7` = 6, `9` = 4, `11` = 2, `12` = 1)
wds_per_year <- c(
  `4` = 26, `6` = 12, `7` = 6, `9` = 4, `10` = 3, `11` = 2, `12` = 1,
  `13` = 1 / 2, `14` = 1 / 3, `15` = 1 / 4, `16` = 1 / 5
)

# The months one value covers, by frequency code; a day or a week counts as its
# month, and a value every few years as that of one year.
wds_months <- c(
  `1` = 1, `2` = 1, `4` = 1, `6` = 1, `7` = 2, `9` = 3, `11` = 6, `12` = 12,
  `13` = 12, `14` = 12, `15` = 12, `16` = 12, `17` = 12, `19` = 3, `20` = 1
)

# "Occasional": the code does not say how far apart the periods are. Code 21,
# that of quarterly population (17-10-0009), is how often a release may come.
occasional_codes <- 18:21

statcan_licence <- list(
  en = paste(
    "Statistics Canada Open Licence",
    "(https://www.statcan.gc.ca/en/reference/licence).",
    "Attribution: 'Source: Statistics Canada.'"
  ),
  fr = paste(
    "Licence ouverte de Statistique Canada",
    "(https://www.statcan.gc.ca/fr/reference/licence).",
    "Attribution\u00a0: \u00ab\u00a0Source\u00a0: Statistique",
    "Canada.\u00a0\u00bb"
  )
)

# ---- Requests ----------------------------------------------------------------

# A WDS method's reply: POST with `body`, else GET with `query` parameters.
ask_wds <- function(method, body = NULL, query = NULL) {
  request <- httr2::request(paste0(wds_url, method))
  if (!is.null(body)) {
    request <- request |> httr2::req_body_json(body)
  }
  if (!is.null(query)) {
    request <- request |> httr2::req_url_query(!!!query)
  }
  response <- ask_publisher(request, "statcan")
  status <- httr2::resp_status(response)
  reply <- reply_json(response)
  if (status == 200 && is.list(reply)) {
    return(reply)
  }
  reason <- if (is_object(reply)) reply[["message"]]
  maplestats_abort(paste0(
    "Statistics Canada answered ", method, " with ",
    if (status == 200) "a page, not data" else paste("HTTP", status),
    if (length(reason) > 0) paste0(" (", reason, ")"), ".",
    if (status == 409) {
      paste(
        " It locks its data from midnight to 8:30 a.m. Eastern while it",
        "updates them: try again after that."
      )
    }
  ))
}

# The object of one item of a reply, or NULL when WDS has none for it: a FAILED
# status, or a response code other than 0.
wds_object <- function(item) {
  object <- if (identical(item[["status"]], "SUCCESS")) item[["object"]]
  missing <- is.null(object) ||
    (is.list(object) && !(object[["responseStatusCode"]] %||% 0) %in% 0)
  if (!missing) object
}

table_number <- function(pid) {
  pid <- sprintf("%08.0f", as.numeric(pid))
  stringr::str_replace(pid, "^(..)(..)(....)$", "\\1-\\2-\\3")
}

# A table's metadata as WDS gives it, its dimensions in order.
table_metadata <- function(pid) {
  remembered(paste("cube", pid), \() {
    reply <- ask_wds(
      "getCubeMetadata", list(list(productId = as.integer(pid)))
    )
    cube <- wds_object(reply[[1]])
    if (is.null(cube)) {
      maplestats_abort(paste0(
        "Statistics Canada has no table ", table_number(pid),
        ". maple_search() finds a table by its subject."
      ))
    }
    at <- purrr::map_int(cube$dimension, "dimensionPositionId")
    cube$dimension <- cube$dimension[order(at)]
    cube
  })
}

# What each code means, by code, in the language asked (English where French is
# empty).
code_texts <- function(lang) {
  sets <- remembered("codes", \() {
    wds_object(ask_wds("getCodeSets")) %||% maplestats_abort(
      "Statistics Canada gave no list of its codes. Try again later."
    )
  })
  texts <- function(set, code, text) {
    entries <- sets[[set]]
    found <- purrr::map_chr(entries, \(entry) {
      french <- if (lang == "fr") entry[[paste0(text, "Fr")]]
      if (!isTRUE(nzchar(french))) french <- NULL
      french %||% entry[[paste0(text, "En")]] %||% NA_character_
    })
    rlang::set_names(found, purrr::map_chr(entries, \(entry) {
      as.character(entry[[code]])
    }))
  }
  list(
    unit = texts("uom", "memberUomCode", "memberUom"),
    scale = texts("scalar", "scalarFactorCode", "scalarFactorDesc"),
    status = texts("status", "statusCode", "statusDesc"),
    symbol = texts("symbol", "symbolCode", "symbolDesc"),
    security = texts("securityLevel", "securityLevelCode", "securityLevelDesc")
  )
}

# The text of `code`, or NULL.
code_text <- function(texts, code) {
  text <- if (!is.null(code)) texts[as.character(code)]
  if (!is.null(text) && !is.na(text)) unname(text)
}

# Lists of at most `size`.
parts_of <- function(x, size) {
  unname(split(x, (seq_along(x) - 1) %/% size))
}

# Series per request, for `periods` periods of each.
series_per_call <- function(periods) {
  if (periods > wds_max_periods) {
    return(1)
  }
  min(wds_max_list, wds_max_values %/% periods)
}

# Title, unit, scale and frequency of each vector, by vector number. A table
# without vectors (the 2021 Census ones) numbers them 0.
series_about <- function(ids) {
  ids <- unique(ids[ids > 0])
  found <- parts_of(ids, wds_max_list) |>
    purrr::map(\(part) {
      ask_wds(
        "getSeriesInfoFromVector",
        purrr::map(part, \(id) list(vectorId = as.integer(id)))
      )
    }) |>
    purrr::list_flatten() |>
    purrr::map(wds_object) |>
    purrr::compact()
  rlang::set_names(found, purrr::map_chr(found, \(series) {
    as.character(series$vectorId)
  }))
}

# ---- Members of a table ------------------------------------------------------

in_lang <- function(x, field, lang) {
  french <- if (lang == "fr") x[[paste0(field, "Fr")]]
  if (!isTRUE(nzchar(french))) french <- NULL
  french %||% x[[paste0(field, "En")]] %||% ""
}

is_root <- function(member) {
  (member[["parentMemberId"]] %||% "") %in% c("", 0)
}

# The member a dimension left out of the query takes, or NULL when the names
# leave a choice. The server's rule (by_members.py): the only member, the one
# total that holds the others, or a headline convention.
default_member <- function(dimension, monthly) {
  members <- dimension$member
  if (length(members) == 1) {
    return(members[[1]])
  }
  names <- purrr::map_chr(members, \(m) m$memberNameEn %||% "")
  root <- purrr::map_lgl(members, is_root)
  total <- "(?i)^(total\\b|all[ -]|both )"
  if (sum(root) == 1 && stringr::str_detect(names[root], total)) {
    return(members[[which(root)]])
  }

  names <- tolower(stringr::str_trim(names))
  named <- function(name) members[[max(which(names == name))]]
  industries <- "total, all industries"
  others <- setdiff(names[root], industries)
  if (industries %in% names[root] && all(startsWith(others, "unclassified"))) {
    return(named(industries))
  }
  if (tolower(dimension$dimensionNameEn) %in% c("age", "age group")) {
    if ("all ages" %in% names) {
      return(named("all ages"))
    }
    ages <- stringr::str_match(
      names, "^(?:total, )?(\\d+)(?: to \\d+)? years?( and over)?$"
    )
    from <- as.integer(ages[, 2])
    widest <- unique(names[from == min(from) & !is.na(ages[, 3])])
    if (!anyNA(from) && length(widest) == 1) {
      return(named(widest))
    }
    return(NULL)
  }
  errors <- paste0(
    "standard error|margin of error|confidence interval|",
    "coefficient of variation"
  )
  measures <- stringr::str_detect(setdiff(names, "estimate"), errors)
  if ("estimate" %in% names && all(measures)) {
    return(named("estimate"))
  }
  adjustments <- c(
    "seasonally adjusted", "unadjusted", "not seasonally adjusted",
    "trend-cycle"
  )
  if (monthly && adjustments[[1]] %in% names && all(names %in% adjustments)) {
    return(named(adjustments[[1]]))
  }
  NULL
}

# The ids of the members named `values` (a name in either language, with or
# without its classification code, or an id).
member_ids <- function(dimension, values) {
  labels <- purrr::map(dimension$member, \(member) {
    names <- c(member$memberNameEn, member$memberNameFr)
    code <- stringr::str_trim(member[["classificationCode"]] %||% "")
    coded <- if (nzchar(code)) paste0(names, " [", code, "]")
    tolower(stringr::str_trim(c(names, coded)))
  })
  ids <- purrr::map_int(dimension$member, "memberId")
  purrr::map(values, \(value) {
    wanted <- tolower(stringr::str_trim(as.character(value)))
    found <- ids[purrr::map_lgl(labels, \(label) wanted %in% label)]
    if (length(found) == 0) {
      found <- ids[as.character(ids) == wanted]
    }
    if (length(found) != 1) {
      maplestats_abort(paste0(
        "\"", value, "\" names ", length(found), " members of ",
        dimension$dimensionNameEn, "."
      ))
    }
    found
  }) |>
    unlist() |>
    unique()
}

# The coordinates of the members asked for, and the dimensions filled for the
# query as "Dimension = member". A dimension that leaves a choice is refused.
table_coordinates <- function(cube, members, lang) {
  monthly <- (cube$frequencyCode %||% 0) %in% 6
  chosen <- purrr::map(cube$dimension, \(dimension) {
    values <- members[[dimension$dimensionNameEn]]
    if (!is.null(values)) {
      return(list(ids = member_ids(dimension, values)))
    }
    member <- default_member(dimension, monthly)
    if (is.null(member)) {
      return(list(missing = member_choices(dimension, lang)))
    }
    filled <- if (length(dimension$member) > 1) {
      paste(
        in_lang(dimension, "dimensionName", lang), "=",
        in_lang(member, "memberName", lang)
      )
    }
    list(ids = member$memberId, filled = filled)
  })
  missing <- unlist(purrr::map(chosen, "missing"))
  if (length(missing) > 0) {
    maplestats_abort(paste0(
      "Table ", table_number(cube$productId), " needs one member named for: ",
      paste(missing, collapse = " | "), ". Fix: name them in filter()."
    ))
  }
  ids <- purrr::map(chosen, "ids")

  # The last dimension changes fastest.
  coordinates <- purrr::reduce(purrr::map(ids, as.character), \(left, right) {
    paste(rep(left, each = length(right)), right, sep = ".")
  })
  list(
    coordinates = pad_coordinate(coordinates),
    filled = unlist(purrr::map(chosen, "filled"))
  )
}

member_choices <- function(dimension, lang) {
  members <- dimension$member
  ordered <- members[order(!purrr::map_lgl(members, is_root))]
  names <- purrr::map_chr(ordered, \(m) in_lang(m, "memberName", lang))
  paste0(
    in_lang(dimension, "dimensionName", lang), ": ",
    paste0("\"", utils::head(names, 12), "\"", collapse = ", ")
  )
}

# WDS coordinates always have ten parts.
pad_coordinate <- function(coordinate) {
  parts <- stringr::str_count(coordinate, stringr::fixed(".")) + 1
  paste0(coordinate, strrep(".0", pmax(10 - parts, 0)))
}

# "Dimension = member" for each dimension of a coordinate.
coordinate_members <- function(cube, coordinate, lang) {
  ids <- as.integer(stringr::str_split_1(coordinate, stringr::fixed(".")))
  purrr::map(cube$dimension, \(dimension) {
    id <- ids[[dimension$dimensionPositionId]]
    member <- purrr::detect(dimension$member, \(m) m$memberId == id)
    if (!is.null(member)) {
      list(
        dimension = in_lang(dimension, "dimensionName", lang),
        member = in_lang(member, "memberName", lang),
        unit_code = member[["memberUomCode"]],
        place = startsWith(dimension$dimensionNameEn %||% "", "Geograph") ||
          (dimension$dimensionPositionId == 1 && !is.null(member[["geoLevel"]]))
      )
    }
  }) |>
    purrr::compact()
}

# ---- Series ------------------------------------------------------------------

# One series as WDS sent it: its observations with their codes read.
read_series <- function(object, codes) {
  points <- object[["vectorDataPoint"]]
  text <- function(texts, field) {
    found <- texts[purrr::map_chr(points, \(p) as.character(p[[field]] %||% 0))]
    unname(found)
  }
  observations <- purrr::pmap(
    list(
      points, text(codes$status, "statusCode"),
      text(codes$symbol, "symbolCode"),
      text(codes$security, "securityLevelCode")
    ),
    \(point, status, symbol, security) {
      list(
        ref_period = stringr::str_sub(
          point[["refPer"]] %||% point[["refPerRaw"]], 1, 10
        ),
        value = point[["value"]],
        status = status,
        symbol = symbol,
        security_level_code = point[["securityLevelCode"]] %||% 0L,
        security_level = security,
        released = point[["releaseTime"]],
        scale_code = point[["scalarFactorCode"]]
      )
    }
  )
  list(
    product_id = object$productId,
    coordinate = object$coordinate,
    vector_id = object$vectorId,
    two_ends = any(purrr::map_lgl(points, \(p) {
      nzchar(p[["refPerRaw2"]] %||% "")
    })),
    observations = observations
  )
}

observation_days <- function(series) {
  as.Date(purrr::map_chr(series$observations, "ref_period"))
}

keep_days <- function(series, kept) {
  series$observations <- series$observations[kept]
  series
}

# WDS writes release times in Ottawa's time, without a zone.
release_day <- function(times) {
  if (length(times) == 0) {
    return(NULL)
  }
  newest <- max(times)
  if (stringr::str_detect(newest, "(Z|[+-]\\d{2}:?\\d{2})$")) {
    return(stringr::str_sub(newest, 1, 10))
  }
  as.POSIXct(newest, format = "%Y-%m-%dT%H:%M", tz = "America/Toronto") |>
    format("%Y-%m-%d", tz = "UTC")
}

statcan_citation <- function(series, cube, lang) {
  times <- unlist(purrr::map(series$observations, "released"))
  released <- release_day(times) %||%
    stringr::str_sub(cube$releaseTime %||% "", 1, 10)
  words <- if (lang == "fr") {
    c("Statistique Canada. Tableau ", ". Vecteur v", " Diffus\u00e9 le ")
  } else {
    c("Statistics Canada. Table ", ". Vector v", " Released ")
  }
  vector <- if (series$vector_id > 0) paste0(words[[2]], series$vector_id)
  paste0(
    words[[1]], table_number(series$product_id), "-01, ",
    in_lang(cube, "cubeTitle", lang), vector, ".",
    if (nzchar(released)) paste0(words[[3]], released, ".")
  )
}

# The series with its members, unit, scale, title and citation.
describe_series <- function(series, about, codes, lang) {
  cube <- table_metadata(series$product_id)
  info <- about[[as.character(series$vector_id)]]
  members <- coordinate_members(cube, series$coordinate, lang)
  unit_code <- info[["memberUomCode"]] %||%
    purrr::detect(members, \(m) !is.null(m$unit_code))$unit_code
  scale_code <- info[["scalarFactorCode"]]
  if (is.null(scale_code) && length(series$observations) > 0) {
    scale_code <- series$observations[[1]]$scale_code %||% 0
  }
  series$context <- list(
    citation = statcan_citation(series, cube, lang),
    members = members,
    geography = purrr::detect(members, "place")$member,
    unit = code_text(codes$unit, unit_code),
    scale = code_text(codes$scale, scale_code),
    series_title = if (!is.null(info)) in_lang(info, "SeriesTitle", lang),
    table_title = in_lang(cube, "cubeTitle", lang),
    months = code_months(
      info[["frequencyCode"]] %||% cube$frequencyCode, cube$cubeTitleEn
    ),
    two_ends = series$two_ends
  )
  series
}

# The series with the computation asked for in `transformed`, and only the
# published values of the periods it covers.
compute_series <- function(series, about, codes, request,
                           first = NULL, last = NULL, latest = NULL) {
  info <- about[[as.character(series$vector_id)]]
  if (is.null(info)) {
    maplestats_abort(paste0(
      "Statistics Canada gives no unit for this series of table ",
      table_number(series$product_id),
      ", so nothing can be computed from it: ask without `transform`, ",
      "`frequency` and the like."
    ))
  }
  days <- observation_days(series)
  source_ppy <- ppy_of(info$frequencyCode) %||% infer_ppy(days)
  unit <- code_text(codes$unit, info$memberUomCode)
  points <- transform_series(
    days,
    purrr::map_dbl(series$observations, \(o) as.numeric(o$value %||% NA)),
    source_ppy, request,
    rate_unit = is_rate_unit(unit, info$SeriesTitleEn),
    unit = unit, title = info$SeriesTitleEn,
    first = first, last = last, latest = latest
  )
  series$transformed <- list(points = point_records(points))

  ppy <- out_ppy(request, source_ppy)
  if (nrow(points) > 0) {
    until <- shift_months(points$day[[nrow(points)]], 12 / (ppy %||% 12))
    kept <- days >= points$day[[1]] & days < until
  } else {
    kept <- rep(!is.null(first), length(days))
    if (!is.null(first)) kept <- days >= first
  }
  if (!is.null(last)) {
    kept <- kept & days <= last
  }
  keep_days(series, kept)
}

ppy_of <- function(code) {
  ppy <- wds_ppy[as.character(code %||% 0)]
  if (!is.na(ppy)) unname(ppy)
}

# The title speaks when the code does not; NA when neither says.
code_months <- function(code, title) {
  word <- stringr::str_extract(
    tolower(title %||% ""), "(?<=, )(monthly|quarterly|semi-annual|annual)$"
  )
  in_title <- c(monthly = 1, quarterly = 3, `semi-annual` = 6, annual = 12)
  dplyr::coalesce(
    unname(wds_months[as.character(code %||% 0)]), unname(in_title[word])
  )
}

statcan_reply <- function(series, method, lang, ...) {
  list(
    series = series,
    provenance = publisher_provenance(
      "statcan-wds", paste0(wds_url, method), lang, statcan_licence, ...
    )
  )
}

# ---- A table's series --------------------------------------------------------

# Periods from `since` to the table's last one. WDS reads a coordinate by its
# latest periods only.
periods_since <- function(cube, since) {
  first <- month_start(month_index(since))
  last <- as.Date(stringr::str_sub(cube$cubeEndDate, 1, 10))
  code <- cube$frequencyCode %||% 0
  days <- as.numeric(last - first)
  months <- month_index(last) - month_index(first) + 1
  per_year <- dplyr::coalesce(unname(wds_per_year[as.character(code)]), 12)
  periods <- dplyr::case_when(
    code %in% c(1, 21) ~ days + 2,
    code == 2 ~ days %/% 7 + 2,
    TRUE ~ ceiling(months * per_year / 12) + 1
  )

  # A start after the last period still asks for one, and is cut after.
  max(1, periods)
}

# The latest `periods` of each coordinate, by coordinate; one that Statistics
# Canada does not publish is left out.
coordinate_objects <- function(pid, coordinates, periods) {
  parts_of(coordinates, series_per_call(periods)) |>
    purrr::map(\(part) {
      reply <- ask_wds(
        "getDataFromCubePidCoordAndLatestNPeriods",
        purrr::map(part, \(coordinate) {
          list(
            productId = as.integer(pid), coordinate = coordinate,
            latestN = as.integer(periods)
          )
        })
      )
      objects <- purrr::map(reply, wds_object)
      echoed <- purrr::map_chr(objects, \(object) {
        pad_coordinate(object[["coordinate"]] %||% "")
      })
      unknown <- !echoed %in% part
      echoed[unknown] <- part[seq_along(objects)][unknown]
      purrr::compact(rlang::set_names(objects, echoed))
    }) |>
    purrr::list_flatten()
}

statcan_table <- function(arguments) {
  lang <- arguments$lang %||% "en"
  request <- transform_request(arguments)
  pid <- table_id(arguments$product_id)
  cube <- table_metadata(pid)
  asked <- table_coordinates(cube, arguments$members, lang)
  coordinates <- asked$coordinates
  note <- if (length(asked$filled) > 0) {
    paste0(
      "Dimensions not named in filter() were filled: ",
      paste(asked$filled, collapse = "; "), "."
    )
  }

  latest <- arguments$latest_n
  periods <- latest
  first <- NULL
  last <- NULL
  if (is.null(latest)) {
    first <- as.Date(arguments$start_period)
    last <- if (!is.null(arguments$end_period)) as.Date(arguments$end_period)
    since <- first
    if (request$active) {
      since <- start_to_fetch(
        first, request, list(ppy_of(cube$frequencyCode))
      )
    }
    periods <- periods_since(cube, since)
  }
  codes <- code_texts(lang)
  if (request$active) {
    ppys <- list(ppy_of(cube$frequencyCode))
    if (cube$frequencyCode %in% occasional_codes) {
      ppys <- coordinate_objects(pid, coordinates, 5) |>
        purrr::map(\(object) {
          infer_ppy(observation_days(read_series(object, codes)))
        })
    }
    periods <- periods_to_fetch(periods, request, ppys)
  }

  found <- coordinate_objects(pid, coordinates, periods)
  failed <- setdiff(coordinates, names(found))
  if (length(failed) > 0) {
    absent <- purrr::map_chr(failed, \(coordinate) {
      members <- coordinate_members(cube, coordinate, lang)
      paste(
        purrr::map_chr(members, "dimension"), "=",
        purrr::map_chr(members, "member"),
        collapse = "; "
      )
    })
    more <- length(absent) - 5
    maplestats_abort(paste0(
      "Statistics Canada does not publish every series asked for in table ",
      table_number(pid), ". Not published:\n",
      paste0("  ", utils::head(absent, 5), collapse = "\n"),
      if (more > 0) paste0("\n  and ", more, " more"),
      "\nEach member exists, but not every combination does. ", note
    ))
  }

  series <- purrr::map(unname(found[coordinates]), read_series, codes)
  about <- series_about(purrr::map_dbl(series, "vector_id"))
  if (request$active) {
    series <- purrr::map(
      series, compute_series, about, codes, request,
      first = first, last = last, latest = latest
    )
  }
  series <- purrr::map(series, describe_series, about, codes, lang)
  if (!is.null(first)) {
    series <- within_days(series, first, last, pid)
  }
  statcan_reply(
    series, "getDataFromCubePidCoordAndLatestNPeriods", lang,
    limits = note
  )
}

# The observations and computed points between two dates.
within_days <- function(series, first, last, pid) {
  inside <- function(days) {
    days >= first & (is.null(last) | days <= (last %||% first))
  }
  series <- purrr::map(series, \(one) {
    points <- one$transformed$points
    if (length(points) > 0) {
      days <- as.Date(purrr::map_chr(points, "ref_date"))
      one$transformed$points <- points[inside(days)]
    }
    keep_days(one, inside(observation_days(one)))
  })
  if (sum(lengths(purrr::map(series, "observations"))) == 0) {
    maplestats_abort(paste0(
      "Table ", table_number(pid), " has no observation for these series ",
      "between ", first, " and ", format(last %||% "the latest period"),
      ". slice_tail() gives their latest periods."
    ))
  }
  series
}

# ---- Vectors -----------------------------------------------------------------

# Data of vectors in several requests: list(found, failed).
vector_objects <- function(ids, size, ask) {
  reply <- purrr::list_flatten(purrr::map(parts_of(ids, size), ask))
  found <- purrr::compact(purrr::map(reply, wds_object))
  names(found) <- purrr::map_chr(found, \(o) as.character(o$vectorId))
  found[intersect(as.character(ids), names(found))]
}

latest_of_vectors <- function(ids, periods) {
  if (periods > wds_max_periods) {
    maplestats_abort(paste0(
      "Statistics Canada is asked for at most ", wds_max_periods,
      " latest periods of a vector, and this query needs ", periods,
      ". Use filter(ref_date >= ) instead of slice_tail()."
    ))
  }
  vector_objects(ids, series_per_call(periods), \(part) {
    ask_wds(
      "getDataFromVectorsAndLatestNPeriods",
      purrr::map(part, \(id) {
        list(vectorId = as.integer(id), latestN = as.integer(periods))
      })
    )
  })
}

statcan_vectors <- function(arguments) {
  lang <- arguments$lang %||% "en"
  request <- transform_request(arguments)
  ids <- unique(as.numeric(arguments$vector_ids))
  bad <- ids[!(ids > 0 & ids <= max_vector_id)]
  if (length(bad) > 0) {
    maplestats_abort(paste0(
      "A vector number is between 1 and ", max_vector_id, ", not ",
      format(bad[[1]], scientific = FALSE), "."
    ))
  }
  latest <- arguments$latest_n
  first <- if (is.null(latest)) as.Date(arguments$start_ref_period)
  last <- if (is.null(latest)) as.Date(arguments$end_ref_period)
  codes <- code_texts(lang)
  about <- series_about(ids)

  ppys <- list()
  if (request$active) {
    frequency <- purrr::map_dbl(about, \(a) as.numeric(a$frequencyCode %||% 0))
    ppys <- purrr::map(frequency, ppy_of)
    unclear <- names(frequency)[frequency %in% occasional_codes]
    if (length(unclear) > 0) {
      ppys[unclear] <- latest_of_vectors(as.numeric(unclear), 5)[unclear] |>
        purrr::map(\(object) {
          infer_ppy(observation_days(read_series(object, codes)))
        })
    }
  }

  if (is.null(latest)) {
    method <- "getDataFromVectorByReferencePeriodRange"
    from <- start_to_fetch(first, request, ppys)

    # Whole histories: as many vectors as keep a reply within wds_max_values.
    size <- wds_max_values %/% wds_max_periods
    found <- vector_objects(ids, size, \(part) {
      ask_wds(method, query = list(
        vectorIds = I(paste(
          format(part, scientific = FALSE, trim = TRUE),
          collapse = ","
        )),
        startRefPeriod = format(from), endReferencePeriod = format(last)
      ))
    })
  } else {
    method <- "getDataFromVectorsAndLatestNPeriods"
    found <- latest_of_vectors(ids, periods_to_fetch(latest, request, ppys))
  }
  failed <- setdiff(as.character(ids), names(found))
  if (length(failed) > 0) {
    maplestats_abort(paste0(
      "Statistics Canada has no data for vector ",
      paste0("v", failed, collapse = ", "), "."
    ))
  }

  series <- purrr::map(unname(found), read_series, codes)
  if (request$active) {
    series <- purrr::map(
      series, compute_series, about, codes, request,
      first = first, last = last, latest = latest
    )
  }
  series <- purrr::map(series, describe_series, about, codes, lang)
  statcan_reply(series, method, lang)
}

# ---- Full table --------------------------------------------------------------

# Real-time tables whose file exists although WDS does not list them.
file_only_tables <- c("16100118", "16100119", "20100019")

# The address of a table's whole CSV file. WDS gives one for any number, so the
# table is looked up first.
table_file_url <- function(pid, lang) {
  if (!pid %in% file_only_tables) {
    table_metadata(pid)
  }
  reply <- ask_wds(paste0("getFullTableDownloadCSV/", pid, "/", lang))
  wds_object(reply) %||% maplestats_abort(paste0(
    "Statistics Canada gives no file for table ", table_number(pid), "."
  ))
}
