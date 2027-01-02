# Bank of Canada series from its Valet API, as the MapleStats tool
# boc_get_observations gives them (src/maplestats_mcp/modules/boc).

valet_url <- c(
  en = "https://www.bankofcanada.ca/valet/",
  fr = "https://www.banqueducanada.ca/valet/"
)

boc_licence <- list(
  en = paste(
    "Bank of Canada Terms of Use (https://www.bankofcanada.ca/terms/):",
    "attribute the Bank of Canada as the source and indicate if changes were",
    "made, without implying the Bank endorses the use; content passed on",
    "through paid services must be identified as obtained from the Bank's",
    "website."
  ),
  fr = paste(
    "Conditions d'utilisation de la Banque du Canada",
    "(https://www.banqueducanada.ca/conditions-utilisation-avis/)\u00a0:",
    "indiquer la Banque du Canada comme source et signaler toute modification,",
    "sans laisser entendre que la Banque approuve l'utilisation\u00a0; le",
    "contenu transmis par un service payant doit \u00eatre pr\u00e9sent\u00e9",
    "comme provenant du site Web de la Banque."
  )
)

# The frequency words of Valet's dateFormat as periods a year.
valet_ppy <- c(
  monthly = 12, mensuel = 12, quarterly = 4, trimestriel = 4,
  annual = 1, annuel = 1
)

# Words that make a series without a unit a percentage or an interest rate.
valet_rate_words <- paste0(
  "percent|pourcent|\\byields?\\b|rendement|interest rate|",
  "taux d.int[\u00e9e]r[\u00eae]t|policy rate|taux directeur|prime rate|",
  "taux pr[\u00e9e]f[\u00e9e]rentiel|bank rate|taux officiel"
)

# Valet's reply for some series: list(url, series, observations).
ask_valet <- function(names, query, lang) {
  path <- paste(
    purrr::map_chr(names, utils::URLencode, reserved = TRUE),
    collapse = ","
  )
  url <- paste0(valet_url[[lang]], "observations/", path, "/json")
  query <- purrr::compact(query)
  if (length(query) > 0) {
    url <- paste0(
      url, "?", paste0(names(query), "=", unlist(query), collapse = "&")
    )
  }
  response <- ask_publisher(httr2::request(url), "boc")
  status <- httr2::resp_status(response)
  reply <- reply_json(response)
  if (status != 200 || !is_object(reply)) {
    reason <- if (is_object(reply)) reply[["message"]]
    maplestats_abort(reason %||% paste0(
      "The Bank of Canada answered ",
      if (status == 200) "with a page, not data" else paste("HTTP", status), "."
    ))
  }
  details <- purrr::map(reply[["seriesDetail"]], \(detail) {
    c(
      detail[c("label", "description", "dateFormat")],
      list(unit = detail[["metadata"]][["unit"]])
    ) |>
      purrr::compact()
  })
  list(
    url = url, series = details,
    observations = purrr::map(reply[["observations"]], read_valet_row)
  )
}

# A row's values by series. Text that is not a number is kept apart.
read_valet_row <- function(row) {
  cells <- row[setdiff(names(row), "d")]
  text <- purrr::map(cells, \(cell) cell[["v"]])
  values <- purrr::map(text, \(v) suppressWarnings(as.numeric(v %||% NA)))
  odd <- purrr::map2_lgl(text, values, \(v, value) {
    is.na(value) && nzchar(stringr::str_trim(v %||% ""))
  })
  list(
    ref_date = row[["d"]], values = values,
    non_numeric = if (any(odd)) text[odd]
  )
}

# The days and values of one series: a row may not carry it at all.
valet_points <- function(observations, code) {
  held <- purrr::keep(observations, \(row) code %in% names(row$values))
  list(
    days = as.Date(purrr::map_chr(held, "ref_date")),
    values = purrr::map_dbl(held, \(row) row$values[[code]])
  )
}

boc_observations <- function(arguments) {
  lang <- arguments$lang %||% "en"
  names <- unlist(arguments$series_names)
  request <- transform_request(arguments)
  reply <- ask_valet(
    names, arguments[c("start_date", "end_date", "recent")], lang
  )
  days <- purrr::map_chr(reply$observations, "ref_date")
  notes <- unique(unlist(purrr::map(names, valet_note, lang)))
  result <- list(
    series = reply$series, observations = reply$observations,
    citation = boc_citation(names, reply, lang),
    provenance = publisher_provenance(
      "boc", reply$url, lang, boc_licence,
      as_of = if (length(days) > 0) max(days),
      caveats = as.list(notes)
    )
  )
  if (request$active && length(days) > 0) {
    result$transformed <- compute_valet(names, reply, request, lang)
  }
  result
}

# "Bank of Canada. USD/CAD (FXUSDCAD). <address>. Retrieved 2026-12-31." The
# dates asked for are left out of the address: a history read in several
# requests has one citation.
boc_citation <- function(names, reply, lang) {
  labels <- purrr::map_chr(names, \(name) {
    label <- reply$series[[name]][["label"]]
    if (is.null(label)) name else paste0(label, " (", name, ")")
  })
  words <- if (lang == "fr") {
    c("Banque du Canada. ", "Consult\u00e9 le ")
  } else {
    c("Bank of Canada. ", "Retrieved ")
  }
  paste0(
    words[[1]], paste(labels, collapse = "; "), ". ",
    stringr::str_remove(reply$url, "\\?.*$"), ". ",
    words[[2]], format(Sys.Date()), "."
  )
}

# The computation for each series over the dates in `reply`. The series are read
# again from earlier, so that the first date has its year-ago level.
compute_valet <- function(names, reply, request, lang) {
  details <- reply$series
  ppy_of_series <- function(code, days) {
    word <- tolower(stringr::str_trim(details[[code]][["dateFormat"]] %||% ""))
    if (!nzchar(word)) {
      return(infer_ppy(days))
    }
    if (word %in% names(valet_ppy)) valet_ppy[[word]]
  }
  shown <- purrr::map(
    rlang::set_names(names(details)),
    \(code) valet_points(reply$observations, code)
  )
  codes <- names(purrr::keep(shown, \(points) length(points$days) > 0))

  # An unknown or daily frequency counts as annual: it only reads more.
  ppys <- purrr::map(codes, \(code) {
    ppy_of_series(code, shown[[code]]$days) %||% 1
  })
  window <- as.Date(purrr::map_chr(reply$observations, "ref_date"))
  from <- start_to_fetch(min(window), request, ppys)
  history <- ask_valet(
    names,
    list(start_date = format(from), end_date = format(max(window))), lang
  )
  purrr::map(rlang::set_names(codes), \(code) {
    points <- valet_points(history$observations, code)
    info <- details[[code]]
    rate <- if (is.null(info[["unit"]])) {
      has_words(paste(info[["label"]], info[["description"]]), valet_rate_words)
    } else {
      is_rate_unit(info[["unit"]])
    }
    computed <- transform_series(
      points$days, points$values, ppy_of_series(code, points$days), request,
      rate_unit = rate, unit = info[["unit"]],
      first = min(shown[[code]]$days), last = max(shown[[code]]$days)
    )
    list(points = point_records(computed))
  })
}

# What the Bank says of its exchange rates.
valet_note <- function(name, lang) {
  daily <- stringr::str_detect(name, "^FX[A-Z]{6}$")
  average <- stringr::str_detect(name, "^FX[AM][A-Z]{6}$")
  if (daily && lang == "en") {
    paste(
      "Indicative rate: one Bank of Canada daily average per currency,",
      "published by about 16:30 ET each business day. It is not a",
      "transactional rate; banks and dealers trade at their own rates."
    )
  } else if (daily) {
    paste(
      "Taux indicatif\u00a0: une moyenne quotidienne par devise, publi\u00e9e",
      "par la Banque du Canada vers 16\u00a0h\u00a030 (heure de l'Est) chaque",
      "jour ouvrable. Ce n'est pas un taux de transaction\u00a0; les banques",
      "et les courtiers appliquent leurs propres taux."
    )
  } else if (average && lang == "en") {
    paste(
      "Average of the Bank of Canada's indicative daily average rates (each",
      "published by about 16:30 ET); not a transactional rate."
    )
  } else if (average) {
    paste(
      "Moyenne des taux moyens quotidiens indicatifs de la Banque du Canada",
      "(chacun publi\u00e9 vers 16\u00a0h\u00a030, heure de l'Est)\u00a0; ce",
      "n'est pas un taux de transaction."
    )
  }
}
