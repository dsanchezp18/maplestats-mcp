# Trade, the Census, climate stations, the World Bank and the OECD, as in the R and
# Python packages. They share the machinery of federal.jl.

const RESEARCH_KINDS = (:trade, :census, :climate, :worldbank, :oecd)

const PROVINCE_CODES = String.(split("NL PE NS NB QC ON MB SK AB BC YT NT NU"))

# Past its row cap the server keeps the latest periods and says so in a note.
const ROW_CAP_WORDS = r"of each series are returned|de chaque série sont"

const DAILY_FIELDS = [
    "temp_mean" => "MEAN_TEMPERATURE",
    "temp_min" => "MIN_TEMPERATURE",
    "temp_max" => "MAX_TEMPERATURE",
    "precip" => "TOTAL_PRECIPITATION",
    "rain" => "TOTAL_RAIN",
    "snow" => "TOTAL_SNOW",
    "snow_ground" => "SNOW_ON_GROUND",
    "temp_mean_flag" => "MEAN_TEMPERATURE_FLAG",
    "temp_min_flag" => "MIN_TEMPERATURE_FLAG",
    "temp_max_flag" => "MAX_TEMPERATURE_FLAG",
    "precip_flag" => "TOTAL_PRECIPITATION_FLAG",
]

const MONTHLY_FIELDS = [
    "temp_mean" => "MEAN_TEMPERATURE",
    "temp_min" => "MIN_TEMPERATURE",
    "temp_max" => "MAX_TEMPERATURE",
    "precip" => "TOTAL_PRECIPITATION",
    "snow" => "TOTAL_SNOWFALL",
    "snow_ground" => "SNOW_ON_GROUND_LAST_DAY",
    "temp_days" => "DAYS_WITH_VALID_MEAN_TEMP",
    "precip_days" => "DAYS_WITH_VALID_PRECIP",
]

"""
    maple_trade(direction, hs_code = nothing; partner, province, hs_level = "hs6",
                period = "month", lang = "en", client)

Canada's merchandise trade by HS code, from Statistics Canada's CIMT database:
customs basis, not seasonally adjusted, current Canadian dollars in `value` (for
headline totals use table 12-10-0011). `direction` is `"imports"` or `"exports"`.
`hs_code` is 2 (chapter), 4, 6, 8 or 10 digits and matches by prefix. `partner` is a
country name or two-letter code; `nothing` is all countries together. `province` is the
province of origin (exports) or of clearance (imports), `"provinces"` for each one and
`nothing` for Canada. `period = "year"` sums calendar years (`months_covered` says how
many months are published). `filter` also takes `hs_code`, `partner`, `province` and
`ref_date`; `last(query, n)` keeps the latest `n` published months or years. CIMT is a
web application's service, not a published API: StatCan may block it or its code
lists, and the error or warning then says so. There is no script for it.

```julia
maple_trade("imports", "870323"; partner="MX") |> q -> last(q, 12) |> DataFrame
```
"""
function maple_trade(
    direction::AbstractString,
    hs_code=nothing;
    partner=nothing,
    province=nothing,
    hs_level="hs6",
    period="month",
    lang="en",
    client::Client=default_client(),
)
    direction in ("imports", "exports") ||
        throw(MapleStatsError("direction is \"imports\" or \"exports\"."))
    period in ("month", "year") ||
        throw(MapleStatsError("period is \"month\" or \"year\"."))
    arguments = Dict{String,Any}(
        "direction" => String(direction), "hs_level" => hs_level, "period" => period
    )
    for (name, value) in
        ("hs_code" => hs_code, "partner" => partner, "province" => province)
        value === nothing || (arguments[name] = vcat(value))
    end
    return new_query(:trade, "cimt_get_trade", arguments, client, lang)
end

"""
    maple_census(characteristic = nothing, geography = nothing; level = nothing,
                 gender = "total", statistic = "counts", lang = "en", client)

2021 Census Profile values, one row per geography and characteristic. Find
characteristic numbers with
`maple_query("statcan_census_profile_search_characteristic"; query="median income")`.
`geography` is a place name such as `"Calgary"` (read as the city: give
`level="census_metro_areas"` for the metro area) or a DGUID. StatCan rounds values
randomly; a pair the profile does not publish is missing, and a warning says so.
Censuses before 2021 are not covered here: StatCan blocks scripted downloads of them.

```julia
maple_census([1, 243], ["Calgary", "Edmonton"]) |> DataFrame
```
"""
function maple_census(
    characteristic=nothing,
    geography=nothing;
    level=nothing,
    gender="total",
    statistic="counts",
    lang="en",
    client::Client=default_client(),
)
    arguments = Dict{String,Any}("gender" => gender, "statistic" => statistic)
    characteristic === nothing ||
        (arguments["characteristic"] = string.(vcat(characteristic)))
    geography === nothing || (arguments["geography"] = string.(vcat(geography)))
    level === nothing || (arguments["level"] = level)
    return new_query(:census, "statcan_census_profile_get_data", arguments, client, lang)
end

"""
    maple_climate(station, frequency = "daily"; lang = "en", client)

Weather station records from Environment and Climate Change Canada. `station` is a
climate identifier (`"3031092"` is Calgary International), or several; find one with
`maple_query("eccc_query_items"; collection_id="climate-stations", bbox=[...])`.
`frequency` is `"daily"` or `"monthly"`. Temperatures are in degrees Celsius, `precip`
and `rain` in mm, `snow` in cm; the `_flag` columns carry ECCC's marks.

```julia
filter("ref_date" => ("2026-01", "2026-03"), maple_climate("3031092")) |> DataFrame
```
"""
function maple_climate(
    station, frequency="daily"; lang="en", client::Client=default_client()
)
    frequency in ("daily", "monthly") ||
        throw(MapleStatsError("frequency is \"daily\" or \"monthly\"."))
    arguments = Dict{String,Any}(
        "station" => string.(vcat(station)), "frequency" => String(frequency)
    )
    return new_query(:climate, "eccc_query_items", arguments, client, lang)
end

"""
    maple_worldbank(indicator; compare = nothing, lang = "en", client)

A World Development Indicators series, annual, for Canada and the OECD members in
`compare` (ISO3, or `"G7"`, `"OECD"`) or in a filter on `country_code`. The
`indicator` column holds the series' name, which states its unit.

```julia
maple_worldbank("NY.GDP.PCAP.PP.KD"; compare="G7") |> DataFrame
```
"""
function maple_worldbank(
    indicator::AbstractString; compare=nothing, lang="en", client::Client=default_client()
)
    arguments = Dict{String,Any}("indicator" => String(indicator))
    compare === nothing || (arguments["compare"] = vcat(compare))
    return new_query(:worldbank, "worldbank_get_canada_series", arguments, client, lang)
end

"""
    maple_oecd(indicator; compare = nothing, lang = "en", client)

One OECD indicator for Canada and others, such as `"unemployment_rate"`,
`"inflation"`, `"real_gdp_growth"` or `"gdp_per_capita"`. Economic Outlook indicators
include projections for years not yet over; a warning says so. The OECD limits
downloads per hour.

```julia
maple_oecd("unemployment_rate"; compare=["USA", "GBR"]) |> DataFrame
```
"""
function maple_oecd(
    indicator::AbstractString; compare=nothing, lang="en", client::Client=default_client()
)
    arguments = Dict{String,Any}("indicator" => String(indicator))
    compare === nothing || (arguments["compare"] = vcat(compare))
    return new_query(:oecd, "oecd_compare_countries", arguments, client, lang)
end

# ---- Requests -------------------------------------------------------------------------

month_number(period) = parse(Int, period[1:4]) * 12 + parse(Int, period[6:7]) - 1
month_text(number) = "$(number ÷ 12)-$(lpad(number % 12 + 1, 2, '0'))"

"""The countries in `compare` and in a condition on `country_code`."""
function compared(q::Query)
    wanted = String.(get(q.arguments, "compare", String[]))
    for (name, condition) in q.conditions
        (name == "" || condition isa Union{Latest,Columnwise}) && continue
        clean_name(name) == "country_code" || continue
        append!(wanted, something(kept_values(condition), String[]))
    end
    return filter(!=("CAN"), unique(wanted))
end

function trade_requests(q::Query, plan, lang)
    asked = q.arguments
    codes = get(plan.chosen, "hs_code", get(asked, "hs_code", String[]))
    isempty(codes) && throw(
        MapleStatsError(
            "Give hs_code, or filter on hs_code. Find codes with " *
            "maple_query(\"cimt_search_commodities\"; query=\"crude petroleum\").",
        ),
    )
    partners = get(plan.chosen, "partner", get(asked, "partner", [nothing]))
    provinces = get(plan.chosen, "province", get(asked, "province", String[]))
    any(in(("all", "provinces")), provinces) && (provinces = PROVINCE_CODES)

    published = call_server_tool(q.client, "cimt_get_periods", Dict{String,Any}())
    first_month = month_number(String(published.first_period))
    newest = month_number(String(published.latest_period))
    yearly = asked["period"] == "year"
    to = plan.stop === nothing ? newest : min(month_number(plan.stop), newest)
    from = plan.start === nothing ? first_month : month_number(plan.start)
    if plan.latest !== nothing && plan.start === nothing
        from = yearly ? 12 * (to ÷ 12 - plan.latest + 1) : to - plan.latest + 1
    end
    # A year is summed from all of its published months.
    if yearly
        from = 12 * (from ÷ 12)
        to = min(12 * (to ÷ 12) + 11, newest)
    end
    from = max(from, first_month)
    from > to && throw(
        MapleStatsError(
            "StatCan publishes this trade from $(published.first_period) to " *
            "$(published.latest_period).",
        ),
    )
    length(codes) * length(partners) > MAX_PAGES &&
        throw(MapleStatsError("That is more series than a query fetches."))
    return [
        Dict{String,Any}(
            k => v for (k, v) in (
                "direction" => asked["direction"],
                "from_period" => month_text(from),
                "to_period" => month_text(to),
                "hs_code" => code,
                "partner" => partner,
                "provinces" => isempty(provinces) ? nothing : provinces,
                "hs_level" => asked["hs_level"],
                "annualize" => yearly,
                "limit" => 5000,
                "lang" => lang,
            ) if v !== nothing
        ) for code in codes for partner in partners
    ]
end

function research_requests(q::Query, plan)
    asked = q.arguments
    lang = get(asked, "lang", "en") == "fr" ? "fr" : nothing
    compact(entries) = Dict{String,Any}(k => v for (k, v) in entries if v !== nothing)
    start, stop = plan.start, plan.stop
    year(day) = day === nothing ? nothing : parse(Int, day[1:4])
    dated = start !== nothing || stop !== nothing
    q.kind == :trade && return trade_requests(q, plan, lang)

    if q.kind == :census
        places = get(
            plan.chosen,
            "geography",
            get(plan.chosen, "geo", get(asked, "geography", String[])),
        )
        traits = get(
            plan.chosen, "characteristic_code", get(asked, "characteristic", String[])
        )
        (isempty(places) || isempty(traits)) && throw(
            MapleStatsError(
                "Give characteristic and geography, or filter on characteristic_code " *
                "and geography. Find a characteristic with " *
                "maple_query(\"statcan_census_profile_search_characteristic\"; " *
                "query=\"median income\").",
            ),
        )
        return [
            compact((
                "geography_codes" => places,
                "characteristic_codes" => traits,
                "level" => get(asked, "level", nothing),
                "gender" => asked["gender"],
                "statistic" => asked["statistic"],
                "lang" => lang,
            )),
        ]
    elseif q.kind == :climate
        fields = asked["frequency"] == "daily" ? DAILY_FIELDS : MONTHLY_FIELDS
        span = if dated
            "$(something(start, "1800-01-01"))/$(something(stop, "2100-12-31"))"
        end
        return [
            compact((
                "collection_id" => "climate-$(asked["frequency"])",
                "filters" => Dict("CLIMATE_IDENTIFIER" => station),
                "datetime_filter" => span,
                "fields" => ["LOCAL_DATE", "STATION_NAME", last.(fields)...],
                "sortby" => plan.latest === nothing ? "LOCAL_DATE" : "-LOCAL_DATE",
                "limit" => 1000,
                "lang" => lang,
            )) for station in asked["station"]
        ]
    end

    countries = compared(q)
    compare = isempty(countries) ? nothing : countries
    latest = dated ? nothing : plan.latest
    if q.kind == :worldbank
        return [
            compact((
                "indicator" => asked["indicator"],
                "compare_with" => compare,
                "start_year" => year(start),
                "end_year" => year(stop),
                "most_recent" => latest,
                "lang" => lang,
            )),
        ]
    end
    # Without a date or `last` the server would send its own recent window, so the
    # whole history is asked for.
    return [
        compact((
            "indicator" => asked["indicator"],
            "compare_with" => compare,
            "start_period" => latest === nothing ? something(start, "1950")[1:4] : nothing,
            "end_period" => stop === nothing ? nothing : stop[1:4],
            "last_n" => latest,
            "lang" => lang,
        )),
    ]
end

# ---- Replies --------------------------------------------------------------------------

"""A trade request; a cut reply is asked again in shorter periods."""
function trade_replies(q::Query, arguments, used::Base.RefValue{Int})
    used[] >= MAX_PAGES && throw(
        MapleStatsError(
            "This is more than a query fetches. Narrow hs_code, the dates or the " *
            "partner, or use period=\"year\".",
        ),
    )
    used[] += 1
    payload = call_server_tool(q.client, q.tool, arguments)
    limits = string(something(get_key(result_provenance(payload), "limits"), ""))
    payload.truncated == true || occursin(CUT_WORDS, limits) || return Any[payload]

    from = month_number(arguments["from_period"])
    to = month_number(arguments["to_period"])
    unit = arguments["annualize"] ? 12 : 1
    units = cld(to - from + 1, unit)
    units <= 1 && throw(
        MapleStatsError(
            "One $(unit > 1 ? "year" : "month") of hs_code $(arguments["hs_code"]) " *
            "is more than the server sends at once. Give a longer hs_code, or fewer " *
            "provinces.",
        ),
    )
    kept = max(something(get_key(payload, "returned_count"), 1), 1)
    pieces = min(units, max(2, ceil(Int, 1.2 * payload.total_count / kept)))
    size = cld(units, pieces) * unit
    return reduce(
        vcat,
        [
            trade_replies(
                q,
                merge(
                    arguments,
                    Dict{String,Any}(
                        "from_period" => month_text(at),
                        "to_period" => month_text(min(at + size - 1, to)),
                    ),
                ),
                used,
            ) for at in from:size:to
        ],
    )
end

function fetch_trade(q::Query, requests)
    used = Ref(0)
    payloads = reduce(vcat, [trade_replies(q, a, used) for a in requests])
    rows = [row for payload in payloads for row in payload.rows]
    frame = DataFrame(
        "ref_date" => map(period_start, field(rows, "period")),
        "hs_code" => field(rows, "hs_code"),
        "commodity" => field(rows, "hs_description"),
        "partner" => field(rows, "partner"),
        "province" => field(rows, "province"),
        "value" => number(rows, "value_cad"),
        "quantity" => number(rows, "quantity"),
        "unit" => field(rows, "unit"),
    )
    frame[!, ".series"] = string.(frame.hs_code, " ", frame.partner, " ", frame.province)
    if q.arguments["period"] == "year"
        frame[!, "months_covered"] = Int.(number(rows, "months_covered"))
        short = unique([
            d[1:4] for (d, n) in zip(frame.ref_date, frame.months_covered) if n < 12
        ])
        isempty(short) ||
            @warn "Not a whole year: $(join(short, ", ")) (see months_covered)."
    end
    frame = frame[sortperm(collect(zip(frame.ref_date, -coalesce.(frame.value, 0.0)))), :]

    limits = unique([
        string(something(get_key(result_provenance(p), "limits"), "")) for p in payloads
    ])
    any(contains(r"could not be loaded|chargé"), limits) &&
        @warn "StatCan's code lists could not be loaded, so some names come from " *
            "stored lists and units may be missing (see the \"note\" metadata)."
    return frame, payloads, join(limits, " "), nothing
end

function fetch_census(q::Query, requests)
    arguments = only(requests)
    payload = call_server_tool(q.client, q.tool, arguments)
    refuse_trimmed(payload, q.tool)
    rows = payload.values
    frame = DataFrame(
        "geography" => [
            replace(
                string(something(get(r, :geography_name, nothing), "")),
                r"\s*\[[^\]]*\]" => "",
            ) for r in rows
        ],
        "geography_code" => field(rows, "geography_code"),
        "characteristic_code" => string.(field(rows, "characteristic_code")),
        "characteristic" => field(rows, "characteristic_name"),
        "gender" => field(rows, "gender"),
        "statistic" => field(rows, "statistic"),
        "value" => number(rows, "value"),
        "ci_low" => number(rows, "confidence_interval_low"),
        "ci_high" => number(rows, "confidence_interval_high"),
        "flag" => field(rows, "flag"),
    )

    # Which place a name was read as, and any pair that has no value.
    note = get_key(result_provenance(payload), "coverage")
    wanted =
        length(arguments["geography_codes"]) * length(arguments["characteristic_codes"])
    if length(rows) < wanted
        @warn "$(length(rows)) of $(wanted) values came back. $(something(note, ""))"
    elseif note !== nothing
        @warn string(note)
    end
    return frame, Any[payload], note, nothing
end

"""Every item of a station, a page at a time: the server may send fewer than asked."""
function station_replies(q::Query, arguments, latest)
    payloads = Any[]
    offset = 0
    while true
        sent = offset == 0 ? arguments : merge(arguments, Dict("offset" => offset))
        payload = call_server_tool(q.client, q.tool, sent)
        push!(payloads, payload)
        offset += length(payload.items)
        matched = payload.number_matched
        (offset >= matched || (latest !== nothing && offset >= latest)) && return payloads
        (isempty(payload.items) || length(payloads) >= MAX_PAGES) && throw(
            MapleStatsError(
                "$(matched) records match, more than a query fetches. Narrow the " *
                "dates with a filter on ref_date.",
            ),
        )
    end
end

function fetch_climate(q::Query, requests)
    latest = federal_steps(q).latest
    fields = q.arguments["frequency"] == "daily" ? DAILY_FIELDS : MONTHLY_FIELDS
    replies = [station_replies(q, a, latest) for a in requests]
    payloads = reduce(vcat, replies)
    records = [item.properties for p in payloads for item in p.items]
    stations = String[
        a["filters"]["CLIMATE_IDENTIFIER"] for (a, got) in zip(requests, replies) for
        p in got for _ in p.items
    ]
    days = map(field(records, "LOCAL_DATE")) do day
        length(day) >= 10 ? day[1:10] : day * "-01"
    end
    frame = DataFrame(
        "ref_date" => String.(days),
        "station_id" => stations,
        "station" => field(records, "STATION_NAME"),
    )
    for (column, name) in fields
        frame[!, column] =
            endswith(column, "_flag") ? field(records, name) : number(records, name)
    end
    frame[!, ".series"] = frame.station_id
    order = Dict(s => i for (i, s) in enumerate(q.arguments["station"]))
    frame = frame[sortperm([(order[s], d) for (s, d) in zip(stations, days)]), :]
    notes = unique([string(p.note) for p in payloads if get_key(p, "note") !== nothing])
    isempty(notes) || @warn join(notes, " ")
    return frame, payloads, join(notes, " "), nothing
end

function fetch_countries(q::Query, requests)
    payload = call_server_tool(q.client, q.tool, only(requests))
    refuse_trimmed(payload, q.tool)
    notes = join(something(get_key(payload, "notes"), []), " ")
    occursin(ROW_CAP_WORDS, notes) &&
        throw(MapleStatsError("$(notes) Narrow it with a filter on ref_date."))
    isempty(notes) || @warn notes

    frames = map(payload.countries) do country
        points = country.observations
        periods = [
            string(something(get_key(p, "period"), get_key(p, "year"))) for p in points
        ]
        one = DataFrame(
            "ref_date" => map(period_start, periods),
            "country_code" => fill(
                String(
                    something(
                        get_key(country, "country_code"),
                        get_key(country, "area_code"),
                    ),
                ),
                length(points),
            ),
            "country" => fill(
                String(
                    something(
                        get_key(country, "country_name"),
                        get_key(country, "area_name"),
                    ),
                ),
                length(points),
            ),
            "value" => number(points, "value"),
        )
        if get_key(payload, "indicator_name") !== nothing
            one[!, "indicator"] = fill(String(payload.indicator_name), length(points))
        end
        if q.kind == :oecd
            one[!, "unit"] = fill(get_key(country, "unit"), length(points))
            one[!, "status"] = field(points, "status")
        end
        one
    end
    frame = reduce(vcat, frames; cols=:union)
    frame[!, ".series"] = copy(frame.country_code)
    return frame, Any[payload], notes, nothing
end

"""A climate script reads one page of 1,000 records: refuse when that is not all."""
function check_one_page(q::Query, arguments)
    probe = merge(arguments, Dict{String,Any}("limit" => 1))
    matched = call_server_tool(q.client, q.tool, probe).number_matched
    latest = federal_steps(q).latest
    matched > 1000 &&
        (latest === nothing || latest > 1000) &&
        throw(
            MapleStatsError(
                "$(matched) records take several requests; narrow the dates with a " *
                "filter on ref_date to get a script.",
            ),
        )
    return nothing
end
