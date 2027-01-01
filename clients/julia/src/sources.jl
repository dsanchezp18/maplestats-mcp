# Sources other than StatCan and the Bank of Canada: CMHC, the Alberta Economic
# Dashboard and the Institut de la statistique du Québec, as in the R package.
# Their conditions are applied here, after the rows arrive.

"""
    maple_cmhc(series; survey = nothing, dimension = nothing,
               breakdown = "Historical Time Periods", geography = "Canada",
               year = nothing, month = nothing, filters = Dict(), lang = "en", client)

Start a query for a CMHC housing table: one row per period and category, with
`value` and CMHC's `quality` letter. `series` is a CMHC series (`"Vacancy Rate"`,
`"Average Rent"`, `"Starts"`) or the `id` of a `"cmhc"` row of
[`maple_search`](@ref) (`"Primary Rental Market/Vacancy Rate (%)"`). `survey` is
`"Rms"` (primary rental market), `"Srms"` (secondary), `"Scss"` (starts and
completions), `"Seniors"` or the portal's own name; `nothing` finds it from the
series. `dimension` is the column breakdown (`"Bedroom Type"`; `nothing` takes the
first one the table offers) and `breakdown` the row one: `"Historical Time
Periods"`, or for example `"Provinces"` (with `year` and `month` for a past
edition). `geography` is `"Canada"`, a province or a metropolitan area by name, and
`filters` are the table's own filters. CMHC's default dwelling type is rows with
apartments.

```julia
maple_cmhc("Vacancy Rate"; geography="Toronto") |>
    filter("bedroom_type" => "Total") |>
    q -> last(q, 5) |>
    DataFrame
```
"""
function maple_cmhc(
    series::AbstractString;
    survey=nothing,
    dimension=nothing,
    breakdown="Historical Time Periods",
    geography="Canada",
    year=nothing,
    month=nothing,
    filters=Dict{String,Any}(),
    lang="en",
    client::Client=default_client(),
)
    arguments = Dict{String,Any}(
        "series" => String(series), "breakdown" => breakdown, "geography" => geography
    )
    for (name, value) in
        ("survey" => survey, "dimension" => dimension, "year" => year, "month" => month)
        value === nothing || (arguments[name] = value)
    end
    isempty(filters) || (arguments["filters"] = as_arguments(pairs(filters)))
    return new_query(:cmhc, "cmhc_get_table_data", arguments, client, lang)
end

"""
    maple_alberta(table; lang = "en", client)

Start a query for an Alberta Economic Dashboard table, named as in the `id` of an
`"ab_economic"` table of [`maple_search`](@ref). Conditions on `ref_date` and
equalities on a column (`"geo_name" => "Alberta"`) are sent to the dashboard.

```julia
maple_alberta("UnemploymentRates_14100287") |>
    filter("geo_name" => "Alberta") |>
    filter("sex" => "Both sexes") |>
    filter("age" => "15 years and over") |>
    q -> last(q, 3) |>
    DataFrame
```
"""
function maple_alberta(table::AbstractString; lang="en", client::Client=default_client())
    arguments = Dict{String,Any}("table" => String(table))
    return new_query(:alberta, "ab_economic_get_data", arguments, client, lang)
end

"""
    maple_quebec(table; lang = "fr", client)

Start a query for a table of the Institut de la statistique du Québec, named as in
the `id` of an `"isq"` row of [`maple_search`](@ref). The table is read whole, in the
publisher's layout; `last(query, n)` keeps its last `n` rows.

```julia
maple_quebec("epa-emploi-et-taux-de-chomage-regions-administratives") |> DataFrame
```
"""
function maple_quebec(table::AbstractString; lang="fr", client::Client=default_client())
    arguments = Dict{String,Any}("table" => String(table), "lang" => lang)
    return new_query(:quebec, "isq_get_table", arguments, client, lang)
end

const SOURCE_KINDS = (:cmhc, :alberta, :quebec)

# CMHC ----------------------------------------------------------------------

# The survey names the cmhc R package uses, and the portal's.
const CMHC_SURVEYS = Dict(
    "rms" => "Primary Rental Market",
    "srms" => "Secondary Rental Market",
    "scss" => "New Housing Construction",
    "seniors" => "Seniors' Rental Housing",
)

"""A name with case, accents and punctuation set aside, as the server compares."""
function spelling(text)
    plain = lowercase(Unicode.normalize(string(text); stripmark=true))
    return String(strip(replace(plain, r"[^0-9a-z]+" => " ")))
end

"""
The one of `choices` that `asked` means: the same name, or the only one that starts
with it ("Starts" is the actual count, not the annual rate).
"""
function pick(asked, choices::Vector{String}, what)
    wanted = spelling(asked)
    spelled = spelling.(choices)
    hit = findall(==(wanted), spelled)
    isempty(hit) && (hit = findall(startswith(wanted), spelled))
    actual = filter(i -> endswith(spelled[i], " actual"), hit)
    length(hit) > 1 && length(actual) == 1 && (hit = actual)
    if length(unique(choices[hit])) != 1
        listed = join(("\"$(c)\"" for c in unique(choices)), ", ")
        throw(MapleStatsError("`$(what)` = \"$(asked)\" is not one of: $(listed)."))
    end
    return choices[first(hit)]
end

"""The arguments `cmhc_get_table_data` takes, and the names they were found by."""
function cmhc_call(q::Query)
    asked = q.arguments
    lang = get(asked, "lang", "en")
    function ask(tool, arguments)
        lang == "fr" && (arguments = merge(arguments, Dict("lang" => "fr")))
        return call_server_tool(q.client, tool, arguments)
    end

    geography = asked["geography"]
    place = Dict{String,Any}("geography_type" => "Country", "geography_id" => "1")
    if spelling(geography) != "canada"
        provinces = ask("cmhc_list_provinces", Dict{String,Any}()).provinces
        hit = findall(p -> spelling(p.name) == spelling(geography), collect(provinces))
        place = if length(hit) == 1
            Dict{String,Any}(
                "geography_type" => "Province",
                "geography_id" => provinces[only(hit)].id,
            )
        else
            Dict{String,Any}(
                "geography_type" => "MetropolitanMajorArea", "geography_id" => geography
            )
        end
    end

    categories = collect(ask("cmhc_list_categories", place).categories)
    surveys = String[c.category_level_1 for c in categories]
    series, survey = asked["series"], get(asked, "survey", nothing)

    # The id of a maple_search row is "survey/series". A series name may hold a
    # slash itself, so only a survey's name before the first one splits it.
    parts = split(series, "/"; limit=2)
    if length(parts) == 2 && spelling(parts[1]) in spelling.(surveys)
        survey = something(survey, String(parts[1]))
        series = String(parts[2])
    end
    if survey !== nothing
        wanted = get(CMHC_SURVEYS, lowercase(survey), survey)
        found = pick(wanted, surveys, "survey")
        categories = categories[surveys .== found]
    end
    chosen = pick(series, String[c.category_level_2 for c in categories], "series")
    from = unique(
        String[c.category_level_1 for c in categories if c.category_level_2 == chosen]
    )
    if length(from) > 1
        listed = join(("\"$(s)\"" for s in from), ", ")
        throw(
            MapleStatsError(
                "\"$(chosen)\" is in several surveys; give `survey`: $(listed)."
            ),
        )
    end
    category = Dict{String,Any}(
        "category_level_1" => only(from), "category_level_2" => chosen
    )

    options = ask("cmhc_get_table_options", merge(category, place)).field_options
    side(name) = [o for o in options if get(o, :breakdown, nothing) == name]
    columns, rows = side("column"), side("row")
    row_names = String[o.label for o in rows]
    history = startswith("historical time periods", spelling(asked["breakdown"]))
    at = history ? findall(o -> o.row_field == "TIMESERIES", rows) : Int[]
    breakdown = if length(at) == 1
        row_names[only(at)]
    else
        pick(asked["breakdown"], row_names, "breakdown")
    end
    row = rows[findfirst(==(breakdown), row_names)]

    # Some tables have no column breakdown of their own: the row's field is it.
    dimension, column_field = if isempty(columns) && !haskey(asked, "dimension")
        "Category", row.column_field
    else
        column_names = String[o.label for o in columns]
        wanted = get(asked, "dimension", isempty(column_names) ? "" : first(column_names))
        name = pick(wanted, column_names, "dimension")
        name, columns[findfirst(==(name), column_names)].column_field
    end

    arguments = merge(
        category,
        place,
        Dict{String,Any}("column_field" => column_field, "row_field" => row.row_field),
        Dict{String,Any}(
            k => asked[k] for k in ("year", "month", "filters", "lang") if haskey(asked, k)
        ),
    )
    return (; arguments, dimension, breakdown)
end

const FRENCH_MONTHS = (
    "janvier",
    "fevrier",
    "mars",
    "avril",
    "mai",
    "juin",
    "juillet",
    "aout",
    "septembre",
    "octobre",
    "novembre",
    "decembre",
)
const ENGLISH_MONTHS = (
    "january",
    "february",
    "march",
    "april",
    "may",
    "june",
    "july",
    "august",
    "september",
    "october",
    "november",
    "december",
)

"""
The first day of a period as CMHC writes them: "1990 October", "Oct 1990", "1990/Q4" or
"1990"; in French "1990 octobre", "oct. 1990" or "1990/T4". `nothing` for any other text.
"""
function period_date(period)
    text = spelling(period)
    occursin(r"^\d{4}$", text) && return "$(text)-01-01"
    quarter = match(r"^(\d{4}) [qt]([1-4])$", text)
    quarter === nothing || return as_day("$(quarter[1])-Q$(quarter[2])", false)
    found = match(r"^(?:(\d{4}) ([a-z]{3,})|([a-z]{3,}) (\d{4}))$", text)
    found === nothing && return nothing
    year, word = something(found[1], found[4]), something(found[2], found[3])
    months = union(
        findall(startswith(word), collect(ENGLISH_MONTHS)),
        findall(startswith(word), collect(FRENCH_MONTHS)),
    )
    return length(months) == 1 ? "$(year)-$(lpad(only(months), 2, '0'))-01" : nothing
end

"""The CMHC table with one row per period (or place) and category."""
function fetch_cmhc(q::Query)
    call = cmhc_call(q)
    payload = call_server_tool(q.client, q.tool, call.arguments)
    was_cut(payload) && throw(
        MapleStatsError(
            "$(q.tool): $(warning_text(payload)) Ask for less (filters, or a " *
            "smaller geography).",
        ),
    )
    periods, categories = String[], String[]
    values, quality = Union{Missing,Float64}[], Union{Missing,String}[]
    for row in payload.rows, (category, cell) in pairs(row.values)
        push!(periods, row.period)
        push!(categories, string(category))
        push!(values, something(get(cell, :value, nothing), missing))
        push!(quality, something(get(cell, :flag, nothing), missing))
    end
    isempty(periods) && return DataFrame(), payload, call.arguments

    dimension = clean_name(call.dimension)
    dates = period_date.(periods)
    frame = if any(isnothing, dates)
        DataFrame(clean_name(call.breakdown) => periods)
    else
        DataFrame("ref_date" => String.(dates))
    end
    geography = get_key(payload, "geography_name")
    frame[!, "geography"] = fill(something(geography, missing), length(categories))
    dwelling = get_key(payload, "dwelling_type")
    dwelling === nothing || (frame[!, "dwelling_type"] = fill(dwelling, nrow(frame)))
    frame[!, dimension] = categories
    frame[!, "value"] = values
    frame[!, "quality"] = quality
    frame[!, ".series"] = categories
    return frame, payload, call.arguments
end

# Alberta ----------------------------------------------------------------

"""The values a condition writes out to keep or drop, or an empty vector."""
function written_values(condition)
    condition isa AbstractString && return [condition]
    condition isa Union{AbstractVector,Tuple,AbstractSet} && return collect(condition)
    condition isa Function && return named_values(condition)
    return []
end

function check_values(condition, known, column)
    unknown = [v for v in string.(written_values(condition)) if !(v in known)]
    isempty(unknown) && return nothing
    close = filter(k -> any(v -> occursin(lowercase(v), lowercase(k)), unknown), known)
    hint = isempty(close) ? known : close
    return throw(
        MapleStatsError(
            "No $(column) is called $(join(repr.(unknown), ", ")). " *
            "It has: $(join(repr.(first(hint, 8)), ", ")).",
        ),
    )
end

"""The periods asked for before any `last`, as the dashboard's first and last day."""
function date_range(q::Query)
    start = stop = nothing
    for (name, condition) in q.conditions
        condition isa Latest && break
        is_period(name) || continue
        range = bounds(condition)
        range === nothing && continue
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
    return (start, stop)
end

"""
Column equalities and the date range for the dashboard's API; every condition is
applied again to the rows.
"""
function alberta_request(q::Query)
    fields =
        call_server_tool(
            q.client,
            "ab_economic_get_table_fields",
            Dict{String,Any}("table" => q.arguments["table"]),
        ).columns
    columns = String[f.name for f in fields]
    cleaned = clean_names(columns)
    filters = Dict{String,Any}()
    for (name, condition) in q.conditions
        (condition isa Latest || condition isa Columnwise || name == "") && continue
        key = clean_name(name)
        key == "geo" && (key = "geo_name")
        at = findfirst(==(key), cleaned)
        at === nothing && continue
        known = string.(get(fields[at], :values, []))
        get(fields[at], :values_truncated, false) == true ||
            isempty(known) ||
            check_values(condition, known, columns[at])
        if condition isa AbstractString
            filters[columns[at]] = condition
        elseif condition isa Base.Fix2{typeof(==)} && condition.x isa AbstractString
            filters[columns[at]] = condition.x
        end
    end
    arguments = Dict{String,Any}("table" => q.arguments["table"], "limit" => 2000)
    isempty(filters) || (arguments["filters"] = filters)
    start, stop = date_range(q)
    start === nothing || (arguments["start_date"] = start)
    stop === nothing || (arguments["end_date"] = stop)
    haskey(q.arguments, "lang") && (arguments["lang"] = q.arguments["lang"])
    return arguments
end

"""
The dashboard sends the newest rows first cut: page back by date, leaving out the
oldest date of a cut page so that no date is read in part.
"""
function fetch_alberta(q::Query)
    arguments = alberta_request(q)
    request = copy(arguments)
    pages = DataFrame[]
    while true
        payload = call_server_tool(q.client, q.tool, request)
        rows, _ = rows_and_left_out(payload)
        page = rows_to_frame(rows)
        # The counts say it: the note's wording differs between languages.
        if payload.returned_count >= payload.total_rows
            push!(pages, page)
            break
        end
        oldest = minimum(page.date)
        page = page[page.date .> oldest, :]
        if nrow(page) == 0 || length(pages) >= MAX_PAGES
            throw(
                MapleStatsError(
                    "This is more than the dashboard sends. Narrow it with a " *
                    "condition on ref_date or one value of a column such as geo_name.",
                ),
            )
        end
        push!(pages, page)
        request = merge(request, Dict{String,Any}("end_date" => first(oldest, 10)))
    end
    payload = call_server_tool(q.client, q.tool, arguments)
    frame = vcat(reverse(pages)...; cols=:union)
    if nrow(frame) > 0
        rename!(frame, "date" => "ref_date")
        frame.ref_date = first.(frame.ref_date, 10)
        keys = [n for n in names(frame) if !(n in ("ref_date", "value"))]
        frame[!, ".series"] = [join((row[k] for k in keys), " ") for row in eachrow(frame)]
    end
    return frame, payload, arguments
end

# Quebec ------------------------------------------------------------------

function quebec_arguments(q::Query)
    return merge(q.arguments, Dict{String,Any}("max_rows" => 5000))
end

function fetch_quebec(q::Query)
    arguments = quebec_arguments(q)
    pages = DataFrame[]
    offset = 0
    while true
        request = merge(arguments, Dict{String,Any}("offset" => offset))
        page = fetch_frame(q.client, q.tool, request; warn=false)
        push!(pages, page)
        offset += nrow(page)
        total = get(metadata(first(pages), "left_out"), "total_rows", nothing)
        (nrow(page) == 0 || total === nothing || offset >= total) && break
        length(pages) >= MAX_PAGES &&
            throw(MapleStatsError("This table is too long to read in one query."))
    end
    return vcat(pages...; cols=:union), first(pages), arguments
end

# Running ----------------------------------------------------------------

"""The rows of each series' `n` latest periods; without series, the last `n` rows."""
function last_rows(frame::DataFrame, n)
    order = collect(1:nrow(frame))
    "ref_date" in names(frame) && sort!(order; by=i -> frame.ref_date[i], alg=MergeSort)
    series = ".series" in names(frame) ? frame[!, ".series"] : fill("", nrow(frame))
    kept = Int[]
    for one in unique(series)
        rows = filter(i -> series[i] == one, order)
        append!(kept, last(rows, n))
    end
    return frame[kept, :]
end

function run_source(q::Query)
    frame, payload, arguments = if q.kind == :cmhc
        fetch_cmhc(q)
    elseif q.kind == :alberta
        fetch_alberta(q)
    else
        fetch_quebec(q)
    end

    # A value a CMHC column does not have is a mistake, not an empty result.
    if q.kind == :cmhc && nrow(frame) > 0
        for (name, condition) in q.conditions
            (condition isa Latest || condition isa Columnwise || name == "") && continue
            column = column_for(names(frame), name)
            column in ("ref_date", "value") && continue
            check_values(condition, unique(skipmissing(frame[!, column])), column)
        end
    end

    data = frame
    for step in q.conditions
        nrow(data) == 0 && break
        data = if last(step) isa Latest
            last_rows(data, last(step).n)
        else
            apply_steps(data, [step])
        end
    end
    data = data === frame ? copy(frame) : data
    ".series" in names(data) && select!(data, Not(".series"))

    cited, provenance = if q.kind == :quebec
        metadata(payload, "citation"), metadata(payload, "provenance")
    else
        result_citation(payload), result_provenance(payload)
    end
    metadata!(data, "citation", cited; style=:note)
    metadata!(data, "provenance", provenance; style=:note)
    metadata!(data, "tool", q.tool; style=:note)
    metadata!(data, "arguments", arguments; style=:note)
    return data
end

"""The one call `maple_code` asks a script for."""
function source_call(q::Query)
    q.kind == :cmhc && return q.tool, cmhc_call(q).arguments
    q.kind == :alberta && return q.tool, alberta_request(q)
    return q.tool, quebec_arguments(q)
end
