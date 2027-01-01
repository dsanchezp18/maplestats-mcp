# Pipelines: a query made by maple_table, maple_series or maple_query, narrowed with
# Base's own filter and last, and run with collect or DataFrame. Nothing is sent
# before that, or maple_code. No verb is new where Julia has one, and every method
# added to Base or DataFrames takes a type of this package (no piracy).

"""
    Query

A request that has not been sent yet, made by [`maple_table`](@ref),
[`maple_series`](@ref), [`maple_cmhc`](@ref), [`maple_alberta`](@ref),
[`maple_quebec`](@ref) or [`maple_query`](@ref). Narrow it with `filter` and
`last`; `collect` or `DataFrame` runs it, and so does showing it at the REPL. A
query runs once and keeps its rows; each step returns a new query.

`filter(query; Geography="Canada")` and `filter("Geography" => "Canada", query)`
keep rows; several calls narrow further. A name is a table's dimension or a column,
and what it must be is a value, a vector of values or a condition such as
`startswith("New")` or `>(5)`:

- a dimension of a table is asked of the server, a condition being tried on the
  table's member names first;
- the period (`ref_date`) takes a value, `("2024-01", "2024-12")`, `>=("2024")` or
  `<=("2024-06")`, also asked of the server;
- anything else is applied to the rows after they come, over the whole history
  unless `last` or a period range says otherwise;
- `filter(row -> ..., query)` tests each row.

`subset` works too, so TidierData's `@filter` and `@slice_tail` can be used in
`@chain` before `collect`. Its conditions take whole columns, as on the collected
frame: dimensions and the period are still asked of the server, the rest is applied
to the rows.

Without `last` or a period condition the whole history is fetched, one series at a
time and page by page, up to 300 series. Nothing is ever returned in part: what
cannot be fetched whole is an error.
"""
struct Query
    kind::Symbol
    tool::String
    arguments::Dict{String,Any}
    client::Client
    # The filter, subset and last steps, in the order written.
    conditions::Vector{Pair{String,Any}}
    # The rows, once the query has run.
    result::Base.RefValue{Union{Nothing,DataFrame}}
    # What running it said, when showing it failed.
    failed::Base.RefValue{Union{Nothing,String}}
    function Query(kind, tool, arguments, client, conditions)
        result = Ref{Union{Nothing,DataFrame}}(nothing)
        failed = Ref{Union{Nothing,String}}(nothing)
        return new(kind, tool, arguments, client, conditions, result, failed)
    end
end

"""The step `last(query, n)`."""
struct Latest
    n::Int
end

# As the R and Python packages: series one query fetches, and pages of one series.
const MAX_SERIES = 300
const MAX_PAGES = 30

const TRANSFORMS = (:transform, :frequency, :aggregation, :window, :index_base)

function new_query(kind, tool, arguments, client, lang; asked...)
    lang == "fr" && (arguments["lang"] = "fr")
    for (name, value) in asked
        name in TRANSFORMS || throw(MapleStatsError("Unknown argument `$(name)`."))
        value === nothing ||
            (name == :transform && value == "level") ||
            (arguments[string(name)] = value)
    end
    return Query(kind, tool, arguments, client, Pair{String,Any}[])
end

"""
    maple_table(table; lang = "en", client, transform, frequency, aggregation, window, index_base)

Start a query for a Statistics Canada table, by table number (`"18-10-0004"`) or
product id (`18100004`), as [`maple_search`](@ref) returns it in `id`. Every
dimension needs a member except those with a total or a headline choice: pick them
with `filter`. Without `last` or a period condition the whole history is fetched.

`transform` is `"diff"`, `"pct_change"`, `"yoy_diff"`, `"yoy_pct_change"`,
`"annualized_pct_change"`, `"index"` or `"moving_average"`; `frequency` is
`"monthly"`, `"quarterly"` or `"annual"`; `aggregation` is `"average"`, `"sum"` or
`"end_of_period"`. The server computes them into `transformed_value`; `value` stays
as published.

```julia
cpi = maple_table("18-10-0004") |>
    filter("Geography" => "Canada") |>
    filter("Products and product groups" => "All-items") |>
    q -> last(q, 3) |>
    DataFrame
```
"""
function maple_table(table; lang="en", client::Client=default_client(), asked...)
    arguments = Dict{String,Any}("product_id" => table)
    tool = "wds_get_data_from_cube_coord"
    return new_query(:table, tool, arguments, client, lang; asked...)
end

"""
    maple_series(series; source = nothing, lang = "en", client, transform, frequency, ...)

Start a query for one series or a vector of them. Bank of Canada series go by
their Valet name (`"FXUSDCAD"`), Statistics Canada series by their vector number
(`41690973` or `"v41690973"`). `source` is `"boc"` or `"statcan"`; by default
numbers and names like `"v41690973"` are StatCan vectors and anything else a Bank
of Canada series. The computations are those of [`maple_table`](@ref).

```julia
maple_series("FXUSDCAD"; frequency="annual") |> DataFrame
```
"""
function maple_series(
    series; source=nothing, lang="en", client::Client=default_client(), asked...
)
    wanted = series isa AbstractVector ? collect(series) : [series]
    is_vector(s) = s isa Integer || occursin(r"^v\d{5,}$", string(s))
    source = something(source, all(is_vector, wanted) ? "statcan" : "boc")
    if source == "boc"
        arguments = Dict{String,Any}("series_names" => string.(wanted))
        tool = "boc_get_observations"
        return new_query(:series, tool, arguments, client, lang; asked...)
    end
    source == "statcan" ||
        throw(MapleStatsError("`source` is \"boc\" or \"statcan\", not \"$(source)\"."))
    ids = [tryparse(Int, replace(string(s), r"^[vV]" => "")) for s in wanted]
    any(isnothing, ids) && throw(
        MapleStatsError(
            "A StatCan series is a vector number such as 41690973 or \"v41690973\"; " *
            "find one with get_data(\"wds_get_series_info\"; ...) or use maple_table.",
        ),
    )
    arguments = Dict{String,Any}("vector_ids" => Int.(ids))
    tool = "wds_get_data_from_vectors"
    return new_query(:vector, tool, arguments, client, lang; asked...)
end

"""
    maple_query(tool; client = default_client(), arguments...) -> Query

Start a query for any of the server's tools, for sources that are neither a
StatCan table nor a series. Find tools with [`search_tools`](@ref). `filter`
applies to the rows that come back.

```julia
maple_query("boc_search_series"; query="policy rate", limit=5) |> DataFrame
```
"""
function maple_query(tool::AbstractString; client::Client=default_client(), kwargs...)
    return new_query(:tool, String(tool), as_arguments(kwargs), client, "en")
end

"""
    maple_query(row; client, arguments...)

The query of a row of [`maple_search`](@ref), such as `found[1, :]`: its tool with
its arguments, plus any given here (those it lists in `needs`).
"""
function maple_query(
    row::DataFrames.DataFrameRow; client::Client=default_client(), kwargs...
)
    arguments = merge(row.arguments, as_arguments(kwargs))
    return new_query(:tool, String(row.tool), arguments, client, "en")
end

function narrow(q::Query, added)
    conditions = [q.conditions; added]
    return Query(q.kind, q.tool, q.arguments, q.client, conditions)
end

"""A condition of `subset`, which TidierData's `@filter` writes: columns in, Bools out."""
struct Columnwise
    columns::Vector{String}
    test::Function
end

function columnwise((columns, test)::Pair)
    columns = columns isa Union{AbstractVector,Tuple} ? columns : [columns]
    name = length(columns) == 1 ? string(only(columns)) : ""
    return name => Columnwise(string.(collect(columns)), test)
end

# `missing` never passes, as with skipmissing = true.
function DataFrames.subset(q::Query, args::Pair...; skipmissing::Bool=true)
    return narrow(q, Pair{String,Any}[columnwise(a) for a in args])
end

as_conditions(kwargs) = Pair{String,Any}[string(k) => v for (k, v) in kwargs]

Base.filter(q::Query; kwargs...) = narrow(q, as_conditions(kwargs))
Base.filter(p::Pair, q::Query) = narrow(q, [string(first(p)) => last(p)])
Base.filter(f::Function, q::Query) = narrow(q, ["" => f])

"""
`last(query, n)`: the `n` latest periods of each series (observation dates) as published: with
`frequency`, the combined values are made from those `n` only.
"""
function Base.last(q::Query, n::Integer)
    q.kind == :tool &&
        throw(MapleStatsError("Give the number of rows to maple_query itself."))
    n >= 1 || throw(MapleStatsError("last takes one positive whole number."))
    return narrow(q, ["" => Latest(Int(n))])
end

const Comparison = Union{
    Base.Fix2{typeof(>=)},
    Base.Fix2{typeof(>)},
    Base.Fix2{typeof(<=)},
    Base.Fix2{typeof(<)},
    Base.Fix2{typeof(==)},
}

is_period(name) = clean_name(name) in ("ref_date", "ref_period", "periode_de_reference")

"""A year or month written out as its first or last day."""
function as_day(period::String, last_day::Bool)
    occursin(r"^\d{4}$", period) && return period * (last_day ? "-12-31" : "-01-01")
    quarter = match(r"^(\d{4})-Q([1-4])$", period)
    if quarter !== nothing
        month = 3 * parse(Int, quarter[2]) - (last_day ? 0 : 2)
        period = "$(quarter[1])-$(lpad(month, 2, '0'))"
    end
    occursin(r"^\d{4}-\d{2}$", period) || return period
    first_day = Date(period * "-01")
    return string(last_day ? lastdayofmonth(first_day) : first_day)
end

"""
The first or last day of a period: a year, month, day, quarter ("2024-Q1") or fiscal
year ("2024/2025", dated by its first year as in `first_day`); `nothing` for other text.
"""
function period_day(period, last_day::Bool)
    text = string(period)
    fiscal = match(r"^(\d{4})/\d{2,4}$", text)
    day = first(as_day(fiscal === nothing ? text : String(fiscal[1]), last_day), 10)
    return occursin(r"^\d{4}-\d{2}-\d{2}$", day) ? day : nothing
end

"""The first and last day of a period written in a condition."""
function bound_days(bound)
    low, high = period_day(bound, false), period_day(bound, true)
    low === nothing && throw(
        MapleStatsError(
            "$(repr(string(bound))) is not a period: write \"2024\", \"2024-03\", " *
            "\"2024-Q1\" or \"2024-03-15\".",
        ),
    )
    return low, high
end

"""
A period's text as a condition on the rows sees it. Compared with a year, quarter,
month or day, it is compared by its days, as in `filter("ref_date" => >=("2024-Q1"))`:
as text, "2024-01-01" comes before "2024-Q1". Otherwise it is its text.
"""
struct PeriodText <: AbstractString
    text::String
end
Base.ncodeunits(p::PeriodText) = ncodeunits(p.text)
Base.codeunit(p::PeriodText) = codeunit(p.text)
Base.codeunit(p::PeriodText, i::Integer) = codeunit(p.text, i)
Base.isvalid(p::PeriodText, i::Int) = isvalid(p.text, i)
Base.iterate(p::PeriodText, i::Int=1) = iterate(p.text, i)
Base.String(p::PeriodText) = p.text
# Base matches only a String or SubString.
Base.match(r::Regex, p::PeriodText) = match(r, p.text)

# `>` and `>=` are `<` and `<=` with the sides exchanged.
for (op, exchanged) in ((:<, :>), (:<=, :>=), (:(==), :(==)))
    @eval Base.$op(a::PeriodText, b::PeriodText) = $op(a.text, b.text)
    # One method for each type: a Union is ambiguous with Base's own `==` of strings.
    for other in (:AbstractString, :Date)
        @eval begin
            Base.$op(a::PeriodText, b::$other) = passes($op(b), a.text, true)
            Base.$op(a::$other, b::PeriodText) = passes($exchanged(a), b.text, true)
        end
    end
end
# A Set looks for the same text.
Base.in(p::PeriodText, periods::Set) = any(==(p), periods)

as_period(value) = value isa AbstractString ? PeriodText(value) : value

"""A column as a condition sees it: the period compares by its days."""
function tested_column(frame::DataFrame, column::String)
    return is_period(column) ? as_period.(frame[!, column]) : frame[!, column]
end

"""Whether `value` passes; a year, quarter or month in a condition is the whole of it."""
function passes(condition, value, period::Bool)
    ismissing(value) && return false
    day = period ? period_day(value, false) : nothing
    day === nothing || return period_passes(condition, value, day)
    # A period that is not a date, such as "2024 October", is compared by how it starts.
    if period && condition isa Comparison
        bound = string(condition.x)
        return condition.f(first(string(value), length(bound)), bound) === true
    end
    condition isa Function && return condition(period ? as_period(value) : value) === true
    wanted = condition isa Union{AbstractVector,AbstractSet} ? condition : [condition]
    period && return any(w -> startswith(string(value), string(w)), wanted)
    return value in wanted || string(value) in string.(wanted)
end

"""`passes` for a period, by its first `day`."""
function period_passes(condition, value, day::String)
    within(bound) = ((low, high) = bound_days(bound); low <= day <= high)
    if condition isa Comparison
        low, high = bound_days(condition.x)
        condition.f == (>=) && return day >= low
        condition.f == (>) && return day > high
        condition.f == (<=) && return day <= high
        condition.f == (<) && return day < low
        return low <= day <= high
    end
    condition isa Base.Fix2{typeof(!=)} && return !within(condition.x)
    condition isa Base.Fix2{typeof(in)} && return any(within, condition.x)
    condition isa ComposedFunction{typeof(!)} &&
        return !period_passes(condition.inner, value, day)
    condition isa Function && return condition(as_period(value)) === true
    if condition isa Tuple
        return first(bound_days(first(condition))) <=
               day <=
               last(bound_days(last(condition)))
    end
    wanted = condition isa Union{AbstractVector,AbstractSet} ? condition : [condition]
    return any(within, wanted)
end

passing(test, columns...) = Bool[x === true for x in test(columns...)]

"""
Which of `values` pass, or `nothing` if a value's answer depends on the others, as in
`x == maximum(x)`: such a condition cannot be asked of the server. Text that is not a
period in a condition on the period is an error.
"""
function each_passing(test, values::AbstractVector{<:AbstractString})
    try
        together = passing(test, values)
        half = length(values) ÷ 2
        apart = [passing(test, values[1:half]); passing(test, values[(half + 1):end])]
        return together == apart ? together : nothing
    catch err
        err isa MapleStatsError && rethrow()
        return nothing
    end
end

# The first and last day a reference period is looked for on.
const DAYS = Date(1800):Day(1):Date(2100, 12, 31)

function bounds(condition::Columnwise)
    days = string.(DAYS)
    mask = each_passing(condition.test, PeriodText.(days))
    (mask === nothing || !any(mask)) && return nothing
    high = days[findlast(mask)]
    return (days[findfirst(mask)], high == last(days) ? nothing : high)
end

"""The (first, last) period a condition asks of the server, or `nothing`."""
function bounds(condition)
    condition isa Union{AbstractString,Integer,Date} &&
        return (string(condition), string(condition))
    condition isa Tuple && length(condition) == 2 && return string.(condition)
    condition isa Comparison || return nothing
    bound = string(condition.x)
    condition.f in (>=, >) && return (bound, nothing)
    condition.f in (<=, <) && return (nothing, bound)
    return (bound, bound)
end

# Columns of a table result that are not dimensions.
const VALUE_COLUMNS = (
    "value",
    "transformed_value",
    "status",
    "symbol",
    "vector_id",
    "coordinate",
    "decimals",
    "release_time",
)

"""A table's dimensions, in order: the names each goes by and its members."""
function table_dimensions(q::Query)
    lang = get(q.arguments, "lang", "en")
    found = Dict{Int,Any}()
    offset = 0
    while true
        arguments = Dict{String,Any}(
            "product_id" => q.arguments["product_id"],
            "member_limit" => 2000,
            "member_offset" => offset,
            "footnote_limit" => 0,
        )
        result = call_server_tool(q.client, "wds_get_cube_metadata", arguments)
        more = false
        for (position, dimension) in enumerate(result.dimensions)
            entry = get!(found, position) do
                return (
                    label=string(dimension[Symbol("dimension_name_", lang)]),
                    names=[
                        clean_name(string(dimension[key])) for
                        key in (:dimension_name_en, :dimension_name_fr) if
                        get(dimension, key, nothing) !== nothing
                    ],
                    members=String[],
                    ids=String[],
                )
            end
            for member in dimension.members
                push!(entry.members, string(member[Symbol("member_name_", lang)]))
                push!(entry.ids, string(member[:member_id]))
            end
            more |= dimension.member_count > offset + 2000
        end
        more || return [found[i] for i in 1:length(found)]
        offset += 2000
    end
end

"""
The position of the dimension `name` means, or `nothing`: its English or French
name, `geo` for the first, or the first words of just one of them.
"""
function match_dimension(name::String, dimensions)
    wanted = clean_name(name)
    exact = findfirst(d -> wanted in d.names, dimensions)
    exact === nothing || return exact
    wanted == "geo" && !isempty(dimensions) && return 1
    other = get(
        Dict("sex" => "gender", "gender" => "sex", "sexe" => "genre", "genre" => "sexe"),
        wanted,
        nothing,
    )
    renamed = findfirst(d -> other in d.names, dimensions)
    renamed === nothing || return renamed
    starting = findall(d -> any(startswith(wanted * "_"), d.names), dimensions)
    return length(starting) == 1 ? only(starting) : nothing
end

"""The member a value names: as written, or else the one that differs only in spelling."""
function member_named(value, dimension)
    text = string(value)
    text in dimension.members && return text
    alike = unique(filter(m -> clean_name(m) == clean_name(text), dimension.members))
    length(alike) == 1 && return only(alike)
    close = filter(m -> occursin(lowercase(text), lowercase(m)), dimension.members)
    hint = isempty(close) ? "" : " Close: $(join(repr.(first(unique(close), 5)), ", "))."
    return throw(
        MapleStatsError("No member of $(dimension.label) is called $(repr(text)).$(hint)")
    )
end

# The values written into a condition such as !=("Canada") or !in(["Yukon"]).
named_values(c::Base.Fix2{<:Union{typeof(==),typeof(!=),typeof(isequal)}}) = [c.x]
named_values(c::Base.Fix2{typeof(in)}) = collect(c.x)
named_values(c::ComposedFunction{typeof(!)}) = named_values(c.inner)
named_values(::Function) = []

"""The members a condition keeps, or `nothing` when it cannot be told from them."""
function members_passing(condition, dimension)
    if condition isa Columnwise
        mask = each_passing(condition.test, dimension.members)
        return mask === nothing ? nothing : dimension.members[mask]
    elseif condition isa Function
        foreach(v -> member_named(v, dimension), named_values(condition))
        return filter(m -> condition(m) === true, dimension.members)
    end
    many = condition isa Union{AbstractVector,Tuple,AbstractSet}
    return [member_named(v, dimension) for v in (many ? collect(condition) : [condition])]
end

# The column of a dimension, as the frame names it.
dimension_columns(dimensions) = clean_names(String[d.label for d in dimensions])

"""
What a query asks of the server (`members` by dimension position, `latest`, `start`,
`stop`) and the `steps` left to apply to the rows. Steps are read in the order
written: after `last` or a condition on the rows, `last` is applied to the rows.
"""
function plan_steps(q::Query)
    dimensions = q.kind == :table ? table_dimensions(q) : []
    columns = dimension_columns(dimensions)
    members = Dict{Int,Vector{String}}()
    needed = Set{Int}()
    steps = Pair{String,Any}[]
    latest = start = stop = nothing
    tailed = narrowed = false
    function column_name(name)
        clean_name(name) in VALUE_COLUMNS && return name
        position = match_dimension(name, dimensions)
        position === nothing && return name
        push!(needed, position)
        return columns[position]
    end

    for (name, condition) in q.conditions
        if condition isa Latest
            # The Bank of Canada's `recent` counts published observations, before
            # they are combined: with `frequency` the periods are cut here.
            combined = q.kind == :series && haskey(q.arguments, "frequency")
            tailed || narrowed || combined || (latest = condition.n)
            tailed = true
        elseif name != "" && q.kind != :tool && is_period(name)
            range = tailed ? nothing : bounds(condition)
            narrowed = true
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
                # The server's bounds are inclusive.
                condition isa Columnwise ||
                    condition isa Comparison && condition.f in (>, <) ||
                    continue
            end
        elseif condition isa Columnwise && name == ""
            narrowed = true
            tested = column_name.(condition.columns)
            condition = Columnwise(tested, condition.test)
        elseif name != ""
            position = if clean_name(name) in VALUE_COLUMNS
                nothing
            else
                match_dimension(name, dimensions)
            end
            if position !== nothing
                dimension = dimensions[position]
                chosen = members_passing(condition, dimension)
                if chosen !== nothing
                    chosen = unique(chosen)
                    haskey(members, position) &&
                        (chosen = intersect(members[position], chosen))
                    isempty(chosen) && throw(
                        MapleStatsError(
                            "No member of \"$(dimension.label)\" passes the conditions " *
                            "on it.",
                        ),
                    )
                    members[position] = chosen
                    continue
                end
                push!(needed, position)
                name = columns[position]
                condition isa Columnwise && (condition = Columnwise([name], condition.test))
            end
            narrowed = true
        else
            narrowed = true
        end
        push!(steps, name => condition)
    end

    # A condition across columns chooses among all the members of its dimensions.
    for position in needed
        haskey(members, position) ||
            (members[position] = unique(dimensions[position].members))
    end
    return (; dimensions, members, latest, start, stop, steps)
end

"""The members to send: names, or ids where a name repeats in its dimension."""
function member_values(dimension, chosen)
    values = String[]
    for name in chosen
        found = findall(==(name), dimension.members)
        append!(values, length(found) == 1 ? [name] : dimension.ids[found])
    end
    return values
end

"""The one call that asks for everything the plan chose: its tool and arguments."""
function whole_call(q::Query, plan)
    tool, arguments = q.tool, copy(q.arguments)
    q.kind == :tool && return tool, arguments
    first_day = as_day(something(plan.start, "1800"), false)
    last_day = plan.stop === nothing ? nothing : as_day(plan.stop, true)
    if q.kind == :table
        # An empty `members` makes the server list the dimensions it needs.
        arguments["members"] = Dict{String,Any}(
            plan.dimensions[p].label =>
                one_or_all(member_values(plan.dimensions[p], chosen)) for
            (p, chosen) in plan.members
        )
    end
    names = if q.kind == :series
        ("recent", "start_date", "end_date")
    else
        ("latest_n", "start_period", "end_period")
    end
    if plan.latest !== nothing
        arguments[names[1]] = plan.latest
    elseif q.kind == :vector
        tool = "wds_get_data_by_reference_period_range"
        arguments["start_ref_period"] = first_day
        arguments["end_ref_period"] = something(last_day, "2100-12-31")
    else
        arguments[names[2]] = first_day
        last_day === nothing || (arguments[names[3]] = last_day)
    end
    return tool, arguments
end

one_or_all(values) = length(values) == 1 ? only(values) : values

"""The same call, one series at a time."""
function series_calls(q::Query, plan)
    tool, arguments = whole_call(q, plan)
    wanted, key = if q.kind == :table
        chosen = arguments["members"]
        prod([length(vcat(v)) for v in values(chosen)]; init=1), "members"
    elseif q.kind == :vector
        length(arguments["vector_ids"]), "vector_ids"
    else
        1, ""
    end
    wanted > MAX_SERIES && throw(
        MapleStatsError(
            "That is $(wanted) series, more than the $(MAX_SERIES) a query fetches. " *
            "Narrow the filters" *
            (q.kind == :table ? ", or use maple_download." : "."),
        ),
    )
    splits = if q.kind == :table
        labels = collect(keys(arguments["members"]))
        options = [vcat(arguments["members"][label]) for label in labels]
        [
            Dict{String,Any}(labels[i] => combo[i] for i in eachindex(labels)) for
            combo in vec(collect(Iterators.product(options...)))
        ]
    elseif q.kind == :vector
        [[id] for id in arguments["vector_ids"]]
    else
        [nothing]
    end
    calls = map(splits) do one
        return if one === nothing
            arguments
        else
            merge(arguments, Dict{String,Any}(key => one))
        end
    end
    return tool, calls
end

"""The arguments for what is older than `day`, and the tool that takes them."""
function older_call(kind, arguments, day)
    arguments = copy(arguments)
    delete!(arguments, kind == :series ? "recent" : "latest_n")
    first_key, last_key = if kind == :series
        "start_date", "end_date"
    elseif kind == :vector
        "start_ref_period", "end_ref_period"
    else
        "start_period", "end_period"
    end
    get!(arguments, first_key, "1800-01-01")
    arguments[last_key] = string(day)
    tool = if kind == :series
        "boc_get_observations"
    elseif kind == :vector
        "wds_get_data_by_reference_period_range"
    else
        "wds_get_data_from_cube_coord"
    end
    return tool, arguments
end

"""One series, page by page from the newest until it is whole."""
function fetch_pages(q::Query, tool, arguments, latest)
    pages = DataFrame[]
    computed = any(k -> haskey(q.arguments, string(k)), TRANSFORMS)
    while length(pages) < MAX_PAGES
        cut = Ref(false)
        frame = try
            shape = q.kind == :series ? boc_rows : nothing
            fetch_frame(q.client, tool, arguments; cut, shape)
        catch err
            # The server's answer to a range that holds no period.
            err isa MapleStatsError &&
                occursin("latest_n must be 1 or more", err.message) || rethrow()
            isempty(pages) ? (return DataFrame()) : break
        end
        push!(pages, frame)
        (!cut[] || latest !== nothing && period_count(pages) >= latest) && break
        period = findfirst(is_period, names(frame))
        (computed || period === nothing || nrow(frame) == 0) && throw(
            MapleStatsError(
                "This is more than the server sends at once. Narrow the periods, or " *
                "use maple_download for a whole StatCan table.",
            ),
        )
        day = Date(minimum(string.(frame[!, period]))) - Day(1)
        tool, arguments = older_call(q.kind, arguments, day)
        length(pages) == MAX_PAGES &&
            throw(MapleStatsError("The series is too long to fetch: narrow the periods."))
    end
    length(pages) == 1 && return only(pages)
    frame = vcat(reverse(pages)...; cols=:union)
    # The newest page's citation, and the provenance of the last, which was not cut.
    for (key, source) in (("citation", first(pages)), ("provenance", last(pages)))
        metadata!(frame, key, metadata(source, key); style=:note)
    end
    metadata!(frame, "left_out", metadata(first(pages), "left_out"); style=:note)
    return frame
end

"""The number of periods on the pages read so far."""
function period_count(pages)
    seen = Set{Any}()
    for page in pages
        column = findfirst(is_period, names(page))
        column === nothing || union!(seen, page[!, column])
    end
    return length(seen)
end

"""
Bank of Canada observations as one row per series and date, as in the Python and R
clients, with the series' label and unit.
"""
function boc_rows(payload)
    get_key(payload, "observations") === nothing && return nothing
    about = something(get_key(payload, "series"), Dict())
    rows = Record[]
    for point in something(get_key(payload, "observations"), [])
        values = something(get_key(point, "values"), Dict())
        computed = something(get_key(point, "transformed"), Dict())
        codes = unique(String[first(p) for p in [entries(values); entries(computed)]])
        for code in codes
            row = Record([
                "ref_date" => get_key(point, "ref_date"),
                "series" => code,
                "value" => get_key(values, code),
            ])
            isempty(entries(computed)) ||
                push!(row, "transformed_value" => get_key(computed, code))
            described = something(get_key(about, code), Dict())
            push!(row, "label" => get_key(described, "label"))
            push!(row, "unit" => get_key(described, "unit"))
            push!(rows, row)
        end
    end
    return rows
end

# The statuses that say nothing of a value, in both languages.
const PLAIN_STATUS = ("", "normal", "normale", "none", "aucun")

"""
`status` with the reason a value was withheld for confidentiality (x): the source gives
it the status "normal" and a security level.
"""
function withheld_status!(frame::DataFrame)
    issubset(("status", "security_level_code"), names(frame)) || return frame
    reasons = if "security_level" in names(frame)
        coalesce.(frame.security_level, "suppressed")
    else
        fill("suppressed", nrow(frame))
    end
    frame[!, "status"] =
        map(frame.status, frame.security_level_code, reasons) do status, code, reason
            plain = lowercase(coalesce(status, "")) in PLAIN_STATUS
            return plain && coalesce(code, 0) != 0 ? reason : status
        end
    return frame
end

"""`ref_date` for the period, and for a table one column per dimension."""
function series_columns!(frame::DataFrame, dimensions, coordinate)
    withheld_status!(frame)
    "ref_period" in names(frame) && rename!(frame, "ref_period" => "ref_date")
    (coordinate === nothing || nrow(frame) == 0) && return frame
    ids = split(string(coordinate), ".")
    columns = dimension_columns(dimensions)
    for (position, name) in enumerate(columns)
        dimension = dimensions[position]
        found = findfirst(==(ids[position]), dimension.ids)
        member = found === nothing ? missing : dimension.members[found]
        name in names(frame) && rename!(frame, name => name * "_value")
        after = "ref_date" in names(frame) ? position + 1 : position
        insertcols!(frame, after, name => fill(member, nrow(frame)))
    end
    return frame
end

function coordinate_of(frame::DataFrame)
    "coordinate" in names(frame) && nrow(frame) > 0 && return first(frame.coordinate)
    "left_out" in metadatakeys(frame) || return nothing
    return get(metadata(frame, "left_out"), "coordinate", nothing)
end

"""The rows of the `n` latest periods of each series."""
function latest_rows(frame::DataFrame, n)
    period = findfirst(is_period, names(frame))
    period === nothing && return trues(nrow(frame))
    group = ".series" in names(frame) ? frame[!, ".series"] : ones(Int, nrow(frame))
    newest = Dict{Int,Set{Any}}()
    for series in unique(group)
        dates = unique(frame[group .== series, period])
        newest[series] = Set{Any}(first(sort(dates; rev=true), n))
    end
    return [frame[i, period] in newest[group[i]] for i in 1:nrow(frame)]
end

"""The column a condition names; the period goes by either of its two names."""
function column_for(names::Vector{String}, name::String)
    column = clean_name(name)
    column in names && return column
    if is_period(column)
        found = findfirst(is_period, names)
        found === nothing || return names[found]
    end
    column in ("geography", "geographie") && "geo" in names && return "geo"
    column == "geo" && "geography" in names && return "geography"
    starting = filter(startswith(column * "_"), names)
    length(starting) == 1 && return only(starting)
    return throw(
        MapleStatsError("No column \"$(name)\". The result has: $(join(names, ", ")).")
    )
end

function apply_steps(frame::DataFrame, steps)
    for (name, condition) in steps
        isempty(names(frame)) && return frame
        keep = if condition isa Latest
            latest_rows(frame, condition.n)
        elseif condition isa Columnwise
            passing(
                condition.test,
                (
                    tested_column(frame, column_for(names(frame), c)) for
                    c in condition.columns
                )...,
            )
        elseif name == ""
            tested = DataFrame([c => tested_column(frame, c) for c in names(frame)])
            Bool[condition(row) === true for row in eachrow(tested)]
        else
            column = column_for(names(frame), name)
            Bool[passes(condition, v, is_period(column)) for v in frame[!, column]]
        end
        frame = frame[keep, :]
    end
    return frame
end

"""`ref_date` as a `Date`, as in the Python and R clients, when every period is one."""
function dated!(frame::DataFrame)
    "ref_date" in names(frame) || return frame
    days = map(as_date, frame.ref_date)
    any(isnothing, days) || (frame[!, "ref_date"] = identity.(days))
    return frame
end

"""A year, month or day as the `Date` of its first day; `nothing` for anything else."""
function as_date(period)
    ismissing(period) && return missing
    period isa Date && return period
    text = string(period)
    occursin(r"^\d{4}(-\d{2}(-\d{2})?)?$", text) || return nothing
    return Date(text)
end

"""`collect(query)`: run it. One row per observation, with its citation and provenance."""
function Base.collect(q::Query)
    q.result[] === nothing && (q.result[] = dated!(run_query(q)))
    return copy(q.result[])
end

function run_query(q::Query)
    q.kind in SOURCE_KINDS && return run_source(q)
    q.kind in FEDERAL_KINDS && return run_federal(q)
    plan = plan_steps(q)
    if q.kind == :tool
        frame = fetch_frame(q.client, q.tool, q.arguments; strict=true)
        return apply_steps(frame, plan.steps)
    end
    tool, calls = series_calls(q, plan)
    frames = map(calls) do arguments
        frame = try
            fetch_pages(q, tool, arguments, plan.latest)
        catch err
            q.kind == :table &&
                err isa MapleStatsError &&
                occursin("needs one member", err.message) || rethrow()
            advice = "\nIn Julia, add them with filter(\"Dimension name\" => \"member\")."
            throw(MapleStatsError(err.message * advice, err.retry_after))
        end
        coordinate = q.kind == :table ? coordinate_of(frame) : nothing
        if q.kind == :series && nrow(frame) > 0
            sort!(frame, "ref_date")
        end
        return series_columns!(frame, plan.dimensions, coordinate)
    end
    frame = if length(frames) == 1
        frame = copy(only(frames))
        # One Bank of Canada call holds every series: `last` counts within each.
        if q.kind == :series && "series" in names(frame)
            codes = unique(frame.series)
            insertcols!(frame, ".series" => indexin(frame.series, codes))
        end
        frame
    else
        foreach(i -> insertcols!(frames[i], ".series" => i), eachindex(frames))
        vcat(frames...; cols=:union)
    end
    result = apply_steps(frame, plan.steps)
    ".series" in names(result) && select!(result, Not(".series"))

    cited = String[]
    for part in frames
        "citation" in metadatakeys(part) && union!(cited, metadata(part, "citation"))
    end
    tool, arguments = whole_call(q, plan)
    metadata!(result, "citation", cited; style=:note)
    metadata!(result, "tool", tool; style=:note)
    metadata!(result, "arguments", arguments; style=:note)
    if "provenance" in metadatakeys(first(frames))
        provenance = metadata(first(frames), "provenance")
        metadata!(result, "provenance", provenance; style=:note)
    end
    return result
end

DataFrames.DataFrame(q::Query) = collect(q)

function show_condition(io, name, condition)
    condition isa Latest && return println(io, "  last ", condition.n, " periods")
    condition isa Columnwise &&
        return println(io, "  subset on ", join(condition.columns, ", "))
    return println(io, "  filter ", isempty(name) ? "rows" : name, ": ", condition)
end

function Base.show(io::IO, q::Query)
    println(io, "MapleStats query: ", q.tool)
    for name in sort!(collect(keys(q.arguments)))
        println(io, "  ", name, " = ", repr(q.arguments[name]))
    end
    for (name, condition) in q.conditions
        show_condition(io, name, condition)
    end
    return print(io, "Run with collect or DataFrame; get the script with maple_code.")
end

# The REPL and notebooks show the rows; printing and logging send nothing. A query
# that failed is not sent again by showing it; collect tries again.
function Base.show(io::IO, mime::MIME"text/plain", q::Query)
    if q.result[] === nothing && q.failed[] === nothing
        try
            collect(q)
        catch err
            err isa InterruptException && rethrow()
            q.failed[] = sprint(showerror, err)
        end
    end
    frame = q.result[]
    if frame === nothing
        show(io, q)
        return print(io, "\n", q.failed[])
    end
    println(io, "MapleStats query: ", q.tool, " (collect returns these rows)")
    return show(io, mime, frame)
end

# Source names this package takes for the server's: "Alberta" still asks every
# source of the province, "alberta" the Economic Dashboard.
const SOURCE_ALIASES = Dict("alberta" => "ab_economic", "quebec" => "isq")

# data_search ranks text matches, and the label of the policy rate (V39079) does
# not say "policy rate": it is put first when that is what was asked.
const POLICY_RATE = r"policy rate|overnight rate|target rate|taux directeur|financement a un jour"
const POLICY_TITLES = Dict(
    "en" => "Target for the overnight rate (business daily)",
    "fr" => "Taux cible du financement à un jour (quotidien ouvrable)",
)

"""
    maple_search(words; source = nothing, limit = 20, lang = "en", client,
                 per_source = nothing, timeout_seconds = nothing) -> DataFrame

Find data across every source: tables, series, datasets and indicators, best match
first. The columns are `source`, `id`, `title`, `description`, `kind`, `tool`,
`arguments`, `needs` (arguments the search could not fill), `period`, `url`, `score`
and `also_in`. `maple_query(found[1, :])` fetches a row.

`source` is one or a vector of: a source key (`"statcan"` tables, `"boc"`,
`"cmhc"`, `"eurostat"`, `"ckan:on"`), a family (`"ckan"`, `"socrata"`,
`"arcgis_hub"`, `"sdmx"`), a city or province name, or a group (`"statcan"`,
`"federal"`, `"provincial"`, `"cities"`, `"international"`, `"tools"`);
`"alberta"` is the Alberta Economic Dashboard and `"quebec"` the Institut de la
statistique du Québec. `nothing` searches all. With one source named, its own rows
come first. `limit` is at most 100; `per_source` caps the rows of one source (5 over
all sources, `limit` when `source` is given); `timeout_seconds` (2 to 40) is each
source's deadline.

The `id` of a `"statcan"` table feeds [`maple_table`](@ref), of a `"boc"` series
[`maple_series`](@ref), of an `"osfi"`, `"ircc_monthly"` or `"telecom"` row
[`maple_osfi`](@ref), [`maple_ircc`](@ref) or [`maple_crtc`](@ref), of a `"cmhc"` row [`maple_cmhc`](@ref), and of an
`"ab_economic"` or `"isq"` table [`maple_alberta`](@ref) or
[`maple_quebec`](@ref). Sources that did not answer are named in one warning and
listed in `metadata(found, "failed")`; those not asked in
`metadata(found, "skipped")`, and the matches before the limits are counted in
`metadata(found, "total_matches")`. To search the server's tools instead, use
[`search_tools`](@ref).
"""
function maple_search(
    words::AbstractString;
    source=nothing,
    limit::Integer=20,
    lang="en",
    client::Client=default_client(),
    per_source=nothing,
    timeout_seconds=nothing,
)
    given = if source === nothing
        nothing
    else
        string.(source isa AbstractString ? [source] : source)
    end
    asked = given === nothing ? nothing : [get(SOURCE_ALIASES, s, s) for s in given]
    arguments = Dict{String,Any}("query" => words, "limit" => limit, "lang" => lang)
    asked === nothing || (arguments["source"] = asked)
    # A named source may fill the whole result, as a search of it did before.
    most = per_source === nothing && asked !== nothing ? limit : per_source
    most === nothing || (arguments["per_source"] = most)
    timeout_seconds === nothing || (arguments["timeout_seconds"] = timeout_seconds)
    result = call_server_tool(client, "data_search", arguments)

    text(hit, name) = something(get(hit, Symbol(name), nothing), missing)
    texts(hit, name) = String[string(v) for v in get(hit, Symbol(name), [])]
    rows = map(result.results) do hit
        return Dict{String,Any}(
            "source" => String(hit.source),
            "id" => String(hit.id),
            "title" => String(hit.title),
            "description" => text(hit, "description"),
            "kind" => String(hit.kind),
            "tool" => String(hit.tool),
            "arguments" => Dict{String,Any}(string(k) => v for (k, v) in hit.arguments),
            "needs" => texts(hit, "needs"),
            "period" => text(hit, "period"),
            "url" => text(hit, "url"),
            "score" => Float64(hit.score),
            "also_in" => texts(hit, "also_in"),
        )
    end

    # "statcan" is also a group: the rows whose id starts a query go first.
    if asked !== nothing && length(asked) == 1
        field, value = if only(asked) == "ab_economic"
            ("kind", "table")
        else
            ("source", only(asked))
        end
        sort!(rows; by=row -> row[field] != value, alg=Base.Sort.MergeSort)
    end

    plain = lowercase(Unicode.normalize(words; stripmark=true))
    if (asked === nothing || "boc" in asked) && occursin(POLICY_RATE, plain)
        filter!(row -> (row["source"], row["id"]) != ("boc", "V39079"), rows)
        target = Dict{String,Any}(
            "source" => "boc",
            "id" => "V39079",
            "title" => POLICY_TITLES[lang],
            "description" => missing,
            "kind" => "series",
            "tool" => "boc_get_observations",
            "arguments" => Dict{String,Any}("series_names" => ["V39079"], "recent" => 12),
            "needs" => String[],
            "period" => missing,
            "url" => missing,
            "score" => missing,
            "also_in" => String[],
        )
        pushfirst!(rows, target)
    end
    rows = first(rows, limit)

    columns = [
        "source",
        "id",
        "title",
        "description",
        "kind",
        "tool",
        "arguments",
        "needs",
        "period",
        "url",
        "score",
        "also_in",
    ]
    found = DataFrame([name => [row[name] for row in rows] for name in columns])

    # One entry per source that gave no answer, or was not asked.
    function issues(entries)
        return [
            (
                source=String(name),
                reason=String(entry.reason),
                detail=something(get(entry, :detail, nothing), missing),
            ) for entry in entries for name in entry.sources
        ]
    end
    failed = issues(get(result, :failed, []))
    if !isempty(failed)
        named = join(("$(f.source) ($(f.reason))" for f in failed), ", ")
        @warn "data_search: no answer from $(named), so results may miss them. " *
            "See metadata(found, \"failed\")."
    end
    metadata!(found, "failed", failed; style=:note)
    metadata!(found, "skipped", issues(get(result, :skipped, [])); style=:note)
    metadata!(found, "total_matches", result.total_matches; style=:note)
    return found
end

"""
    maple_citation(data) -> Vector{String}

The distinct citations of a frame from `collect`, `DataFrame(query)` or
[`get_data`](@ref). `select`, `subset` and `transform` keep them; `combine` and
joins drop them.
"""
function maple_citation(data::DataFrame)
    "citation" in metadatakeys(data) || throw(
        MapleStatsError(
            "No citation here: pass the frame a query or get_data returned. " *
            "combine and joins drop it.",
        ),
    )
    return metadata(data, "citation")
end

"""
    maple_code(query_or_data; language = "julia", lang = "en") -> String
    maple_code(; language = "julia", lang = "en")

A script that fetches the same data straight from the publisher, without
MapleStats, for a replication package. `language` is `"julia"`, `"r"`, `"python"`,
`"stata"`, `"sas"`, `"spss"`, `"matlab"` or `"excel"`; not every tool has every one. Conditions applied
to the rows here are not in the script. Without a query, returns a function for
`|>`.
"""
function maple_code(q::Query; kwargs...)
    if q.kind in SOURCE_KINDS || q.kind in FEDERAL_KINDS
        tool, arguments, left = if q.kind in SOURCE_KINDS
            (source_call(q)..., q.conditions)
        else
            federal_call(q)
        end
        isempty(left) || @warn "The script does not apply the query's steps."
        return script_of(tool, arguments; client=q.client, kwargs...)
    end
    plan = plan_steps(q)
    tool, arguments = whole_call(q, plan)
    # A lone `last` is in the script; other steps run on the rows here.
    left = filter(step -> !(last(step) isa Latest), plan.steps)
    isempty(left) || @warn "The script does not apply the conditions on the rows."
    return script_of(tool, arguments; client=q.client, kwargs...)
end

function maple_code(data::DataFrame; client::Client=default_client(), kwargs...)
    "tool" in metadatakeys(data) || throw(
        MapleStatsError(
            "maple_code takes a query or the frame it returned; combine and joins " *
            "drop what it needs.",
        ),
    )
    "several_requests" in metadatakeys(data) && throw(
        MapleStatsError(
            "This frame took several requests; narrow the query to one data point " *
            "and institution to get its script.",
        ),
    )
    tool, arguments = metadata(data, "tool"), metadata(data, "arguments")
    return script_of(tool, arguments; client, kwargs...)
end
maple_code(; kwargs...) = x -> maple_code(x; kwargs...)

function script_of(tool, arguments; client, language="julia", lang="en")
    result = reproduce_code(tool, arguments; language, lang, client)
    scripts = get(result, :scripts, [])
    if isempty(scripts)
        notes = join(string.(get(result, :notes, [])), " ")
        throw(MapleStatsError("No $(language) script for $(tool). $(notes)"))
    end
    return String(scripts[1].code)
end
