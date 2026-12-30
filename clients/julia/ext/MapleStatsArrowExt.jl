# The on-disk store of maple_download: StatCan's CSV written as an Arrow file a
# batch of rows at a time, so the table is never held in memory.
module MapleStatsArrowExt

using Arrow: Arrow
using CSV: CSV
using MapleStats: MapleStats

const BATCH = 100_000

function MapleStats.write_store(csv, path, delim)
    rows = CSV.Rows(csv; delim, types=String)
    names = Tuple(Symbol.(MapleStats.clean_names(string.(rows.names))))
    value = findfirst(in((:value, :valeur)), names)
    function batch(lines)
        columns = [Union{Missing,String}[] for _ in names]
        numbers = Union{Missing,Float64}[]
        for line in lines, i in eachindex(columns)
            cell = line[i]
            if i == value
                number = ismissing(cell) ? nothing : tryparse(Float64, cell)
                push!(numbers, something(number, missing))
            else
                push!(columns[i], ismissing(cell) ? missing : String(cell))
            end
        end
        return NamedTuple{names}(
            Tuple(i == value ? numbers : columns[i] for i in eachindex(columns))
        )
    end
    batches = (batch(lines) for lines in Iterators.partition(rows, BATCH))
    # No dictionary encoding: Arrow.jl cannot read back the dictionaries that grow
    # from one batch to the next.
    Arrow.write(path, Arrow.Tables.partitioner(batches); file=true)
    return path
end

function MapleStats.open_store(path)
    table = Arrow.Table(path)
    names = String.(Arrow.Tables.columnnames(table))
    return names, name -> Arrow.Tables.getcolumn(table, Symbol(name))
end

end
