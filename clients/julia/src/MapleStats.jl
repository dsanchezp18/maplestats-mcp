"""
    MapleStats

Client for the MapleStats MCP server: Canadian open data with citations.

```julia
using MapleStats
maple_series("FXUSDCAD") |> q -> last(q, 5) |> DataFrame
search_tools("unemployment rate Alberta")
df = get_data("boc_get_observations"; series_names=["FXUSDCAD"], recent=5)
metadata(df, "citation")
```
"""
module MapleStats

using DataFrames:
    DataFrames,
    DataFrame,
    Not,
    nrow,
    rename!,
    select!,
    insertcols!,
    metadata,
    metadata!,
    metadatakeys
using Dates: Date, Day, Month, lastdayofmonth, today, unix2datetime
using HTTP: HTTP
using JSON3: JSON3
using p7zip_jll: p7zip
using Unicode: Unicode

export Client, MapleStatsError
export search_tools, plan_query, call_tool, get_data, reproduce_code, default_client
export metadata, DataFrame
export maple_search, maple_table, maple_series, maple_query
export maple_cmhc, maple_alberta, maple_quebec
export maple_osfi, maple_ircc, maple_crtc
export maple_trade, maple_census, maple_climate, maple_worldbank, maple_oecd
export maple_citation, maple_code, maple_download, Query, MapleTable

include("tidy.jl")
include("client.jl")
include("grammar.jl")
include("sources.jl")
include("federal.jl")
include("research.jl")
include("download.jl")

end
