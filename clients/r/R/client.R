# Talk to the MapleStats MCP endpoint over streamable HTTP, without an MCP SDK.
# Design: docs/clients.md in the maplestats-mcp repository.

default_url <- "https://mcp.maplestats.danielstats.io/mcp"
protocol_version <- "2025-06-18"
package_version <- "0.1.5"

# The server's own tools, called by name; every other tool goes through
# call_tool.
direct_tools <- c("search_tools", "plan_query", "call_tool")

the <- new.env(parent = emptyenv())

env_value <- function(name) {
  value <- Sys.getenv(name)
  if (nzchar(value)) value else NULL
}

#' Create a MapleStats client
#'
#' The client talks to the MapleStats server. Creating one sends nothing; the
#' session opens on the first call.
#'
#' @param url Server address. Defaults to `MAPLESTATS_URL`, else the hosted
#'   server.
#' @param token Bearer token, only for a self-hosted server started with
#'   `MAPLE_AUTH_TOKEN`. Defaults to `MAPLESTATS_TOKEN`.
#' @param timeout Seconds to wait for a reply. The hosted server lets a tool
#'   call run 230 s.
#' @return A client object (an environment holding the session).
#' @examples
#' maple_client()
#' maple_client(url = "http://127.0.0.1:8000/mcp", timeout = 60)
#' @export
maple_client <- function(url = NULL, token = NULL, timeout = 240) {
  client <- new.env(parent = emptyenv())
  client$url <- url %||% env_value("MAPLESTATS_URL") %||% default_url
  client$token <- token %||% env_value("MAPLESTATS_TOKEN")
  client$timeout <- timeout
  client$session <- NULL
  client$last_id <- 0L
  structure(client, class = "maplestats_client")
}

#' @export
print.maplestats_client <- function(x, ...) {
  status <- if (is.null(x$session)) "no session yet" else "session open"
  cat("<maplestats_client> ", x$url, " (", status, ")\n", sep = "")
  invisible(x)
}

#' The client the maple_ functions use by default
#'
#' Created on first use with [maple_client()] defaults.
#' @return A client object.
#' @examples
#' maple_default_client()
#' @export
maple_default_client <- function() {
  if (is.null(the$client)) {
    the$client <- maple_client()
  }
  the$client
}

pause <- function(seconds) {
  Sys.sleep(seconds)
}

maplestats_abort <- function(message, class = NULL, ...) {
  rlang::abort(message, class = c(class, "maplestats_error"), ...)
}

next_id <- function(client) {
  client$last_id <- client$last_id + 1L
  client$last_id
}

post_message <- function(client, body) {
  request <- httr2::request(client$url) |>
    httr2::req_headers(accept = "application/json, text/event-stream") |>
    httr2::req_user_agent(paste0("maplestats-r/", package_version)) |>
    httr2::req_body_json(body, auto_unbox = TRUE, null = "null") |>
    httr2::req_timeout(client$timeout) |>
    # curl repeats a redirected POST as a GET without its body unless it is told
    # to keep it: 3 is CURL_REDIR_POST_301 and CURL_REDIR_POST_302 together.

    httr2::req_options(postredir = 3L) |>
    httr2::req_error(is_error = \(response) FALSE)

  # The session headers exist only after initialize.
  if (!is.null(client$session)) {
    request <- request |>
      httr2::req_headers(
        `mcp-session-id` = client$session,
        `mcp-protocol-version` = protocol_version
      )
  }
  if (!is.null(client$token)) {
    request <- request |> httr2::req_auth_bearer_token(client$token)
  }

  # A busy server answers 503 before the call starts, so asking again is safe.
  for (wait in c(2, 5, 10, 0)) {
    response <- rlang::try_fetch(
      httr2::req_perform(request),
      httr2_failure = \(error) {
        maplestats_abort(
          paste0("Could not reach ", client$url, ". Check the connection."),
          parent = error
        )
      }
    )
    status <- httr2::resp_status(response)
    if (status != 503 || wait == 0) break
    pause(wait)
  }

  # The hosted server allows 180 requests a minute per client.
  if (status == 429) {
    retry <- httr2::resp_header(response, "retry-after")
    delay <- if (is.null(retry)) "in a minute" else paste("after", retry, "s")
    maplestats_abort(
      paste0("Rate limited by ", client$url, "; retry ", delay, "."),
      class = "maplestats_rate_limited",
      retry_after = suppressWarnings(as.numeric(retry %||% NA))
    )
  }
  response
}

check_status <- function(client, response) {
  status <- httr2::resp_status(response)
  if (status < 200 || status >= 300) {
    text <- if (httr2::resp_has_body(response)) {
      substr(httr2::resp_body_string(response), 1, 300)
    } else {
      ""
    }
    maplestats_abort(paste0("HTTP ", status, " from ", client$url, ": ", text))
  }
  invisible(response)
}

# A reply that is not the JSON-RPC message expected is this package's error.
parse_message <- function(response, request_id) {
  malformed <- function(error = NULL) {
    maplestats_abort(
      "The server's reply is not a valid JSON-RPC message.",
      parent = error
    )
  }
  message <- rlang::try_fetch(
    read_message(response, request_id),
    maplestats_error = \(error) rlang::zap(),
    error = \(error) malformed(error)
  )
  if (!is.list(message) || is.null(names(message))) {
    malformed()
  }
  message
}

# The JSON-RPC response in a JSON or server-sent-events body.
read_message <- function(response, request_id) {
  type <- httr2::resp_content_type(response)
  text <- httr2::resp_body_string(response)
  if (identical(type, "application/json")) {
    return(jsonlite::fromJSON(text, simplifyVector = FALSE))
  }

  # An event is its data: lines up to the next blank line.
  lines <- stringr::str_split_1(text, "\r?\n")
  event <- cumsum(lines == "")
  is_data <- stringr::str_starts(lines, "data:")
  data <- stringr::str_replace(lines[is_data], "^data: ?", "")
  messages <- split(data, event[is_data]) |>
    purrr::map(\(part) {
      jsonlite::fromJSON(paste(part, collapse = "\n"), simplifyVector = FALSE)
    })

  answer <- purrr::detect(messages, \(m) identical(m[["id"]], request_id))
  if (is.null(answer)) {
    maplestats_abort(
      paste0("No response to request ", request_id, " in the server's reply.")
    )
  }
  answer
}

open_session <- function(client) {
  client$session <- NULL
  id <- next_id(client)
  response <- post_message(client, list(
    jsonrpc = "2.0",
    id = id,
    method = "initialize",
    params = list(
      protocolVersion = protocol_version,
      capabilities = structure(list(), names = character()),
      clientInfo = list(name = "maplestats-r", version = package_version)
    )
  ))
  check_status(client, response)
  message <- parse_message(response, id)
  if (!is.null(message[["error"]])) {
    maplestats_abort(message[["error"]][["message"]] %||% "initialize failed")
  }
  client$session <- httr2::resp_header(response, "mcp-session-id")

  initialized <- list(jsonrpc = "2.0", method = "notifications/initialized")
  check_status(client, post_message(client, initialized))
  invisible(client)
}

rpc_request <- function(client, method, params) {
  if (is.null(client$session)) {
    open_session(client)
  }
  body <- list(
    jsonrpc = "2.0", id = next_id(client), method = method,
    params = params
  )
  response <- post_message(client, body)

  # The server drops idle sessions after 5 minutes: open a new one, once.
  if (httr2::resp_status(response) == 404 && !is.null(client$session)) {
    open_session(client)
    body$id <- next_id(client)
    response <- post_message(client, body)
  }

  check_status(client, response)
  message <- parse_message(response, body$id)
  if (!is.null(message[["error"]])) {
    maplestats_abort(
      message[["error"]][["message"]] %||% paste(method, "failed")
    )
  }
  message[["result"]]
}

# A tools/call result's value: structuredContent, unwrapped, or its text.
decode_result <- function(result) {
  text <- paste(purrr::map_chr(
    result[["content"]] %||% list(),
    \(block) block[["text"]] %||% ""
  ), collapse = " ")
  if (isTRUE(result[["isError"]])) {
    maplestats_abort(if (nzchar(text)) text else "The tool returned an error.")
  }

  structured <- result[["structuredContent"]]
  wrapped <- isTRUE(result[["_meta"]][["fastmcp"]][["wrap_result"]])
  only_result <- is_object(structured) &&
    identical(names(structured), "result")
  if (wrapped && only_result) {
    return(structured[["result"]])
  }
  if (!is.null(structured)) {
    return(structured)
  }
  tryCatch(
    jsonlite::fromJSON(text, simplifyVector = FALSE),
    error = \(e) text
  )
}

json_object <- function(x) {
  if (length(x) == 0) structure(list(), names = character()) else x
}

# What a server before 0.6.0 (call_tool) or before 2026-11-09 (search_tools)
# says of `detail`, word for word. Read from the v0.5.0 server called in
# memory: "Invalid input: boc_get_observations: detail is not a parameter of
# this tool; parameters: ..." (the list is the inner tool's, not call_tool's)
# and, with lang = "fr", "detail n'est pas un paramètre de cet outil". Nothing
# looser matches: a current server's invalid-arguments error for another
# argument quotes the tool's parameters, and a parameter named "details" or an
# error saying "unknown" or "unexpected" is not this refusal.
detail_refused <- paste0(
  "\\bdetail (?:is not a parameter of this tool",
  "|n['\u2019]est pas un param.tre de cet outil)"
)

# Whether the server refused `detail` as an argument it does not know. A server
# older than the compact search (before 2026-11-09) does this to search_tools,
# and one older than 0.6.0 (2026-11-18) to call_tool. Both answer in full
# anyway, so the call is repeated once without it. The error must say it in
# the old server's own words (see `detail_refused`): any other error that
# mentions "detail" is the tool's own, and repeating the call would only hide
# it.
rejects_detail <- function(error) {
  grepl(
    detail_refused,
    enc2utf8(conditionMessage(error)),
    perl = TRUE,
    ignore.case = TRUE
  )
}

# `detail` is call_tool's own argument, beside `name` and `arguments`. The
# server's default, "brief", writes a list of six or more rows as CSV text and
# cuts the provenance; "full" keeps the rows as objects. For the server's own
# tools (search_tools, plan_query) a `detail` that was given travels inside the
# arguments, where the tool reads it.
call_server_tool <- function(client, name, arguments, detail = NULL) {
  arguments <- json_object(arguments)
  if (name %in% direct_tools) {
    if (!is.null(detail)) {
      arguments$detail <- detail
    }
    params <- list(name = name, arguments = arguments)
    return(decode_result(rpc_request(client, "tools/call", params)))
  }

  params <- list(
    name = "call_tool",
    arguments = list(
      name = name,
      arguments = arguments,
      detail = detail %||% "full"
    )
  )
  tryCatch(
    decode_result(rpc_request(client, "tools/call", params)),
    maplestats_error = function(error) {
      if (!rejects_detail(error)) {
        stop(error)
      }

      # A server that does not know `detail` answers in full without it.
      params$arguments$detail <- NULL
      decode_result(rpc_request(client, "tools/call", params))
    }
  )
}

#' Search the server's tools
#'
#' Needs the MapleStats server.
#'
#' @param query What you need, in plain English or French, e.g.
#'   `"Calgary rent index"`.
#' @param client A client from [maple_client()].
#' @param detail `"full"` (the default) for each tool's whole description
#'   and input schema, or `"brief"` for a one-line description and the
#'   one-line argument signature.
#' @return A tibble with one row per tool, best match first: `name`,
#'   `description`, `arguments` (the one-line signature, `NA` with
#'   `detail = "full"`) and `input_schema` (JSON text, `NA` with
#'   `detail = "brief"`).
#' @examplesIf interactive()
#' maple_search_tools("bank of canada exchange rate")
#' @export
maple_search_tools <- function(query,
                               client = maple_default_client(),
                               detail = "full") {
  found <- tryCatch(
    call_server_tool(
      client,
      "search_tools",
      list(query = query, detail = detail)
    ),
    maplestats_error = function(error) {
      if (!rejects_detail(error)) {
        stop(error)
      }
      call_server_tool(client, "search_tools", list(query = query))
    }
  )
  tools <- if (is_record_list(found)) found else list()

  tibble::tibble(
    name = purrr::map_chr(tools, \(t) t[["name"]] %||% ""),
    description = purrr::map_chr(tools, \(t) t[["description"]] %||% ""),
    arguments = purrr::map_chr(tools, \(t) t[["arguments"]] %||% NA_character_),
    input_schema = purrr::map_chr(tools, \(t) {
      if (is.null(t[["inputSchema"]])) {
        return(NA_character_)
      }
      jsonlite::toJSON(
        t[["inputSchema"]],
        auto_unbox = TRUE, null = "null", digits = NA
      ) |>
        as.character()
    })
  )
}

#' Plan a question that may need several sources
#'
#' Needs the MapleStats server.
#'
#' @param question The question, in English or French.
#' @param lang `"en"` or `"fr"`.
#' @param client A client from [maple_client()].
#' @return The plan as a list: topics, the tools to call in order, caveats.
#' @examplesIf interactive()
#' plan <- maple_plan_query("How has rent in Calgary changed against wages?")
#' str(plan$topics, max.level = 2)
#' @export
maple_plan_query <- function(question, lang = "en",
                             client = maple_default_client()) {
  call_server_tool(client, "plan_query", list(question = question, lang = lang))
}

# The tool's name and its arguments. R gives `tool = ` to the parameter of that
# name, so for a tool with an argument called `tool` the name, written first,
# arrives among the arguments, as the only unnamed one.
split_call <- function(tool, arguments) {
  unnamed <- which(rlang::names2(arguments) == "")
  named_first <- length(unnamed) == 1 &&
    rlang::is_string(arguments[[unnamed[1]]])
  if (!named_first) {
    return(list(tool = tool, arguments = arguments))
  }
  list(
    tool = arguments[[unnamed]],
    arguments = c(list(tool = tool), arguments[-unnamed])
  )
}

#' Call a tool and return its raw result
#'
#' Needs the MapleStats server.
#'
#' Arguments are sent as JSON. A vector of length one becomes a JSON scalar;
#' wrap it in `I()` when the tool expects an array, e.g.
#' `series_names = I("FXUSDCAD")`.
#'
#' @param tool Tool name, as [maple_search_tools()] returns it.
#'   Give it first and
#'   unnamed when the tool has an argument called `tool` itself:
#'   `maple_call_tool("feedback_draft_issue", tool = "boc_get_observations")`.
#' @param ... The tool's arguments, by name.
#' @param detail `NULL` (the default) or `"full"` for every field, the whole
#'   provenance and each list of rows as objects, or `"brief"` for the server's
#'   compact answer: a list of six or more rows is one CSV text block
#'   (`format`, `rows`, `csv`) and the provenance is cut to what a citation
#'   needs. A server older than 0.6.0 answers in full either way. For the
#'   server's own tools (`search_tools`, `plan_query`) a `detail` you pass goes
#'   to the tool as one of its arguments.
#' @param client A client from [maple_client()].
#' @return The result as a list, provenance included.
#' @examplesIf interactive()
#' result <- maple_call_tool(
#'   "boc_get_observations",
#'   series_names = I("FXUSDCAD"),
#'   recent = 5
#' )
#' str(result, max.level = 1)
#' @export
maple_call_tool <- function(tool,
                            ...,
                            detail = NULL,
                            client = maple_default_client()) {
  call <- split_call(tool, list(...))
  call_server_tool(client, call$tool, call$arguments, detail)
}

#' Call a tool and return its rows as a tibble
#'
#' Needs the MapleStats server.
#'
#' The rows are the result's largest list of objects; a series' observations
#' become one row each, carrying the series' fields. Nested fields become
#' `parent_child` columns and names are cleaned to snake_case. Values keep
#' their JSON types: dates stay text. The server is always asked for
#' `detail = "full"`: a brief result writes six or more rows as CSV text, which
#' cannot be read as rows, so the tibble has every field the server sends.
#' Warns once (class `maplestats_warning`) when the server could not return some
#' of the series, cut the rows, stopped before the end of the source, or
#' returned no rows and says why. A tool's standing limits do not warn: read
#' them in `attr(x, "provenance")$limits`.
#'
#' With a tool's `transform` or `frequency`, the values computed are in
#' `transformed_value` (the Bank's: `transformed_<series code>`); `value` stays
#' as published.
#'
#' @inheritParams maple_call_tool
#' @return A tibble with attributes `citation` (character), `provenance`,
#'   `left_out` (fields of the result beside the rows), `tool` and
#'   `arguments`. Rows with a `ref_date` also get `date`, the same day as a
#'   `Date`, unless they have a `date` of their own.
#' @examplesIf interactive()
#' rates <- maple_get_data(
#'   "boc_get_observations",
#'   series_names = I("FXUSDCAD"),
#'   recent = 5
#' )
#' attr(rates, "citation")
#' @export
maple_get_data <- function(tool, ..., client = maple_default_client()) {
  call <- split_call(tool, list(...))
  add_date(get_rows(call$tool, call$arguments, client))
}

# maple_get_data() with the arguments already in a list, as a query has them.
get_rows <- function(tool, arguments, client) {
  call <- list(tool = tool, arguments = arguments)

  # Notes the server states once for several items are written back in.
  payload <- call_server_tool(client, call$tool, call$arguments, "full") |>
    resolve_shared_notes() |>
    with_computed_values()
  tidy <- rows_and_left_out(payload)
  warning <- warning_text(payload, empty = length(tidy$rows) == 0)
  if (!is.null(warning)) {
    rlang::warn(paste0(call$tool, ": ", warning), class = "maplestats_warning")
  }
  repeated <- repeated_text(payload)
  if (!is.null(repeated)) {
    rlang::warn(paste0(call$tool, ": ", repeated), class = "maplestats_warning")
  }

  data <- rows_to_tibble(tidy$rows, column_names(payload, tidy$rows))
  attr(data, "citation") <- result_citation(payload)
  attr(data, "provenance") <- result_provenance(payload)
  attr(data, "left_out") <- tidy$left_out
  attr(data, "tool") <- call$tool
  attr(data, "arguments") <- call$arguments
  data
}

#' Get a script that fetches the same data straight from the publisher
#'
#' Needs the MapleStats server, which writes the script.
#'
#' @param tool Tool name.
#' @param arguments The tool's arguments, as a named list.
#' @param language `"r"`, `"python"`, `"stata"`, `"julia"`, `"sas"`,
#'   `"spss"`, `"matlab"`, `"excel"` or `"all"`. Not every tool has every
#'   language: `scripts` is then empty or shorter, and `notes` says why.
#' @param lang `"en"` or `"fr"` for the notes.
#' @param client A client from [maple_client()].
#' @return The server's result: `scripts` (language, code, packages),
#'   `source_url`, `method` and `notes`.
#' @examplesIf interactive()
#' code <- maple_reproduce_code(
#'   "boc_get_observations",
#'   list(series_names = I("FXUSDCAD"), recent = 5)
#' )
#' cat(code$scripts[[1]]$code)
#' @export
maple_reproduce_code <- function(tool, arguments, language = "r", lang = "en",
                                 client = maple_default_client()) {
  call_server_tool(client, "reproduce_code", list(
    tool_name = tool,
    arguments = json_object(arguments),
    language = language,
    lang = lang
  ))
}
