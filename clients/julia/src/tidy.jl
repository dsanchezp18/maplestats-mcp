# Turn a tool result into rows, the way the server's reproduce_workbook does.
# A port of rows_and_left_out() in
# src/maplestats_mcp/modules/reproduce/workbook.py; keep the two in step.
# JSON objects are AbstractDicts (JSON3.Object keeps their key order), arrays
# AbstractVectors and null `nothing`. A flattened record is a vector of
# name => value pairs, so its column order is the result's own.

const Record = Vector{Pair{String,Any}}

# Fields that describe the result, never its rows: the search does not enter them.
const NOT_SEARCHED = ("provenance", "context", "failed")

is_object(x) = x isa AbstractDict || x isa Record
is_record_list(x) = x isa AbstractVector && !isempty(x) && all(is_object, x)

entries(node::AbstractDict) = Pair{String,Any}[string(k) => v for (k, v) in pairs(node)]
entries(node::Record) = node
without_provenance(node) = filter(p -> first(p) != "provenance", entries(node))

"""
Whether an object holds a query result: its column names once, and each row as a vector
of cells. `rows` may be empty: the query then matched nothing.
"""
function is_query_table(node)
    columns, rows = get_key(node, "columns"), get_key(node, "rows")
    (columns isa AbstractVector && rows isa AbstractVector) || return false
    is_cells(row) = row isa AbstractVector && length(row) == length(columns)
    return !isempty(columns) &&
           all(c -> c isa AbstractString, columns) &&
           all(is_cells, rows)
end

"""
The query result with most rows in the payload or up to two levels inside it, as
`path => object`; the first met wins a tie, the outer levels first. `nothing` when there
is none.
"""
function query_table(payload)
    found = Pair{Vector{String},Any}[]
    frontier = Pair{Vector{String},Any}[String[] => payload]
    for _ in 1:3
        nodes = filter(p -> is_object(last(p)), frontier)
        append!(found, filter(p -> is_query_table(last(p)), nodes))
        frontier = Pair{Vector{String},Any}[
            [path; key] => value for (path, node) in nodes for
            (key, value) in entries(node) if !(key in NOT_SEARCHED)
        ]
    end
    isempty(found) && return nothing
    return found[argmax([length(get_key(last(p), "rows")) for p in found])]
end

"""A query result's column names, with a repeated one numbered."""
query_columns(table) = number_repeats(String[string(c) for c in get_key(table, "columns")])

"""
Every list of objects in the payload, three levels deep, `NOT_SEARCHED` aside, each
with the keys that lead to it. JSON3 hands out a new view on every access, so a
list is told apart by its path, not by `===`.
"""
function record_lists(payload)
    found = Pair{Vector{String},Any}[]
    frontier = Pair{Vector{String},Any}[String[] => payload]
    for _ in 1:4
        next_frontier = Pair{Vector{String},Any}[]
        for (path, node) in frontier
            if is_record_list(node)
                push!(found, path => node)
            elseif is_object(node)
                for (key, value) in entries(node)
                    key in NOT_SEARCHED && continue
                    push!(next_frontier, [path; key] => value)
                end
            end
        end
        frontier = next_frontier
    end
    return found
end

"""A list item as Python's str() writes it, which is what the other clients join."""
scalar_text(v) = string(v)
scalar_text(::Nothing) = ""
scalar_text(v::Bool) = v ? "True" : "False"

# Python writes 1234567.5 and 1e-07 where Julia writes 1.2345675e6 and 1.0e-7. A
# whole number such as 2.0 stays "2": JSON3 has already read it as an integer.
function scalar_text(v::AbstractFloat)
    mantissa, exponent... = split(string(Float64(v)), 'e')
    isempty(exponent) && return String(mantissa)
    power = parse(Int, only(exponent))
    if 0 <= power < 16
        sign = startswith(mantissa, '-') ? "-" : ""
        digits = rpad(filter(isdigit, mantissa), power + 2, '0')
        return "$(sign)$(digits[1:(power + 1)]).$(digits[(power + 2):end])"
    end
    short = endswith(mantissa, ".0") ? mantissa[1:(end - 2)] : mantissa
    return "$(short)e$(power < 0 ? '-' : '+')$(lpad(abs(power), 2, '0'))"
end

"""Nested objects become dotted names; lists become text."""
function flatten_record(record, prefix::String="")
    flat = Record()
    for (key, value) in without_provenance(record)
        name = prefix * key
        if is_object(value)
            append!(flat, flatten_record(value, name * "."))
        elseif value isa AbstractVector
            scalar = !any(v -> v isa AbstractDict || v isa AbstractVector, value)
            text = scalar ? join(scalar_text.(value), "; ") : JSON3.write(value)
            push!(flat, name => text)
        else
            push!(flat, name => value)
        end
    end
    return flat
end

"""Whether `path` leads to the list at `best_path` or to an object that holds it."""
function holds(path::Vector{String}, best_path::Vector{String})
    return length(path) < length(best_path) && best_path[1:length(path)] == path
end

"""
The result's fields outside the rows, by dotted name. `failed` (the series the source
refused, with the reasons) is kept whole; any other list or object is named only.
"""
function left_out(node, best_path::Vector{String}, path::Vector{String}=String[])
    left = Record()
    is_object(node) || return left
    for (key, value) in without_provenance(node)
        here = [path; key]
        here == best_path && continue
        # A query result's names are in its rows.
        key == "columns" && is_query_table(node) && continue
        name = join(here, ".")
        if key == "failed"
            push!(left, name => value)
        elseif is_object(value) && holds(here, best_path)
            append!(left, left_out(value, best_path, here))
        elseif is_object(value)
            push!(left, name => "[object]")
        elseif value isa AbstractVector
            push!(left, name => "[list]")
        else
            push!(left, name => value)
        end
    end
    return left
end

const NOTE_REFERENCE = r"^shared_notes\[(\d+)\]$"

"""The JSON text of `node` with each "shared_notes[i]" replaced by its text."""
function swapped_json(node, notes::Vector{String}; top::Bool=false)
    if is_object(node)
        kept = [p for p in entries(node) if !(top && first(p) == "shared_notes")]
        members = [JSON3.write(first(p)) * ":" * swapped_json(last(p), notes) for p in kept]
        return "{" * join(members, ",") * "}"
    elseif node isa AbstractVector
        return "[" * join([swapped_json(item, notes) for item in node], ",") * "]"
    elseif node isa AbstractString
        found = match(NOTE_REFERENCE, node)
        index = found === nothing ? 0 : parse(Int, found[1]) + 1
        return JSON3.write(1 <= index <= length(notes) ? notes[index] : node)
    end
    return JSON3.write(node)
end

"""
    resolve_shared_notes(payload)

The payload with each "shared_notes[i]" replaced by its text. The server states a
note, caveat, footnote or licence shared by two or more items of a list once, in a
top-level `shared_notes` list, and puts "shared_notes[i]" in each item
(shared/brief.py, share_repeated_notes), in brief and in full results alike. The
references are replaced wherever they stand as a whole value or list item, and
`shared_notes` is dropped, so it is not reported as left out. JSON3's values cannot
be changed, so the payload is written out with the texts in place and read back; a
payload without `shared_notes` comes back as it is.
"""
function resolve_shared_notes(payload)
    is_object(payload) || return payload
    notes = get_key(payload, "shared_notes")
    notes isa AbstractVector || return payload
    return JSON3.read(swapped_json(payload, String[string(n) for n in notes]; top=true))
end

"""The ways a row names its period: WDS and the Bank by date, SDMX by period."""
function row_periods(row)
    named = [get_key(row, key) for key in ("ref_period", "ref_date", "period")]
    return filter(!isnothing, named)
end

"""
Whether each computed value has its own published row, among `periods`. A quarter's
average does not: its date is the quarter's first month.
"""
function all_matched(computed, periods)
    combined =
        get_key(computed, "aggregation") !== nothing &&
        get_key(computed, "periods_per_year") !=
        get_key(computed, "source_periods_per_year")
    return !combined && all(get_key(computed, "points")) do point
        return get_key(point, "value") === nothing ||
               !isdisjoint(row_periods(point), periods)
    end
end

"""One object whose `transformed` values are put on its rows."""
function with_computed(node)
    computed, rows = get_key(node, "transformed"), get_key(node, "observations")
    (is_object(computed) && is_record_list(rows)) || return node
    # StatCan has one computed series per object, the Bank one per series code.
    one = get_key(computed, "points") !== nothing
    parts = one ? Record(["value" => computed]) : entries(computed)
    all(p -> is_object(last(p)) && is_record_list(get_key(last(p), "points")), parts) ||
        return node
    about = Record()
    for (name, part) in parts
        prefix = one ? "transformed." : "transformed.$(name)."
        append!(
            about, flatten_record(filter(p -> first(p) != "points", entries(part)), prefix)
        )
    end

    function has_series(row, name)
        return one || any(p -> first(p) == name, entries(get_key(row, "values")))
    end
    matched = all(parts) do (name, part)
        published = (row_periods(row) for row in rows if has_series(row, name))
        return all_matched(part, Set(Iterators.flatten(published)))
    end
    values_of = Dict(
        name => Dict(
            period => get_key(point, "value") for point in get_key(part, "points") for
            period in row_periods(point)
        ) for (name, part) in parts
    )
    function own_value(row, name)
        known = filter(p -> haskey(values_of[name], p), row_periods(row))
        return isempty(known) ? nothing : values_of[name][first(known)]
    end
    computed_rows = if matched
        map(rows) do row
            values = Record([n => own_value(row, n) for (n, _) in parts if has_series(row, n)])
            return Record([entries(row); "transformed" => values])
        end
    elseif one
        # Quarters or years made of months: the computed periods are the rows.
        map(get_key(computed, "points")) do point
            rest = filter(p -> first(p) != "ref_date", entries(point))
            return Record(["ref_date" => get_key(point, "ref_date"), "transformed" => rest])
        end
    else
        combined_rows(parts)
    end
    kept = filter(p -> first(p) != "transformed", entries(node))
    placed = [k => (k == "observations" ? computed_rows : v) for (k, v) in kept]
    return Record([placed; about])
end

"""One row per date of the Bank's computed series, with a value per series code."""
function combined_rows(parts::Record)
    dates = Dict{String,Record}()
    for (name, part) in parts, point in get_key(part, "points")
        values = get!(dates, get_key(point, "ref_date"), Record())
        push!(values, name => get_key(point, "value"))
    end
    return [
        Record(["ref_date" => day, "transformed" => dates[day]]) for
        day in sort!(collect(keys(dates)))
    ]
end

"""
    with_computed_values(payload)

The payload with the values of `transform` or `frequency` on its rows. The server states
them apart from the published ones, in `transformed.points`, which the row rule would
write as text. Each goes on its published row, as `transformed.value` (or
`transformed.<series code>` for the Bank's series), and `value` stays as published.
Quarters or years combined from shorter periods have no published row: they are the rows
then, without a published `value`.
"""
function with_computed_values(payload)
    is_object(payload) || return payload
    if is_record_list(get_key(payload, "series"))
        placed = [
            k => (k == "series" ? map(with_computed, v) : v) for (k, v) in entries(payload)
        ]
        return with_computed(Record(placed))
    end
    return with_computed(payload)
end

"""FastMCP wraps a list result under "result"."""
function unwrap_result(payload)
    is_object(payload) || return payload
    inner = get_key(payload, "result")
    return inner isa AbstractVector ? inner : sheet_table(payload)
end

"""
A sheet's `header` and rows of cells as a query result. A cell without a heading is
column_N, and a short row is filled with blanks.
"""
function sheet_table(payload)
    cells = get_key(payload, "cells")
    if get_key(payload, "rows") == [] &&
        cells isa AbstractVector &&
        !isempty(cells) &&
        all(row -> row isa AbstractVector, cells)
        # A static ISQ table: its lines are `cells`, and none of them is the heading.
        rest = filter(p -> !(first(p) in ("cells", "columns", "rows")), entries(payload))
        payload = Record([rest; "rows" => cells; "header" => Any[nothing]])
    end
    rows, above = get_key(payload, "rows"), get_key(payload, "header_rows")
    header = get_key(payload, "header")
    if header === nothing && above isa AbstractVector && !isempty(above)
        header = last(above)
    end
    is_sheet =
        header isa AbstractVector &&
        !isempty(header) &&
        get_key(payload, "columns") === nothing &&
        rows isa AbstractVector &&
        all(row -> row isa AbstractVector, rows)
    is_sheet || return payload
    width = maximum(length, Any[header, rows...])
    cell(row, i) = i <= length(row) ? row[i] : nothing
    name(i) = cell(header, i) in (nothing, "") ? "column_$(i)" : string(header[i])
    kept = filter(p -> !(first(p) in ("header", "header_rows", "rows")), entries(payload))
    columns = String[name(i) for i in 1:width]
    filled = Any[Any[cell(row, i) for i in 1:width] for row in rows]
    return Record([kept; "columns" => columns; "rows" => filled])
end

# The names tools give the list that is the data, whatever describes it beside it (its
# columns, flags, files or series), best first.
const TABLES = (
    "rows",
    "records",
    "observations",
    "ranked",
    "awards",
    "projects",
    "occurrences",
    "candidates",
    "groups",
    "averages",
)

"""
The path and items of the list the result names as its data, else of its longest list of
objects, or `nothing`. Until 2026-12-25 a short result lost to the longer list that
describes it. A named list that is empty means that nothing was found.
"""
function main_list(payload, lists)
    for name in TABLES
        own = findfirst(found -> first(found) == [name], lists)
        own === nothing || return lists[own]
    end
    if is_object(payload)
        by_series = is_record_list(get_key(payload, "series"))
        for name in ("rows", "records", "observations")
            value = get_key(payload, name)
            name == "observations" && by_series && continue
            value isa AbstractVector && isempty(value) && return String[] => Record[]
        end
    end
    return isempty(lists) ? nothing : lists[argmax(length.(last.(lists)))]
end

# Inner lists that are the data of their parent: a repeated parent is what is wanted.
const DATA_LISTS = ("observations", "values", "points", "data", "rows", "series")

"""
The warning that a figure of the outer objects is on several rows, or `nothing`. An award
listed once per co-applicant has its amount on each of those rows.
"""
function repeated_text(payload)
    payload = unwrap_result(payload)
    query_table(payload) === nothing || return nothing
    main = main_list(payload, record_lists(payload))
    (main === nothing || isempty(last(main))) && return nothing
    best = last(main)
    keys = unique(k for row in best for (k, v) in entries(row) if is_record_list(v))
    isempty(keys) && return nothing
    function inner_size(row, key)
        value = get_key(row, key)
        return is_record_list(value) ? length(value) : 0
    end
    key = keys[argmax([sum(inner_size(row, k) for row in best) for k in keys])]
    figures = unique(
        k for row in best if inner_size(row, key) > 1 for
        (k, v) in entries(row) if v isa Real && !(v isa Bool)
    )
    (key in DATA_LISTS || isempty(figures)) && return nothing
    return "Each of the $(length(best)) items has one row per entry of its `$(key)`, so its " *
           "own figures ($(join(first(figures, 3), ", "))) repeat: keep one row per item " *
           "before a sum."
end

"""
    rows_and_left_out(payload) -> (rows, left_out)

The table a result holds and what it leaves out. A query result (`columns` with `rows`
as lists of cells) is the table when there is one, else the result's `rows`, else its
largest list of objects.
When each object holds its own list of objects (a series and its observations), every
inner object is one row carrying the outer fields; an outer object without any keeps one
row. A result whose only filled list is `failed` has no rows.
"""
function rows_and_left_out(payload)
    payload = unwrap_result(payload)
    table = query_table(payload)
    main = table === nothing ? main_list(payload, record_lists(payload)) : nothing
    if table !== nothing
        # A query result is the data, however long the lists beside it, and even empty.
        path, node = table
        best_path = [path; "rows"]
        columns = query_columns(node)
        best = Record[Record(columns .=> row) for row in get_key(node, "rows")]
    elseif main !== nothing
        best_path, best = main
    elseif !is_object(payload)
        return (Record[], Record())
    elseif is_record_list(get_key(payload, "failed"))
        # The source refused every series: there is no row, and `failed` says why.
        return (Record[], left_out(payload, String[]))
    else
        single = without_provenance(payload)
        return (isempty(single) ? Record[] : [flatten_record(single)], Record())
    end
    left = left_out(payload, best_path)
    # Any object may hold the inner list: the first series can be the empty one.
    child_keys = unique(k for row in best for (k, v) in entries(row) if is_record_list(v))
    isempty(child_keys) && return (Record[flatten_record(row) for row in best], left)

    function children(row, key)
        value = get_key(row, key)
        return is_record_list(value) ? value : []
    end
    sizes = [sum(length(children(row, k)) for row in best) for k in child_keys]
    key = child_keys[argmax(sizes)]
    outers = [
        flatten_record(filter(p -> first(p) != key, entries(parent))) for parent in best
    ]
    taken = Set(first(p) for outer in outers for p in outer)
    # An inner field that shares an outer field's name is told apart by its list.
    apart(name) = name in taken ? "$(key).$(name)" : name
    rows = Record[]
    for (parent, outer) in zip(best, outers)
        inner = children(parent, key)
        # An object with no inner rows keeps one row, so the series stays visible.
        isempty(inner) && push!(rows, outer)
        for child in inner
            fields = Record([
                apart(name) => value for (name, value) in flatten_record(child)
            ])
            push!(rows, vcat(outer, fields))
        end
    end
    return (rows, left)
end

function get_key(node, key::String)
    for (k, v) in entries(node)
        string(k) == key && return v
    end
    return nothing
end

"""snake_case, ASCII only, as janitor::clean_names does."""
function clean_name(name::AbstractString)
    plain = filter(isascii, Unicode.normalize(String(name); stripmark=true, compat=true))
    split = replace(plain, r"([a-z0-9])([A-Z])" => s"\1_\2")
    cleaned = strip(replace(lowercase(split), r"[^0-9a-z]+" => "_"), '_')
    return isempty(cleaned) ? "x" : String(cleaned)
end

"""clean_name for each, with names that clean alike numbered from 2."""
clean_names(names::AbstractVector{<:AbstractString}) = number_repeats(clean_name.(names))

"""The names, with a repeated one given the first free number from 2."""
function number_repeats(names::AbstractVector{<:AbstractString})
    taken = Set{String}()
    out = String[]
    for name in names
        candidate, suffix = name, 2
        while candidate in taken
            candidate = "$(name)_$(suffix)"
            suffix += 1
        end
        push!(taken, candidate)
        push!(out, candidate)
    end
    return out
end

"""
One column's cells as a vector. JSON writes 2.0 and 2 alike, so a column of numbers can
mix whole and decimal ones: it is read as Float64. Booleans stay Bool.
"""
function column_vector(values)
    narrowed = identity.(values)
    is_number(v) = v isa Real && !(v isa Bool)
    if !isconcretetype(nonmissingtype(eltype(narrowed))) &&
        all(v -> ismissing(v) || is_number(v), narrowed)
        return [ismissing(v) ? missing : Float64(v) for v in narrowed]
    end
    return narrowed
end

"""The rows' field names in first-seen order; a query without rows still has them."""
function column_names(payload, rows::Vector{Record})
    table = isempty(rows) ? query_table(unwrap_result(payload)) : nothing
    table === nothing || return query_columns(last(table))
    return unique(String[first(p) for row in rows for p in row])
end

"""Flat records as a DataFrame: one column per name."""
function rows_to_frame(rows::Vector{Record}, columns=column_names(nothing, rows))
    frame = DataFrame()
    for (column, name) in zip(columns, clean_names(columns))
        values = map(rows) do row
            at = findfirst(p -> first(p) == column, row)
            value = at === nothing ? missing : last(row[at])
            return value === nothing ? missing : value
        end
        frame[!, name] = column_vector(values)
    end
    return frame
end

"""The result's provenance, or its first item's for a list result."""
function result_provenance(payload)
    payload = unwrap_result(payload)
    if is_record_list(payload)
        payload = payload[1]
    end
    is_object(payload) || return Dict{String,Any}()
    found = get_key(payload, "provenance")
    return is_object(found) ? found : Dict{String,Any}()
end

# The fields that say rows were cut, as the server's result models name them. A flag
# decides alone; without one, the count of matches is compared with the rows returned.
const CUT_FLAGS = (
    "truncated", "has_more", "more_groups", "more_hits", "exceeded_transfer_limit"
)
const MATCHED = (
    "matching_rows",
    "total_matched",
    "total_matches",
    "total_matching",
    "rows_matched",
    "records_matched",
    "number_matched",
    "matched_count",
    "reports_matched",
    "total_count",
    "total_rows",
)
const RETURNED = (
    "returned_count", "returned", "rows_returned", "records_returned", "number_returned"
)
# The server's words for rows it left out, in either language. A full result carries no
# flag when the server trims it to its byte budget: only `provenance.limits` says so.
const CUT_WORDS = r"Trimmed to fit|Returned the most recent|cut at|Réponse réduite|Seules les"i

# False when the server stopped before the end of the source, or a period asked for is not
# published: what is missing is not in its counts.
const COMPLETE = ("complete", "scan_complete")

"""How the result says that rows were cut, or `nothing` when it does not."""
function cut_text(payload)
    flags = [name for name in CUT_FLAGS if get_key(payload, name) isa Bool]
    if !isempty(flags)
        cut = filter(name -> get_key(payload, name), flags)
        isempty(cut) && return nothing
        return "The server cut the result ($(first(cut)) is true)."
    end
    is_count(value) = value isa Integer && !(value isa Bool)
    counts(names) = filter(is_count, [get_key(payload, name) for name in names])
    matched, returned = counts(MATCHED), counts(RETURNED)
    rows = get_key(payload, "rows")
    isempty(returned) && rows isa AbstractVector && (returned = [length(rows)])
    (isempty(matched) || isempty(returned)) && return nothing
    first(returned) < first(matched) || return nothing
    return "$(first(returned)) of $(first(matched)) rows returned."
end

"""Whether the server cut rows or stopped before the end of what was asked."""
function was_cut(payload)
    is_object(payload) || return false
    limits = string(something(get_key(result_provenance(payload), "limits"), ""))
    return cut_text(payload) !== nothing ||
           occursin(CUT_WORDS, limits) ||
           any(name -> get_key(payload, name) === false, COMPLETE)
end

"""
What the caller must know of a partial result: the series the server could not return,
with the reasons, and rows it cut. `nothing` when there is neither. `provenance.limits`
alone is no reason to warn: it can state a tool's standing caps. It is quoted when rows
were cut or not read, and when the result has no rows (`empty`): it can then say which
argument is missing, such as a workbook's sheet.
"""
function warning_text(payload; empty::Bool=false)
    is_object(payload) || return nothing
    parts = String[]
    failed = get_key(payload, "failed")
    if is_record_list(failed)
        named = map(first(failed, 5)) do item
            which = join(["$(k) $(v)" for (k, v) in entries(item) if k != "reason"], " ")
            return "$(which): $(something(get_key(item, "reason"), "no reason given"))"
        end
        more = length(failed) > 5 ? "; and $(length(failed) - 5) more" : ""
        push!(parts, "$(length(failed)) series not returned ($(join(named, "; "))$(more)).")
    end
    stated(name) = something(get_key(result_provenance(payload), name), "")
    limits, coverage = stated("limits"), stated("coverage")
    said = String[]
    cut = cut_text(payload)
    if cut === nothing && occursin(CUT_WORDS, string(limits))
        cut = "The server cut the result."
    end
    cut === nothing || push!(said, cut)
    unread = filter(name -> get_key(payload, name) === false, collect(COMPLETE))
    if !isempty(unread)
        push!(
            said,
            "The result does not cover all that was asked for ($(first(unread)) is false).",
        )
        isempty(coverage) || push!(said, "Coverage: $(coverage)")
    end
    if empty && isempty(parts) && isempty(said) && !isempty(limits)
        push!(said, "No rows returned.")
    end
    isempty(said) || isempty(limits) || push!(said, "Limits: $(limits)")
    append!(parts, said)
    return isempty(parts) ? nothing : join(parts, " ")
end

function find_citations!(found::Vector{String}, node)
    if is_object(node)
        value = get_key(node, "citation")
        value isa AbstractString && !(value in found) && push!(found, String(value))
        foreach(p -> find_citations!(found, last(p)), entries(node))
    elseif node isa AbstractVector
        foreach(child -> find_citations!(found, child), node)
    end
    return found
end

"""Each distinct citation in the result, else one built from provenance."""
function result_citation(payload)
    found = find_citations!(String[], payload)
    isempty(found) || return found
    source = result_provenance(payload)
    isempty(source) && return String[]
    parts = ["Source: $(something(get_key(source, "source"), "unknown"))."]
    url = get_key(source, "url")
    url === nothing || push!(parts, string(url))
    queried = get_key(source, "queried_at")
    queried === nothing || push!(parts, "(queried $(queried))")
    return [join(parts, " ")]
end
