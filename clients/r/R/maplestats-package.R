#' maplestats: client for the MapleStats MCP server
#'
#' Find data with [maple_search()] and [maple_members()], start a query with
#' [maple_table()],
#' [maple_series()], [maple_cmhc()], [maple_alberta()], [maple_quebec()] or
#' [maple_query()], narrow it with `dplyr`'s `filter()` and `slice_tail()`, and
#' run it with `collect()`. [maple_download()] gets a whole StatCan table.
#' [maple_citation()] and [maple_code()] cite and reproduce a result.
#' Underneath, [maple_search_tools()], [maple_get_data()], [maple_call_tool()]
#' and [maple_reproduce_code()] reach every tool of the server.
#'
#' @keywords internal
#' @importFrom rlang %||% .data
#' @importFrom dplyr collect filter slice_tail
"_PACKAGE"
