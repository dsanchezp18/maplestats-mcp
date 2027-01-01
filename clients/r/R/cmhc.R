# Tables of CMHC's Housing Market Information Portal (HMIP), as the MapleStats
# tools cmhc_list_provinces, cmhc_list_categories, cmhc_get_table_options and
# cmhc_get_table_data give them (the server's modules/cmhc). The portal has
# no API: its pages name the tables, and its own export button gives the CSV.

cmhc_url <- "https://www03.cmhc-schl.gc.ca/hmip-pimh/"

cmhc_licence <- list(
  en = paste(
    "CMHC Licence Agreement for the Use of Data",
    paste0(
      "(https://www.cmhc-schl.gc.ca/about-us/terms-conditions/",
      "hmip-terms-conditions):"
    ),
    "revocable, royalty-free licence to use, reproduce, publish, distribute or",
    "sell the data, accurately and without suggesting that CMHC endorses you;",
    "those who receive the data must accept the same terms. On a reproduction:",
    "'Source: Canada Mortgage and Housing Corporation (CMHC), name of product",
    "or information, reference date. This information is reproduced and",
    "distributed on an \"as is\" basis with the permission of CMHC.' On a",
    "product that adapts it: 'Adapted from Canada Mortgage and Housing",
    "Corporation, name of product or information, reference date. This does",
    "not constitute an endorsement by Canada Mortgage and Housing Corporation",
    "of this product.'"
  ),
  fr = paste(
    "Entente de licence avec la SCHL pour l'utilisation de donn\u00e9es",
    paste0(
      "(https://www.cmhc-schl.gc.ca/info-schl/conditions-dutilisation/",
      "entente-de-licence-avec-la-schl-pour-lutilisation-de-donnees)\u00a0:"
    ),
    "licence r\u00e9vocable et libre de redevance permettant d'utiliser, de",
    "reproduire, de distribuer ou de vendre les donn\u00e9es, avec exactitude",
    "et sans laisser entendre que la SCHL vous appuie\u00a0; les personnes qui",
    "re\u00e7oivent les donn\u00e9es doivent accepter les m\u00eames",
    "modalit\u00e9s. Sur une reproduction\u00a0: \u00ab\u00a0Source\u00a0:",
    "Soci\u00e9t\u00e9 canadienne d'hypoth\u00e8ques et de logement (SCHL),",
    "nom du Produit ou de l'Information, date de r\u00e9f\u00e9rence. Ces",
    "renseignements sont reproduits et distribu\u00e9s \"tels quels\" avec",
    "l'autorisation de la SCHL.\u00a0\u00bb Sur un produit adapt\u00e9\u00a0:",
    "\u00ab\u00a0Adaptation de donn\u00e9es de la Soci\u00e9t\u00e9 canadienne",
    "d'hypoth\u00e8ques et de logement, nom du Produit ou de l'Information,",
    "date de r\u00e9f\u00e9rence. La pr\u00e9sente ne constitue en aucun cas",
    "un appui de la Soci\u00e9t\u00e9 canadienne d'hypoth\u00e8ques et de",
    "logement envers ce produit.\u00a0\u00bb"
  )
)

# ---- Pages -------------------------------------------------------------------

# A page or export of the portal: GET with `query`, or POST with `form`.
ask_hmip <- function(path, lang, query = NULL, form = NULL) {
  request <- httr2::request(paste0(cmhc_url, lang, "/", path))
  if (!is.null(query)) {
    request <- request |> httr2::req_url_query(!!!query)
  }
  if (!is.null(form)) {
    request <- request |> httr2::req_body_form(!!!form)
  }

  # The portal answers 500 when it holds no such table.
  response <- ask_publisher(request, "cmhc", final = 500)
  status <- httr2::resp_status(response)
  if (status == 500) {
    maplestats_abort(
      "CMHC's portal has no table for this combination of names and place."
    )
  }
  if (status != 200 || !httr2::resp_has_body(response)) {
    maplestats_abort(paste0("CMHC's portal answered HTTP ", status, "."))
  }
  response
}

# What `read` finds in a page, kept for an hour. `read` stops at a page without
# what it looks for, such as a maintenance notice, so that one is never kept.
read_hmip <- function(path, lang, query, read) {
  remembered(paste(c("cmhc", lang, path, unlist(query)), collapse = "|"), \() {
    ask_hmip(path, lang, query) |>
      httr2::resp_body_string(encoding = "UTF-8") |>
      read()
  })
}

html_text <- function(text) {
  text |>
    stringr::str_remove_all("<[^>]*>") |>
    stringr::str_replace_all("&(#[xX]?[0-9a-fA-F]+|[a-z]+);", \(entities) {
      purrr::map_chr(entities, entity_text)
    }) |>
    stringr::str_trim()
}

# The character of one entity: "&#233;", "&#xE9;" or "&amp;". An unknown name
# stays as it is.
entity_text <- function(entity) {
  number <- stringr::str_match(entity, "^&#([xX]?)([0-9a-fA-F]+);$")
  if (!is.na(number[[1]])) {
    base <- if (nzchar(number[[2]])) 16L else 10L
    return(intToUtf8(strtoi(number[[3]], base = base)))
  }
  named <- c(
    "&nbsp;" = "\u00a0", "&quot;" = "\"", "&apos;" = "'",
    "&lt;" = "<", "&gt;" = ">", "&amp;" = "&"
  )
  dplyr::coalesce(unname(named[entity]), entity)
}

# The links of a page that match `pattern`: one row each, with the tag's
# attributes as text and the words shown.
page_links <- function(page, pattern) {
  found <- stringr::str_match_all(page, "<a\\b([^>]*)>([\\s\\S]*?)</a>")[[1]]
  found <- found[stringr::str_detect(found[, 2], pattern), , drop = FALSE]
  tibble::tibble(tag = found[, 2], label = html_text(found[, 3]))
}

link_attribute <- function(tag, name) {
  pattern <- paste0("\\b", name, "=\"([^\"]*)\"")
  html_text(stringr::str_match(tag, pattern)[, 2])
}

# The value of a parameter in each link's address, whatever its case.
link_parameter <- function(tag, name) {
  link_attribute(tag, "href") |>
    stringr::str_match(paste0("(?i)[?&]", name, "=([^&#]*)")) |>
    (\(found) found[, 2])() |>
    stringr::str_replace_all(stringr::fixed("+"), " ") |>
    purrr::map_chr(\(value) {
      if (is.na(value)) {
        return(NA_character_)
      }
      value <- utils::URLdecode(value)
      Encoding(value) <- "UTF-8"
      value
    })
}

page_changed <- function(what) {
  maplestats_abort(paste0(
    "CMHC's portal gave no ", what, ": it may be down, or its pages have ",
    "changed. Try again later."
  ))
}

records <- function(table) {
  purrr::pmap(table, \(...) list(...))
}

# ---- Places ------------------------------------------------------------------

cmhc_provinces <- function(arguments) {
  provinces <- read_hmip(
    "Navigation/ProvincesByCountry", arguments$lang, list(countryId = "1"),
    \(page) {
      links <- page_links(page, "data-type=\"Province\"")
      if (nrow(links) == 0) {
        page_changed("list of provinces")
      }
      records(tibble::tibble(
        name = links$label, id = link_attribute(links$tag, "data-id")
      ))
    }
  )
  list(provinces = provinces)
}

# Every metropolitan area the portal lists, by province.
metro_areas <- function(lang) {
  provinces <- cmhc_provinces(list(lang = lang))$provinces
  purrr::map(provinces, \(province) {
    path <- paste0("Navigation/MetsByProvince/", province$id)
    read_hmip(path, lang, NULL, \(page) {
      links <- page_links(page, "data-type=\"MetropolitanMajorArea\"")

      # A territory may have none: its list is there, and empty.
      listed <- stringr::str_detect(page, "MetropolitanMajorAreaContainer")
      if (nrow(links) == 0 && !listed) {
        page_changed("list of metropolitan areas")
      }
      tibble::tibble(
        id = link_attribute(links$tag, "data-id"), name = links$label
      )
    })
  }) |>
    dplyr::bind_rows() |>
    dplyr::distinct(.data$id, .keep_all = TRUE)
}

# The portal's number for a metropolitan area: the one with that name, or else
# the only one whose name holds it as whole words.
metro_id <- function(name, lang) {
  areas <- metro_areas(lang)
  if (stringr::str_detect(name, "^\\d+$")) {
    found <- areas[areas$id == name, ]
  } else {
    wanted <- spelling(name)
    names <- spelling(areas$name)
    found <- areas[names == wanted, ]
    if (nrow(found) == 0 && nzchar(wanted)) {
      within <- stringr::str_detect(
        paste0(" ", names, " "), stringr::fixed(paste0(" ", wanted, " "))
      )
      found <- areas[within, ]
    }
  }
  if (nrow(found) == 1) {
    return(found$id)
  }
  if (nrow(found) == 0) {
    maplestats_abort(paste0(
      "No province or metropolitan area named \"", name, "\" in CMHC's portal."
    ))
  }
  found <- found[order(found$name, method = "radix"), ]
  maplestats_abort(paste0(
    "\"", name, "\" matches more than one metropolitan area: ",
    paste0(found$id, " (", found$name, ")", collapse = "; "),
    ". Give one of these numbers as `geography`."
  ))
}

# A place as the portal's address parameters.
hmip_place <- function(arguments) {
  id <- arguments$geography_id
  if (arguments$geography_type == "MetropolitanMajorArea") {
    id <- metro_id(id, arguments$lang %||% "en")
  }
  list(GeographyType = arguments$geography_type, GeographyId = id)
}

# ---- Tables on offer ---------------------------------------------------------

cmhc_categories <- function(arguments) {
  place <- hmip_place(arguments)
  categories <- read_hmip(
    "TableMapChart", arguments$lang, place, read_categories
  )
  list(categories = categories)
}

read_categories <- function(page) {
  links <- page_links(page, "data-category-link=\"true\"")
  categories <- tibble::tibble(
    category_level_1 = link_parameter(links$tag, "categoryLevel1"),
    category_level_2 = link_parameter(links$tag, "categoryLevel2")
  ) |>
    dplyr::distinct() |>
    dplyr::filter(!is.na(.data$category_level_2))
  if (nrow(categories) == 0) {
    page_changed("list of series")
  }
  records(categories)
}

# The breakdowns of a table. The portal lists those of its columns under "By:"
# and those of its rows under "Display Options:".
cmhc_options <- function(arguments) {
  options <- read_hmip(
    "TableMapChart/TableCategory", arguments$lang,
    c(hmip_place(arguments), list(
      CategoryLevel1 = arguments$category_level_1,
      CategoryLevel2 = arguments$category_level_2
    )),
    read_options
  )
  list(field_options = options)
}

read_options <- function(page) {
  lists <- stringr::str_match_all(
    page, "<h4[^>]*>([^<]*)</h4>\\s*<ol\\b([^>]*)>([\\s\\S]*?)</ol>"
  )[[1]]
  options <- purrr::map(seq_len(nrow(lists)), \(i) {
    title <- spelling(html_text(lists[i, 2]))
    rows <- stringr::str_detect(lists[i, 3], "last-of-type") ||
      stringr::str_detect(title, "display|affichage")
    columns <- stringr::str_detect(title, "^(by|selon)")
    links <- page_links(lists[i, 4], "TableMatchingCriteria")
    tibble::tibble(
      label = links$label,
      column_field = link_parameter(links$tag, "ColumnField"),
      row_field = link_parameter(links$tag, "RowField"),
      breakdown = if (rows) "row" else if (columns) "column" else NA_character_
    )
  }) |>
    dplyr::bind_rows()
  if (nrow(options) == 0) {
    page_changed("breakdowns for this table")
  }
  options |>
    dplyr::filter(!is.na(.data$breakdown)) |>
    dplyr::distinct(
      .data$column_field, .data$row_field, .data$breakdown,
      .keep_all = TRUE
    ) |>
    records()
}

# ---- A table -----------------------------------------------------------------

# The table the portal finds for these names: its number, filters and editions.
hmip_table <- function(arguments, lang) {
  read_hmip(
    "TableMapChart/TableMatchingCriteria", lang,
    c(hmip_place(arguments), list(
      CategoryLevel1 = arguments$category_level_1,
      CategoryLevel2 = arguments$category_level_2,
      ColumnField = arguments$column_field,
      RowField = arguments$row_field
    )),
    read_model
  )
}

read_model <- function(page) {
  model <- stringr::str_match(page, "data-table-model=\"([^\"]*)\"")[[2]]
  table <- if (!is.na(model)) {
    jsonlite::fromJSON(html_text(model), simplifyVector = FALSE)
  }
  if (is.null(table[["TableId"]]) || is.null(table[["GeographyTypeId"]])) {
    maplestats_abort(paste(
      "CMHC's portal gave no table for this combination of names and place.",
      "It may also be down: try again later if the names are right."
    ))
  }
  table
}

# The filters the table offers, each with its values.
offered_filters <- function(table) {
  offered <- purrr::keep(table[["AvailableFilters"]], \(filter) {
    length(filter[["Item1"]]) > 0 && length(filter[["Item3"]]) > 0
  })
  rlang::set_names(
    purrr::map(offered, \(filter) as.character(unlist(filter[["Item3"]]))),
    purrr::map_chr(offered, "Item1")
  )
}

# The filters asked for as the table writes them: the start of a filter's name
# is enough, and case does not count.
chosen_filters <- function(asked, offered) {
  chosen <- purrr::imap(asked, \(value, key) {
    start <- paste0(spelling(key), " ")
    found <- names(offered)[
      startsWith(paste0(spelling(names(offered)), " "), start)
    ]
    if (!key %in% names(offered) && length(found) == 1) {
      key <- found
    }
    if (!key %in% names(offered)) {
      maplestats_abort(paste0(
        "`filters`: this table has no filter \"", key, "\". It has: ",
        paste0("\"", names(offered), "\"", collapse = ", "), "."
      ))
    }
    value <- as.character(value)
    values <- offered[[key]]
    same <- values[spelling(values) == spelling(value)]
    if (!value %in% values && length(same) == 1) {
      value <- same
    }
    if (!value %in% values) {
      maplestats_abort(paste0(
        "`filters`: \"", value, "\" is not a value of \"", key, "\". Use ",
        "one of: ", paste0("\"", values, "\"", collapse = ", "), "."
      ))
    }
    rlang::set_names(value, key)
  })
  unlist(unname(chosen))
}

# The form fields for a past edition of a table, the latest month of the year
# when none is given.
edition_fields <- function(table, year, month) {
  held <- purrr::keep(table[["AvailableTimePeriods"]], \(period) {
    (period[["Year"]] %||% 0) > 0 && (period[["Month"]] %||% 0) > 0
  })
  years <- purrr::map_dbl(held, "Year")
  months <- purrr::map_dbl(held, "Month")
  found <- months[years == year & months %in% (month %||% months)]
  if (length(found) == 0) {
    maplestats_abort(paste0(
      "CMHC's table has no edition for year = ", year,
      if (!is.null(month)) paste0(", month = ", month), "; it has ",
      if (year %in% years) {
        in_year <- sort(unique(months[years == year]))
        paste0("months ", paste(in_year, collapse = ", "), " of that year.")
      } else if (length(years) > 0) {
        paste0("years ", min(years), " to ", max(years), ".")
      } else {
        "no list of periods."
      }
    ))
  }
  list(
    ForTimePeriod.Year = as.character(year),
    ForTimePeriod.Month = as.character(max(found))
  )
}

cmhc_table <- function(arguments) {
  lang <- arguments$lang %||% "en"
  year <- arguments$year
  series <- arguments$row_field == "TIMESERIES"
  dated <- !is.null(year) || !is.null(arguments$month)
  if (dated && (is.null(year) || series)) {
    maplestats_abort(paste(
      "`year` (with a `month` if needed) picks an edition of a breakdown such",
      "as \"Provinces\". A time series holds every period: use",
      "filter(ref_date >= ) on it instead."
    ))
  }

  table <- hmip_table(arguments, lang)
  offered <- offered_filters(table)
  chosen <- chosen_filters(arguments$filters, offered)
  place <- hmip_place(arguments)
  form <- list(
    TableId = as.character(table$TableId),
    GeographyId = place$GeographyId,
    GeographyTypeId = as.character(table$GeographyTypeId),
    exportType = "csv"
  )
  at <- seq_along(chosen) - 1
  form[sprintf("AppliedFilters[%d].Key", at)] <- names(chosen)
  form[sprintf("AppliedFilters[%d].Value", at)] <- unname(chosen)
  if (!is.null(year)) {
    form <- c(form, edition_fields(table, year, arguments$month))
  }

  path <- "TableMapChart/ExportTable"
  lines <- export_lines(ask_hmip(path, lang, form = form))
  geography <- table[["GeograghyName"]] %||% ""
  rows <- export_rows(
    lines, lang,
    total = if (nzchar(geography)) geography else "Total",
    category = arguments$category_level_2
  )
  period <- export_period(lines[[2]])
  if (!is.null(year) && !grepl(year, period %||% "", fixed = TRUE)) {
    maplestats_abort(paste0(
      "CMHC's portal answered ", period %||% "no period", " when asked for ",
      year, "."
    ))
  }

  # The filters the portal applies when none is given: rows with apartments have
  # other rents than apartments alone, so the type goes with the figures.
  applied <- purrr::keep(table[["AppliedFilters"]], \(filter) {
    !is.null(filter[["Key"]]) && !is.null(filter[["Value"]])
  })
  defaults <- rlang::set_names(
    purrr::map_chr(applied, \(filter) as.character(filter[["Value"]])),
    purrr::map_chr(applied, "Key")
  )
  if (length(offered) > 0) {
    defaults <- defaults[names(defaults) %in% names(offered)]
  }
  filters <- c(defaults[!names(defaults) %in% names(chosen)], chosen)
  typed <- stringr::str_subset(names(filters), "^dwelling_type")
  dwelling <- if (length(typed) > 0) filters[[typed[[1]]]]

  coverage <- cmhc_coverage(table, arguments, lang)
  if (!is.null(coverage)) {
    rlang::inform(coverage, class = "maplestats_message")
  }
  list(
    rows = rows,
    geography_name = geography,
    dwelling_type = dwelling,
    citation = cmhc_citation(table, geography, period, dwelling, lang),
    provenance = publisher_provenance(
      "cmhc", paste0(cmhc_url, lang, "/", path), lang, cmhc_licence,
      coverage = coverage
    )
  )
}

# Which places a national or provincial construction table covers, from its own
# title, or NULL. For starts over time the portal picks its table by language:
# monthly and larger centres only in English, quarterly and all areas in French.
cmhc_coverage <- function(table, arguments, lang) {
  if (!arguments$geography_type %in% c("Country", "Province")) {
    return(NULL)
  }
  title <- spelling(table[["TableName"]] %||% "")
  series <- spelling(arguments$category_level_2)
  actual <- series %in%
    c("starts actual", "mises en chantier d habitations donnees reelles")
  starts <- actual ||
    series %in% c("starts saar", "mises en chantier d habitations dda")
  centres <- stringr::str_detect(
    title, "at least 10 000 people|au moins 10 000 habitants"
  )
  everywhere <- stringr::str_detect(
    title, "urbaines et regions rurales confondues"
  )
  other_table <- actual && arguments$column_field == "1" &&
    arguments$row_field == "TIMESERIES"
  words <- if (lang == "fr") {
    c(
      paste(
        "Ne couvre que les centres de 10 000 habitants ou plus, et non toutes",
        "les r\u00e9gions."
      ),
      paste(
        "Mises en chantier dans toutes les r\u00e9gions\u00a0: tableaux",
        "34-10-0158 (mensuel, d\u00e9saisonnalis\u00e9 au taux annuel) et",
        "34-10-0135 (trimestriel) de Statistique Canada."
      ),
      "Couvre toutes les r\u00e9gions, urbaines et rurales.",
      paste(
        "Le portail anglais de la SCHL (lang='en') r\u00e9pond \u00e0 cette",
        "demande par un autre tableau\u00a0: mensuel, centres de 10 000",
        "habitants ou plus."
      )
    )
  } else {
    c(
      "Covers centres of 10,000 people or more only, not all areas.",
      paste(
        "Starts in all areas: StatCan tables 34-10-0158 (monthly, seasonally",
        "adjusted at annual rates) and 34-10-0135 (quarterly)."
      ),
      "Covers all areas, urban and rural.",
      paste(
        "CMHC's French portal (lang='fr') answers this request with another",
        "table: quarterly, all areas."
      )
    )
  }
  said <- words[c(
    centres, centres && starts, !centres && everywhere, other_table
  )]
  if (length(said) > 0) paste(said, collapse = " ")
}

cmhc_citation <- function(table, geography, period, dwelling, lang) {
  words <- if (lang == "fr") {
    c(
      paste0(
        "Soci\u00e9t\u00e9 canadienne d'hypoth\u00e8ques et de logement ",
        "(SCHL), Portail de l'information sur le march\u00e9 de l'habitation"
      ),
      "tableau ", "type de logement\u00a0: ",
      "p\u00e9riode de r\u00e9f\u00e9rence non indiqu\u00e9e"
    )
  } else {
    c(
      paste0(
        "Canada Mortgage and Housing Corporation (CMHC), Housing Market ",
        "Information Portal"
      ),
      "table ", "dwelling type: ", "reference period not stated"
    )
  }
  parts <- c(
    words[[1]], paste0(words[[2]], table$TableId),
    stringr::str_trim(table[["TableName"]] %||% ""),
    if (!is.null(dwelling)) paste0(words[[3]], dwelling),
    geography, period %||% words[[4]]
  )
  paste0(paste(parts[nzchar(parts)], collapse = ", "), ".")
}

# ---- The export --------------------------------------------------------------

csv_cells <- function(line) {
  scan(
    text = paste0(line, "\n"), what = "", sep = ",", quote = "\"",
    quiet = TRUE, na.strings = character(), strip.white = FALSE
  )
}

# The export's lines: title, period and filters, header, rows, a blank line and
# notes. The portal writes Windows-1252, and answers a page when it is down.
export_lines <- function(response) {
  text <- httr2::resp_body_string(response, encoding = "WINDOWS-1252")
  lines <- stringr::str_split_1(text, "\r\n|\n|\r")
  page <- stringr::str_detect(
    stringr::str_sub(text, 1, 2048), "(?i)^\\s*<|<(html|!doctype|head|body)"
  )
  header <- if (!page && length(lines) >= 3) {
    lines <- label_column(lines)
    csv_cells(lines[[3]])
  }
  named <- nzchar(stringr::str_trim(header %||% ""))
  if (named[[1]] || !any(named)) {
    page_changed("table in its usual layout")
  }
  lines
}

# A table of one total row comes without the column of row names: add it, empty.
label_column <- function(lines) {
  header <- csv_cells(lines[[3]])
  last <- length(header)
  unnamed <- last > 0 && nzchar(stringr::str_trim(header[[1]])) &&
    !nzchar(stringr::str_trim(header[[last]])) &&
    stringr::str_detect(lines[[2]], period_pattern)
  end <- 2 + rows_until_blank(lines[-(1:2)])
  if (!unnamed || end < 4) {
    return(lines)
  }
  figures <- purrr::map_lgl(lines[4:end], \(line) {
    cells <- csv_cells(line)
    length(cells) == last &&
      stringr::str_detect(cells[[1]], "^([0-9.,]*[0-9][0-9.,]*|-|\\*\\*)$")
  })
  if (all(figures)) {
    lines[3:end] <- paste0(",", lines[3:end])
  }
  lines
}

rows_until_blank <- function(lines) {
  blank <- which(!stringr::str_detect(lines, "[^,\\s]"))
  if (length(blank) > 0) blank[[1]] - 1 else length(lines)
}

# "October 2025", "1990 to 2025", "T1 1990 a T3 2026" at the start of the line
# under the title; the filters follow.
period_pattern <- paste0(
  "(?i)^\\s*(?:([\\p{L}]+|[QT][1-4])\\s+)?(\\d{4})",
  "(?:\\s+(?:to|\u00e0)\\s+(?:([\\p{L}]+|[QT][1-4])\\s+)?(\\d{4}))?(?!\\d)"
)

export_period <- function(line) {
  found <- stringr::str_match(line, period_pattern)
  words <- spelling(found[c(2, 4)][!is.na(found[c(2, 4)])])
  quarters <- paste0(c("q", "t"), rep(1:4, each = 2))
  known <- c(tolower(month.name), french_months, quarters)
  if (!is.na(found[[1]]) && all(words %in% known)) {
    stringr::str_trim(found[[1]])
  }
}

# One record per row: list(period, values = list(name = list(value, flag))). A
# column followed by one without a name has its quality letter there.
export_rows <- function(lines, lang, total, category) {
  table <- lines[-(1:2)]
  cells <- purrr::map(table[seq_len(rows_until_blank(table))], csv_cells)
  header <- stringr::str_trim(cells[[1]])
  at <- which(nzchar(header))
  flagged <- at < length(header) & !nzchar(c(header, "")[at + 1])

  # CMHC's "-" is no units at all: zero in a count, but not a rent or rate of 0.
  measure <- "(?i)[$%]|\\bmonths\\b|\\bmois\\b"
  measured <- stringr::str_detect(category, measure) |
    stringr::str_detect(header[at], measure)

  purrr::map(cells[-1], \(row) {
    row <- stringr::str_trim(c(row, rep("", length(header)))[seq_along(header)])
    label <- if (nzchar(row[[1]])) row[[1]] else total
    flags <- ifelse(flagged, c(row, "")[at + 1], "")
    values <- purrr::pmap(
      list(row[at], flags, measured), read_cell,
      lang = lang
    )
    list(period = label, values = rlang::set_names(values, header[at]))
  })
}

read_cell <- function(text, flag, measure, lang) {
  flag <- if (nzchar(flag)) flag
  if (text %in% c("**", "++", "n/a") || (text == "-" && measure)) {
    return(list(value = NULL, flag = text))
  }
  if (text == "-") {
    return(list(value = 0, flag = flag))
  }
  if (!nzchar(text)) {
    return(list(value = NULL, flag = flag))
  }
  number <- if (lang == "fr") {
    text |>
      stringr::str_remove_all("[ \u00a0\u202f]") |>
      stringr::str_replace(stringr::fixed(","), ".")
  } else {
    stringr::str_remove_all(text, stringr::fixed(","))
  }
  value <- suppressWarnings(as.numeric(number))
  if (is.na(value)) {
    return(list(value = NULL, flag = flag %||% text))
  }
  list(value = value, flag = flag)
}
