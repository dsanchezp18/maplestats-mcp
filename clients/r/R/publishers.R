# Requests that go straight to a publisher: Statistics Canada's Web Data Service
# (statcan.R), the Bank of Canada's Valet (valet.R) and CMHC's Housing Market
# Information Portal (cmhc.R). Each returns what the MapleStats tool of the same
# name returns, so the rest of the package reads both alike. The calls, limits
# and conventions are the server's own (src/maplestats_mcp/modules).

# Requests a second, and how many may go at once, as the server limits itself.
publishers <- list(
  statcan = list(name = "Statistics Canada", rate = 20, burst = 20),
  boc = list(name = "The Bank of Canada", rate = 10, burst = 10),
  cmhc = list(name = "CMHC", rate = 2, burst = 5)
)

# What was read from a publisher and changes rarely, by key.
the$read <- list()

# Requests each publisher may still get now.
the$turns <- list()

# Runs the publisher call that stands for a MapleStats tool.
call_publisher <- function(tool, arguments) {
  run <- switch(tool,
    wds_get_data_from_cube_coord = statcan_table,
    wds_get_data_from_vectors = ,
    wds_get_data_by_reference_period_range = statcan_vectors,
    boc_get_observations = boc_observations,
    cmhc_list_provinces = cmhc_provinces,
    cmhc_list_categories = cmhc_categories,
    cmhc_get_table_options = cmhc_options,
    cmhc_get_table_data = cmhc_table
  )

  plain_errors(run(arguments))
}

# purrr wraps an error raised inside map(): give the error itself.
plain_errors <- function(expr) {
  rlang::try_fetch(
    expr,
    purrr_error_indexed = \(error) {
      while (inherits(error, "purrr_error_indexed")) {
        error <- error$parent
      }
      rlang::cnd_signal(error)
    }
  )
}

# `read()`, kept for an hour: a table's last period moves on a release day.
remembered <- function(key, read) {
  kept <- the$read[[key]]
  if (is.null(kept) || Sys.time() - kept$at > as.difftime(1, units = "hours")) {
    kept <- list(at = Sys.time(), value = read())
    the$read[[key]] <- kept
  }
  kept$value
}

# Waits until the publisher's limit allows one more request.
wait_turn <- function(publisher) {
  limit <- publishers[[publisher]]
  now <- as.numeric(Sys.time())
  last <- the$turns[[publisher]] %||% list(at = now, left = limit$burst)
  left <- min(limit$burst, last$left + (now - last$at) * limit$rate)
  if (left < 1) {
    pause((1 - left) / limit$rate)
    now <- as.numeric(Sys.time())
    left <- 1
  }
  the$turns[[publisher]] <- list(at = now, left = left - 1)
}

# A page that only a person in a browser can pass, as the server recognises it
# (is_cloudflare_challenge() in shared/http.py).
challenged <- function(response) {
  status <- httr2::resp_status(response)
  if (!status %in% c(403, 429, 503)) {
    return(FALSE)
  }
  mitigated <- httr2::resp_header(response, "cf-mitigated") %||% ""
  if (tolower(mitigated) == "challenge") {
    return(TRUE)
  }
  page <- if (httr2::resp_has_body(response)) {
    httr2::resp_body_string(response, encoding = "UTF-8")
  }
  status == 403 && stringr::str_detect(
    page %||% "",
    paste0(
      "(?i)Just a moment|<title[^>]*>[^<]*",
      "(Security Check|V(\u00e9|&eacute;|e)rification de s)"
    )
  )
}

# The publisher's reply, asked up to three times when it is busy. `final` holds
# the statuses that are an answer, not a fault to wait out.
ask_publisher <- function(request, publisher, final = integer()) {
  name <- publishers[[publisher]]$name
  request <- request |>
    httr2::req_user_agent(paste0("maplestats-r/", package_version)) |>
    httr2::req_timeout(120) |>
    httr2::req_error(is_error = \(response) FALSE)

  for (try in 1:3) {
    wait_turn(publisher)
    response <- rlang::try_fetch(
      httr2::req_perform(request),
      httr2_failure = identity
    )
    unreached <- inherits(response, "httr2_failure")
    if (!unreached && challenged(response)) {
      maplestats_abort(
        paste0(
          name, " answered with a check that only a person in a browser can ",
          "pass (HTTP ", httr2::resp_status(response), "). This package does ",
          "not try to get past it: try again later or from another network."
        ),
        class = "maplestats_blocked",
        url = request$url
      )
    }
    status <- if (unreached) 0 else httr2::resp_status(response)
    busy <- setdiff(c(0, 429, 500, 502, 503, 504), final)
    if (!status %in% busy || try == 3) break
    asked <- if (unreached) NA else httr2::resp_retry_after(response)
    pause(max(2^(try - 1), min(asked, 30, na.rm = TRUE) * !is.na(asked)))
  }

  if (unreached) {
    maplestats_abort(
      paste0(
        "Could not reach ", httr2::url_parse(request$url)$hostname,
        ". Check the connection."
      ),
      parent = response
    )
  }
  if (status %in% busy) {
    maplestats_abort(paste0(
      name, " answered HTTP ", status, " three times. Try again shortly."
    ))
  }
  response
}

# A JSON body as a list, or NULL when it is something else.
reply_json <- function(response) {
  if (!httr2::resp_has_body(response)) {
    return(NULL)
  }
  rlang::try_fetch(
    httr2::resp_body_string(response, encoding = "UTF-8") |>
      jsonlite::fromJSON(simplifyVector = FALSE),
    error = \(error) NULL
  )
}

publisher_provenance <- function(source, url, lang, licence, ...) {
  purrr::compact(list(
    source = source,
    url = url,
    queried_at = format(Sys.time(), "%Y-%m-%dT%H:%M:%OS6Z", tz = "UTC"),
    lang = lang,
    licence = licence[[lang]],
    commercial_use = "allowed",
    ...
  ))
}
