# OSFI financial returns, IRCC monthly tables and CRTC market tables, as in the R and
# Python packages. Which rows are asked of the server is worked out from `filter` and
# `last`; the rest is applied to the rows after they come.

"""
    maple_osfi(return_id; data_point = nothing, institution = nothing, lang = "en", client)

Start a query for an OSFI financial return of banks or insurers: rows by period,
institution and data point. OSFI publishes some periods twice under different labels
(banks:M4 in late 2017); a query warns when it has them.
With `institution="all"`, `last` keeps the latest periods of each institution, closed
ones too; the history is read a year a request, which takes about a minute. `return_id` is such as `"banks:M4"`, or the `id` of an
`"osfi"` row of [`maple_search`](@ref). Find a data point's address with
`maple_query("osfi_search_data_points"; return_id="banks:M4", query="total assets")`.
`institution` is a name or OSFI Id, or `"all"`; `nothing` is the industry total.
`filter` also takes `data_point` and `institution`.

OSFI's files state no unit, and the newest month of an industry total can be badly
incomplete: each query warns of both. Monthly returns give `ref_date` as a `Date`;
quarterly returns have fiscal quarters only, such as `"2026-Q1"`.

```julia
maple_osfi("banks:M4"; data_point="0488") |> q -> last(q, 12) |> DataFrame
```
"""
function maple_osfi(
    return_id::AbstractString;
    data_point=nothing,
    institution=nothing,
    lang="en",
    client::Client=default_client(),
)
    arguments = Dict{String,Any}("return_id" => String(return_id))
    data_point === nothing || (arguments["data_point"] = vcat(data_point))
    institution === nothing || (arguments["institution"] = String(institution))
    return new_query(:osfi, "osfi_get_data", arguments, client, lang)
end

"""
    maple_ircc(table; group_by = nothing, period = nothing, filters = Dict(), lang = "en", client)

Start a query for an IRCC monthly immigration table: one row per period and group.
`table` is a table id, or the `id` of an `"ircc_monthly"` row of
[`maple_search`](@ref). `group_by` are the dimensions to keep, the others being
summed over (`String[]` gives one total per period, `nothing` keeps them all);
`period` is `"month"`, `"quarter"` or `"year"`. A condition with one value on a
dimension and the years of a condition on `ref_date` are done by the server.

IRCC suppresses counts from 1 to 4: `value` counts them as 0 and `suppressed_cells`
says how many. `ref_date` is the first day of the month, quarter or year.

One reply holds a few hundred rows (about 600) and a query reads older ones a whole
year at a time, so a single year must fit in one reply. With a table of many
dimensions, give `group_by`, a condition on a dimension or `period="year"`; a year
alone may still be too big. The year-end (December 31) tables hold `"Total"` rows
beside their parts: filter them out before summing, or drop that dimension with
`group_by`, so IRCC's own total is used.

```julia
maple_ircc("ODP-PR-PT_IMMCAT"; group_by=String[], period="year") |>
    filter("province_territory" => "Alberta") |>
    filter("ref_date" => >=("2020")) |>
    DataFrame
```
"""
function maple_ircc(
    table::AbstractString;
    group_by=nothing,
    period=nothing,
    filters=Dict{String,Any}(),
    lang="en",
    client::Client=default_client(),
)
    arguments = Dict{String,Any}("table" => String(table))
    group_by === nothing ||
        (arguments["group_by"] = String[string(g) for g in vcat(group_by)])
    period === nothing || (arguments["period"] = String(period))
    isempty(filters) || (arguments["filters"] = as_arguments(pairs(filters)))
    return new_query(:ircc, "ircc_monthly_query", arguments, client, lang)
end

"""
    maple_crtc(table; sector = nothing, series = nothing, lang = "en", client)

Start a query for one table of the CRTC's mobile or fixed Internet sector workbooks:
one row per year and series. `table` is a tab such as `"MB-F12"`, or the `id` of a
`"telecom"` row of [`maple_search`](@ref). `sector` is `"mobile"` or `"internet"`;
`nothing` reads it from the tab's name (`N-` tabs are Internet). `series` keeps the
rows whose label holds these words. `ref_date` is 1 January of the year.

```julia
maple_crtc("MB-F12") |> q -> last(q, 5) |> DataFrame
```
"""
function maple_crtc(
    table::AbstractString;
    sector=nothing,
    series=nothing,
    lang="en",
    client::Client=default_client(),
)
    arguments = Dict{String,Any}("table" => String(table))
    sector === nothing || (arguments["sector"] = String(sector))
    series === nothing || (arguments["series"] = String(series))
    return new_query(:crtc, "telecom_get_market_table", arguments, client, lang)
end

const FEDERAL_KINDS = (:osfi, :ircc, :crtc, :trade, :census, :climate, :worldbank, :oecd)

# IRCC's columns that are not dimensions.
const IRCC_MEASURES = ("ref_date", "value", "cells", "suppressed_cells")

"""The strings a condition keeps a column to, or `nothing`."""
function kept_values(condition)
    condition isa AbstractString && return [String(condition)]
    values = if condition isa Union{AbstractVector,AbstractSet}
        collect(condition)
    elseif condition isa Tuple
        collect(condition)
    elseif condition isa Base.Fix2{typeof(==)}
        [condition.x]
    elseif condition isa Base.Fix2{typeof(in)}
        collect(condition.x)
    else
        return nothing
    end
    all(v -> v isa AbstractString, values) || return nothing
    return unique(String.(values))
end

"""Whether the server can select these rows itself."""
function sendable(q::Query, column, values)
    if q.kind == :trade
        return column in ("hs_code", "partner", "province") && !haskey(q.arguments, column)
    elseif q.kind == :census
        column in ("geo", "geography") && return !haskey(q.arguments, "geography")
        return column == "characteristic_code" && !haskey(q.arguments, "characteristic")
    end
    if q.kind == :osfi
        column == "data_point" && return !haskey(q.arguments, "data_point")
        column == "institution" && return get(q.arguments, "institution", "all") == "all"
        return false
    end
    return q.kind == :ircc &&
           length(values) == 1 &&
           !(column in IRCC_MEASURES) &&
           !haskey(get(q.arguments, "filters", Dict()), column)
end

as_text(value::Integer) = string(value)
as_text(values::Union{AbstractVector,AbstractSet,Tuple}) = map(as_text, collect(values))
as_text(other) = other

"""What the server is asked to select, the period range, `last`, and the steps left."""
function federal_steps(q::Query)
    chosen = Dict{String,Vector{String}}()
    steps = Pair{String,Any}[]
    start = stop = latest = nothing
    tailed = false
    for (name, condition) in q.conditions
        if condition isa Latest
            tailed || !isempty(steps) || (latest = condition.n)
            tailed = true
        elseif name != "" && !(condition isa Columnwise)
            column = clean_name(name)
            # Characteristic numbers are text in the rows.
            if q.kind == :census && column == "characteristic_code"
                condition = as_text(condition)
            end
            values = kept_values(condition)
            if values !== nothing && !haskey(chosen, column) && sendable(q, column, values)
                chosen[column] = values
                continue
            end
            range = is_period(column) && !tailed ? bounds(condition) : nothing
            if range !== nothing
                low, high = range
                if low !== nothing
                    low = as_day(low, false)
                    start = start === nothing ? low : max(start, low)
                end
                if high !== nothing
                    high = as_day(high, true)
                    stop = stop === nothing ? high : min(stop, high)
                end
            end
        end
        push!(steps, name => condition)
    end
    return (; chosen, start, stop, latest, steps)
end

"""A day as the quarter that holds it."""
day_quarter(day) = "$(day[1:4])-Q$((parse(Int, day[6:7]) + 2) ÷ 3)"

"""One argument set per request, and the steps left to apply to the rows."""
function federal_plan(q::Query)
    plan = federal_steps(q)
    lang = get(q.arguments, "lang", "en") == "fr" ? "fr" : nothing
    compact(entries) = Dict{String,Any}(k => v for (k, v) in entries if v !== nothing)
    start, stop = plan.start, plan.stop
    year(day) = day === nothing ? nothing : parse(Int, day[1:4])
    asked = q.arguments
    requests = if q.kind == :osfi
        points = get(plan.chosen, "data_point", get(asked, "data_point", String[]))
        isempty(points) && throw(
            MapleStatsError(
                "Give data_point, or filter on data_point. Find addresses with " *
                "maple_query(\"osfi_search_data_points\"; return_id=" *
                "\"$(asked["return_id"])\", query=\"total assets\").",
            ),
        )
        given = local_institution(q) ? "all" : nothing
        institutions = get(plan.chosen, "institution", [get(asked, "institution", given)])
        length(points) * length(institutions) > MAX_SERIES && throw(
            MapleStatsError("That is more series than a query fetches; narrow it.")
        )

        # A quarterly return takes fiscal quarters, not days.
        if start !== nothing || stop !== nothing
            listed = call_server_tool(q.client, "osfi_list_returns", Dict{String,Any}())
            wanted = uppercase(asked["return_id"])
            if any(
                r -> uppercase(r.return_id) == wanted && r.frequency == "quarterly",
                listed.returns,
            )
                start = start === nothing ? nothing : day_quarter(start)
                stop = stop === nothing ? nothing : day_quarter(stop)
            end
        end
        bounded = start !== nothing || stop !== nothing
        # latest_n counts the periods of the whole request, so for every institution
        # the history is read and the latest of each is cut here.
        latest = bounded || any(every_institution, institutions) ? nothing : plan.latest
        # One request per series, so that latest_n counts the periods of each.
        [
            compact((
                "return_id" => asked["return_id"],
                "data_point" => point,
                "institution" => who,
                "latest_n" => latest,
                "start" => start,
                "end" => stop,
                "lang" => lang,
            )) for who in institutions for point in points
        ]
    elseif q.kind == :ircc
        filters = merge(
            Dict{String,Any}(get(asked, "filters", Dict())),
            Dict{String,Any}(k => only(v) for (k, v) in plan.chosen),
        )
        [
            compact((
                "table_id" => asked["table"],
                "filters" => isempty(filters) ? nothing : filters,
                "group_by" => get(asked, "group_by", nothing),
                "period" => get(asked, "period", nothing),
                "year_from" => year(start),
                "year_to" => year(stop),
                "sort" => "period",
                "limit" => 5000,
                "lang" => lang,
            )),
        ]
    elseif q.kind in RESEARCH_KINDS
        research_requests(q, plan)
    else
        internet = startswith(uppercase(asked["table"]), "N-")
        [
            compact((
                "table" => asked["table"],
                "sector" => get(asked, "sector", internet ? "internet" : "mobile"),
                "series" => get(asked, "series", nothing),
                "from_year" => year(start),
                "to_year" => year(stop),
                "lang" => lang,
            )),
        ]
    end
    return requests, plan.steps
end

"""A reply that left rows out is never passed on."""
function refuse_trimmed(payload, tool)
    limits = string(something(get_key(result_provenance(payload), "limits"), ""))
    occursin(CUT_WORDS, limits) && throw(
        MapleStatsError(
            "$(tool) could not return all the rows asked for: $(limits) " *
            "Narrow the query with filter or last.",
        ),
    )
    return nothing
end

"""A JSON field of each row, `missing` where the row has none."""
function field(rows, name)
    return identity.([something(get(row, Symbol(name), nothing), missing) for row in rows])
end

function number(rows, name)
    return Union{Missing,Float64}[
        something(get(row, Symbol(name), nothing), missing) for row in rows
    ]
end

every_institution(who) = who !== nothing && lowercase(who) == "all"

"""Whether a condition tests the institution in some way the server cannot."""
function local_institution(q::Query)
    return any(q.conditions) do (name, condition)
        return name != "" &&
               clean_name(name) == "institution" &&
               kept_values(condition) === nothing
    end
end

"""Whether a request needs the history of every institution."""
function whole_history(q::Query, arguments)
    return every_institution(get(arguments, "institution", nothing)) &&
           !haskey(arguments, "start") &&
           !haskey(arguments, "end") &&
           (local_institution(q) || any(c -> last(c) isa Latest, q.conditions))
end

"""One OSFI reply, refused when it left rows out."""
function osfi_reply(q::Query, arguments)
    payload = call_server_tool(q.client, q.tool, arguments)
    refuse_trimmed(payload, q.tool)
    return payload
end

"""Every row of a data point, a calendar year a request, from the newest year back."""
function osfi_history(q::Query, arguments)
    probe = merge(arguments, Dict{String,Any}("latest_n" => 1))
    newest = String(first(osfi_reply(q, probe).rows).ref_date)
    low, high = occursin("Q", newest) ? ("-Q1", "-Q4") : ("-01", "-12")
    payloads = Any[]
    for year in parse(Int, newest[1:4]):-1:1900
        bounds = Dict{String,Any}("start" => "$(year)$(low)", "end" => "$(year)$(high)")
        payload = try
            osfi_reply(q, merge(arguments, bounds))
        catch error
            # The first year with no rows is before the data begins.
            error isa MapleStatsError && occursin(
                r"no (rows|periods) in|aucune (ligne|période)",
                sprint(showerror, error),
            ) || rethrow()
            break
        end
        pushfirst!(payloads, payload)
    end
    return payloads
end

function fetch_osfi(q::Query, requests)
    payloads = reduce(
        vcat,
        [
            whole_history(q, a) ? osfi_history(q, a) : Any[osfi_reply(q, a)] for
            a in requests
        ],
    )
    rows = [row for payload in payloads for row in payload.rows]
    frame = DataFrame(
        "ref_date" => field(rows, "ref_date"),
        "institution" => field(rows, "institution"),
        "data_point" => field(rows, "data_point"),
        "label" => field(rows, "label"),
        "value" => number(rows, "value"),
    )
    frame[!, ".series"] = string.(frame.institution, " ", frame.data_point)

    keys = frame[!, ["ref_date", "institution", "data_point"]]
    twice = sort(unique(string.(keys.ref_date[DataFrames.nonunique(keys)])))
    isempty(twice) ||
        @warn "$(length(twice)) period(s) have two or more rows for one institution " *
            "and data point, under different labels, as OSFI publishes them " *
            "($(join(first(twice, 3), ", "))): pick by label before summing or plotting."

    # No unit, and the newest period of a total can be incomplete.
    notes = unique([
        "$(get_key(result_provenance(p), "coverage")) ($(p.period_basis))" for p in payloads
    ])
    @warn join(notes, " ")
    return frame, payloads, join(notes, " "), nothing
end

"""The first day of "2024-03", "2024-Q1" or "2024"."""
function period_start(period)
    ismissing(period) && return missing
    day = as_day(String(period), false)
    return length(day) == 10 ? day : day * "-01-01"
end

"""
A quarter or year row is the total of all its months, so a bound on `ref_date` that
keeps only some of them would pass a whole total off as part of it.
"""
function refuse_partial(frame::DataFrame, period, steps)
    months = get(Dict("year" => 12, "quarter" => 3), period, nothing)
    (months === nothing || !("ref_date" in names(frame)) || nrow(frame) == 0) &&
        return nothing
    numbered = copy(frame)
    numbered[!, ".row"] = 1:nrow(frame)

    # Every condition is tried with `ref_date` moved to each month of its period.
    for step in steps
        last(step) isa Latest && continue
        kept = map(0:(months - 1)) do by
            moved = copy(numbered)
            moved[!, "ref_date"] = map(moved.ref_date) do day
                ismissing(day) ? day : string(Date(day) + Month(by))
            end
            apply_steps(moved, [step])[!, ".row"]
        end
        allequal(kept) || throw(
            MapleStatsError(
                "A condition keeps only part of a $(period), and each row is the " *
                "total of all of it. Use period=\"month\", or bounds on whole " *
                "periods.",
            ),
        )
    end
    return nothing
end

# The server sends at most 5,000 rows, the newest ones: older years are asked for
# again until every matching row is in.
function fetch_ircc(q::Query, requests)
    arguments = only(requests)
    pages = Any[]
    rows = Any[]
    while true
        payload = call_server_tool(q.client, q.tool, arguments)
        push!(pages, payload)
        got = collect(payload.rows)
        if payload.total_matched <= length(got)
            prepend!(rows, got)
            break
        end
        years = [first(string(something(row.period, "")), 4) for row in got]
        oldest = minimum(years)
        later = got[years .> oldest]
        if "" in years || isempty(later) || length(pages) >= MAX_PAGES
            throw(
                MapleStatsError(
                    "$(payload.total_matched) rows match, more than one call returns. " *
                    "Narrow it with filter on a dimension, fewer group_by dimensions " *
                    "or period=\"year\".",
                ),
            )
        end
        prepend!(rows, later)
        arguments = merge(arguments, Dict{String,Any}("year_to" => parse(Int, oldest)))
    end

    periods = field(rows, "period")
    frame = DataFrame("ref_date" => identity.(period_start.(periods)))
    keys = unique([string(k) for row in rows for k in Base.keys(row.dimensions)])
    for key in keys
        frame[!, key] =
            identity.([
                something(get(row.dimensions, Symbol(key), nothing), missing) for
                row in rows
            ])
    end
    frame[!, "value"] = number(rows, "value")
    frame[!, "cells"] = identity.(field(rows, "cells"))
    frame[!, "suppressed_cells"] = identity.(field(rows, "suppressed_cells"))
    frame[!, ".series"] = [
        join((string(row[k]) for k in keys), " ") for row in eachrow(frame)
    ]
    !isempty(periods) && all(ismissing, periods) && select!(frame, Not("ref_date"))

    # A quarter or year summed from fewer months reads as a drop.
    note = string(first(pages).note)
    partial = match(
        r"(Partial periods?|Périodes? partielles?)[\s\S]*?(with no counts\.|sans effectif\.)",
        note,
    )
    partial === nothing || @warn partial.match
    totals, _ = rows_and_left_out(Dict("rows" => first(pages).published_totals))
    return frame, pages, note, rows_to_frame(totals)
end

function fetch_crtc(q::Query, requests)
    payload = call_server_tool(q.client, q.tool, only(requests))
    refuse_trimmed(payload, q.tool)
    rows = collect(payload.observations)
    frame = DataFrame(
        "ref_date" => ["$(row.year)-01-01" for row in rows],
        "block" => field(rows, "block"),
        "series" => field(rows, "series"),
        "qualifier" => field(rows, "qualifier"),
        "value" => number(rows, "value"),
        "as_published" => field(rows, "as_published"),
        "mobile_phone_only" => Bool[row.mobile_phone_only for row in rows],
    )
    frame[!, ".series"] = string.(frame.block, " ", frame.series, " ", frame.qualifier)

    # Years that do not compare, and shares written as fractions.
    note = string(something(get_key(result_provenance(payload), "limits"), ""))
    isempty(note) || @info note
    return frame, [payload], note, nothing
end

function run_federal(q::Query)
    requests, steps = federal_plan(q)
    fetch = (;
        osfi=fetch_osfi,
        ircc=fetch_ircc,
        crtc=fetch_crtc,
        trade=fetch_trade,
        census=fetch_census,
        climate=fetch_climate,
        worldbank=fetch_countries,
        oecd=fetch_countries,
    )[q.kind]
    frame, payloads, note, totals = fetch(q, requests)

    q.kind == :ircc && refuse_partial(frame, get_key(first(payloads), "period"), steps)
    q.kind == :trade && refuse_partial(frame, q.arguments["period"], steps)

    data = frame
    for step in steps
        nrow(data) == 0 && break
        data = if last(step) isa Latest
            last_rows(data, last(step).n)
        else
            apply_steps(data, [step])
        end
    end
    data = data === frame ? copy(frame) : data
    ".series" in names(data) && select!(data, Not(".series"))

    cited = String[]
    foreach(p -> union!(cited, result_citation(p)), payloads)
    metadata!(data, "citation", cited; style=:note)
    metadata!(data, "provenance", result_provenance(first(payloads)); style=:note)
    metadata!(data, "tool", q.tool; style=:note)
    metadata!(data, "arguments", first(requests); style=:note)
    several =
        length(requests) > 1 || length(payloads) > 1 || whole_history(q, first(requests))
    several && metadata!(data, "several_requests", true; style=:note)
    metadata!(data, "note", note; style=:note)
    totals === nothing || metadata!(data, "published_totals", totals; style=:note)
    return data
end

"""The one call `maple_code` asks a script for."""
function federal_call(q::Query)
    requests, steps = federal_plan(q)
    length(requests) == 1 && !whole_history(q, only(requests)) || throw(
        MapleStatsError(
            "This query takes several requests; narrow it to one series to get its " *
            "script.",
        ),
    )
    q.kind == :climate && check_one_page(q, only(requests))
    # A lone `last` sent as latest_n is already in the script.
    sent = haskey(only(requests), "latest_n")
    left = filter(step -> !(sent && last(step) isa Latest), steps)
    return q.tool, only(requests), left
end
