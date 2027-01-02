#' maplestats: Canadian open data as tibbles
#'
#' Find data with [maple_search()] and [maple_members()], start a query with
#' [maple_table()],
#' [maple_series()], [maple_cmhc()], [maple_alberta()], [maple_quebec()] or
#' [maple_query()], narrow it with `dplyr`'s `filter()` and `slice_tail()`, and
#' run it with `collect()`. [maple_download()] gets a whole StatCan table.
#' [maple_deflate()] puts a column in constant dollars.
#' [maple_citation()] and [maple_code()] cite and reproduce a result.
#'
#' # Where the data come from
#'
#' These go straight to the publisher and work when the MapleStats server is
#' down: [maple_table()] and [maple_members()] (Statistics Canada's Web Data
#' Service), [maple_series()] (the same, or the Bank of Canada's Valet API),
#' [maple_deflate()] (the Consumer Price Index from the same service),
#' [maple_download()] (Statistics Canada's file of the whole table) and
#' [maple_cmhc()] (CMHC's Housing Market Information Portal).
#'
#' Every other function that fetches something needs the server:
#' [maple_search()], [maple_query()], [maple_code()], [maple_alberta()],
#' [maple_quebec()], [maple_osfi()], [maple_ircc()], [maple_crtc()],
#' [maple_trade()], [maple_census()], [maple_climate()], [maple_worldbank()]
#' and [maple_oecd()].
#'
#' Underneath, [maple_search_tools()], [maple_plan_query()], [maple_get_data()],
#' [maple_call_tool()] and [maple_reproduce_code()] reach every tool of the
#' server, and need it too.
#'
#' @keywords internal
#' @importFrom rlang %||% .data
#' @importFrom dplyr collect filter slice_tail
"_PACKAGE"
