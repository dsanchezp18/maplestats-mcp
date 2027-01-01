# A whole StatCan table, downloaded once and kept on disk as an Arrow file, which is
# memory-mapped: filtering reads only the columns it filters on. Writing and reading
# that file is the extension in ext/, loaded by `using Arrow, CSV`.

# Methods are added by the extension.
function write_store end
function open_store end

"""
    MapleTable

A full table on disk, from [`maple_download`](@ref). `filter` and `last` narrow it
without reading it, as for a [`Query`](@ref); `collect` or `DataFrame` returns the
matching rows. Column names are those of [`maple_table`](@ref) (`ref_date`, the first
day of the period, `geography`, the dimensions, `value`, `unit`, `scale`,
`vector_id`); `filter` also takes them as the table writes them.
"""
struct MapleTable
    path::String
    product_id::Int
    lang::String
    conditions::Vector{Pair{String,Any}}
end

function narrow(t::MapleTable, added)
    conditions = [t.conditions; added]
    return MapleTable(t.path, t.product_id, t.lang, conditions)
end

function DataFrames.subset(t::MapleTable, args::Pair...; skipmissing::Bool=true)
    return narrow(t, Pair{String,Any}[columnwise(a) for a in args])
end

Base.filter(t::MapleTable; kwargs...) = narrow(t, as_conditions(kwargs))
Base.filter(p::Pair, t::MapleTable) = narrow(t, [string(first(p)) => last(p)])
Base.filter(f::Function, t::MapleTable) = narrow(t, ["" => f])

function Base.last(t::MapleTable, n::Integer)
    n >= 1 || throw(MapleStatsError("last takes one positive whole number."))
    return narrow(t, ["" => Latest(Int(n))])
end

function Base.show(io::IO, t::MapleTable)
    println(io, "MapleStats table ", t.product_id, " on disk: ", t.path)
    for (name, condition) in t.conditions
        show_condition(io, name, condition)
    end
    return print(io, "Read the rows with collect or DataFrame.")
end

function product_id(table)
    digits = filter(isdigit, string(table))
    length(digits) in (8, 10) ||
        throw(MapleStatsError("\"$(table)\" is not a table number such as \"14-10-0287\"."))
    return parse(Int, digits[1:8])
end

cache_dir() = get(ENV, "MAPLESTATS_CACHE", joinpath(first(DEPOT_PATH), "maplestats"))

"""Remove the work folder; the CSV stays mapped until it is collected."""
function remove_work(work)
    GC.gc()
    try
        rm(work; recursive=true, force=true)
    catch err
        err isa Base.IOError || rethrow()
        @warn "Could not remove $(work); delete it later."
    end
    return nothing
end

"""Save StatCan's zip to `path`; a bot check is reported, never worked around."""
function fetch_zip(url, path)
    response = open(path, "w") do io
        return HTTP.get(
            url,
            ["user-agent" => "maplestats-julia/$(CLIENT_VERSION)"];
            response_stream=io,
            status_exception=false,
            retry=false,
        )
    end
    headers = [lowercase(String(k)) => String(v) for (k, v) in response.headers]
    zipped = open(io -> read(io, 2), path) == UInt8['P', 'K']
    response.status == 200 &&
        zipped &&
        header(headers, "cf-mitigated") === nothing &&
        return path
    return throw(
        MapleStatsError(
            "Statistics Canada did not send the file (HTTP $(response.status)), as when " *
            "it asks for a person to pass a bot check. Download $(url) in a web " *
            "browser, then pass it as maple_download(table; zip=\"path/to/file.zip\").",
        ),
    )
end

"""
    maple_download(table; lang = "en", zip = nothing, refresh = false, dir, client)

Download a whole StatCan table once, keep it on disk and return a [`MapleTable`](@ref)
to filter. Needs `using Arrow, CSV`. The file is cached in `dir` (`MAPLESTATS_CACHE`,
else `maplestats` in the Julia depot); `refresh = true` downloads it again. StatCan
answers some networks with a bot check: then download the zip in a browser and pass
its path as `zip`.

```julia
using MapleStats, Arrow, CSV
maple_download("14-10-0287") |>
    filter("Geography" => "Canada") |>
    filter("Labour force characteristics" => "Unemployment rate") |>
    t -> last(t, 12) |>
    DataFrame
```
"""
function maple_download(
    table;
    lang="en",
    zip=nothing,
    refresh::Bool=false,
    dir::AbstractString=cache_dir(),
    client::Union{Nothing,Client}=nothing,
)
    Base.get_extension(@__MODULE__, :MapleStatsArrowExt) === nothing && throw(
        MapleStatsError(
            "maple_download needs Arrow and CSV: run `using Pkg; " *
            "Pkg.add([\"Arrow\", \"CSV\"])` once, then `using Arrow, CSV`.",
        ),
    )
    id = product_id(table)
    path = joinpath(dir, "$(id)-$(lang).arrow")
    store = MapleTable(path, id, lang, Pair{String,Any}[])
    isfile(path) && !refresh && zip === nothing && return store
    zip === nothing || isfile(zip) || throw(MapleStatsError("No file at $(zip)."))
    mkpath(dir)
    work = mktempdir(dir; cleanup=false)
    try
        archive = zip
        if archive === nothing
            link = call_server_tool(
                something(client, default_client()),
                "wds_get_full_table_download",
                Dict("product_id" => id, "lang" => lang),
            )
            archive = fetch_zip(String(link.download_url), joinpath(work, "table.zip"))
        end

        # Only the data file is taken out, into an empty folder.
        member = "$(id).csv"
        command = `$(p7zip()) e -y -o$(work) $(abspath(archive)) $(member)`
        run(pipeline(command; stdout=devnull))
        csv = joinpath(work, member)
        isfile(csv) || throw(MapleStatsError("No $(member) in $(archive)."))
        part = joinpath(work, "table.arrow")
        write_store(csv, part, lang == "fr" ? ';' : ',')

        # Windows keeps a mapped file from being replaced until it is collected.
        GC.gc()
        mv(part, path; force=true)
    finally
        remove_work(work)
    end
    return store
end

# StatCan's CSV names, as maple_table() names the same things.
const SAME_NAMES = Dict(
    "en" => Dict(
        "geo" => "geography",
        "uom" => "unit",
        "scalar_factor" => "scale",
        "vector" => "vector_id",
    ),
    "fr" => Dict(
        "periode_de_reference" => "ref_date",
        "geo" => "geographie",
        "unite_de_mesure" => "unit",
        "facteur_scalaire" => "scale",
        "vecteur" => "vector_id",
        "valeur" => "value",
        "statut" => "status",
        "symbole" => "symbol",
    ),
)

"""
"2026" or "2026-09" as the first day of the period, the date maple_table() gives; a
fiscal year "2025/2026" is the start of its first year.
"""
function first_day(period)
    ismissing(period) && return missing
    text = String(period)
    length(text) == 10 && return text
    occursin(r"^\d{4}-\d{2}$", text) && return text * "-01"
    return first(text, 4) * "-01-01"
end

function vector_number(code)
    ismissing(code) && return missing
    return something(tryparse(Int, lstrip(String(code), ['v', 'V'])), missing)
end

function whole_number(text)
    ismissing(text) && return missing
    return something(tryparse(Int, String(text)), missing)
end

"""The provenance of a full-table file, with the fields a server result has."""
function file_provenance(t::MapleTable)
    language = t.lang == "fr" ? "fra" : "eng"
    number = lpad(t.product_id, 8, '0')
    return (;
        source="statcan-full-table",
        url="https://www150.statcan.gc.ca/n1/tbl/csv/$(number)-$(language).zip",
        queried_at=string(unix2datetime(mtime(t.path))) * "Z",
        as_of=nothing,
        freshness=nothing,
        coverage=nothing,
        limits=nothing,
        cached=true,
        lang=t.lang,
        schema_name=nothing,
        licence="Statistics Canada Open Licence " *
                "(https://www.statcan.gc.ca/en/reference/licence). " *
                "Attribution: 'Source: Statistics Canada.'",
        commercial_use="allowed",
        caveats=String[],
        reproduce=nothing,
    )
end

"""A file column read through `f`, one cell at a time."""
struct Converted{F,V} <: AbstractVector{Any}
    f::F
    values::V
end
Base.size(c::Converted) = size(c.values)
Base.getindex(c::Converted, i::Int) = c.f(c.values[i])

"""The store's columns under the names and types of maple_table()."""
function open_table(t::MapleTable)
    stored, column = open_store(t.path)
    renamed = SAME_NAMES[t.lang == "fr" ? "fr" : "en"]
    names = String[get(renamed, name, name) for name in stored]
    source = Dict(zip(names, stored))
    function read(name)
        values = column(source[name])
        name == "ref_date" && return Converted(first_day, values)
        name == "vector_id" && return Converted(vector_number, values)
        name == "decimals" && return Converted(whole_number, values)
        return values
    end
    return names, read
end

"""`collect(table)`: the rows of a downloaded table that pass, as a DataFrame."""
function Base.collect(t::MapleTable)
    names, column = open_table(t)
    period_name = first(names)
    keep = trues(length(column(period_name)))

    # Column steps mark rows without reading the table; from the first row test on,
    # the steps run on the rows.
    done = 0
    for (name, condition) in t.conditions
        if condition isa Latest
            period = column(period_name)
            dates = sort!(unique(String(period[i]) for i in findall(keep)); rev=true)
            newest = Set(first(dates, condition.n))
            keep .&= [String(p) in newest for p in period]
        elseif condition isa Columnwise
            tested = map(condition.columns) do name
                found = column_for(names, name)
                values = plain.(column(found))
                return found == period_name ? as_period.(values) : values
            end
            keep .&= passing(condition.test, tested...)
        elseif name == ""
            break
        else
            found = column_for(names, name)
            period = found == period_name
            keep .&= [passes(condition, plain(v), period) for v in column(found)]
        end
        done += 1
    end
    rows = findall(keep)
    frame = DataFrame()
    for name in names
        values = column(name)
        frame[!, name] = column_vector(Any[plain(values[i]) for i in rows])
    end
    frame = dated!(apply_steps(frame, t.conditions[(done + 1):end]))

    number = lpad(t.product_id, 8, '0')
    table = "$(number[1:2])-$(number[3:4])-$(number[5:8])-01"
    saved = Date(unix2datetime(mtime(t.path)))
    citation = "Statistics Canada. Table $(table). Full-table file saved $(saved)."
    metadata!(frame, "citation", [citation]; style=:note)
    metadata!(frame, "provenance", file_provenance(t); style=:note)
    metadata!(frame, "tool", "wds_get_full_table_download"; style=:note)
    arguments = Dict{String,Any}("product_id" => t.product_id, "lang" => t.lang)
    metadata!(frame, "arguments", arguments; style=:note)
    return frame
end

DataFrames.DataFrame(t::MapleTable) = collect(t)

"""A cell as an ordinary value, not a view into the file."""
plain(v) = v isa AbstractString ? String(v) : v
