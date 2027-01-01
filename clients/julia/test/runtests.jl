# The client against recorded responses from the hosted server (no network),
# plus one live call when MAPLESTATS_LIVE=1.

using MapleStats
using MapleStats:
    clean_names,
    resolve_shared_notes,
    rows_and_left_out,
    rows_to_frame,
    with_computed_values
using Arrow, CSV
using HTTP: HTTP
using p7zip_jll: p7zip
using DataFrames: subset
using JSON3
using Test

const FIXTURES = joinpath(@__DIR__, "fixtures")
const ROW_RULES = JSON3.read(read(joinpath(FIXTURES, "row_rules.json"), String))
const COMPUTED = JSON3.read(read(joinpath(FIXTURES, "computed_values.json"), String))
const SESSION = "test-session"
const REQUESTS = JSON3.read(read(joinpath(FIXTURES, "requests.json"), String))

"""A recorded SSE body, its JSON-RPC id changed to the one the client sent."""
function recorded(name, request_id)
    text = read(joinpath(FIXTURES, "$(name).sse"), String)
    return replace(text, r"\"id\":\d+" => "\"id\":$(request_id)"; count=1)
end

"""Which recording answers a tools/call, matched on tool name and arguments."""
function fixture_for(params)
    tool, arguments = params.name, params.arguments
    if tool == "call_tool"
        tool, arguments = arguments.name, arguments.arguments
    end
    # lang = "en" is the server's default; the recordings leave it out.
    sent = Dict(string(k) => v for (k, v) in pairs(arguments) if !(k == :lang && v == "en"))
    for (name, request) in pairs(REQUESTS)
        recorded_arguments = Dict(string(k) => v for (k, v) in pairs(request.arguments))
        request.tool == tool && recorded_arguments == sent && return string(name)
    end
    return error("No recording for $(tool) $(JSON3.write(arguments))")
end

"""
The recording that answers a tools/call, as the real server would choose it.

A call_tool without detail = "full" gets the server's brief result, where a list of
six or more rows is CSV text; the long recordings have a _brief twin for that. Every
other recording is the same whatever `detail` says.
"""
function answer_for(params)
    name = fixture_for(params)
    asked_full =
        params.name != "call_tool" || get(params.arguments, :detail, nothing) == "full"
    brief = "$(name)_brief"
    return !asked_full && isfile(joinpath(FIXTURES, "$(brief).sse")) ? brief : name
end

"""Records what the client sent; answers from fixtures or an override."""
mutable struct FakeServer
    seen::Vector{Any}
    override::Union{Nothing,Function}
end
FakeServer() = FakeServer([], nothing)

const SSE = ["content-type" => "text/event-stream"]
const SEARCH_COLUMNS = ["name", "description", "arguments", "input_schema"]
const SCALE_NOTE = "Values are in thousands: multiply value by scale_multiplier for the full figure."
const LATEST_NOTE = "The latest period is preliminary and may be revised."
const WDS_LONG_COLUMNS = [
    "product_id",
    "coordinate",
    "vector_id",
    "context_citation",
    "context_table_id",
    "context_table_title",
    "context_table_url",
    "context_series_title",
    "context_unit",
    "context_scale",
    "context_frequency",
    "context_geography",
    "context_members",
    "context_table_release_time",
    "context_first_period",
    "context_last_period",
    "context_notes",
    "transformed",
    "ref_period",
    "value",
    "decimals",
    "scalar_factor_code",
    "scale_multiplier",
    "symbol_code",
    "status_code",
    "security_level_code",
    "release_time",
    "symbol",
    "status",
    "security_level",
]

function (server::FakeServer)(url, headers, body; timeout)
    push!(server.seen, (url=url, headers=Dict(headers), body=JSON3.read(body)))
    if server.override !== nothing
        answer = server.override(JSON3.read(body))
        answer === nothing || return answer
    end
    message = JSON3.read(body)
    if message.method == "initialize"
        return (200, [SSE; "mcp-session-id" => SESSION], recorded("initialize", message.id))
    end
    message.method == "notifications/initialized" && return (202, Pair{String,String}[], "")
    @assert Dict(headers)["mcp-session-id"] == SESSION
    return (200, SSE, recorded(answer_for(message.params), message.id))
end

"""A tool error as the server sends it: an isError result in one event."""
function error_reply(id, text)
    block = Dict("type" => "text", "text" => text)
    result = Dict("content" => [block], "isError" => true)
    reply = Dict("jsonrpc" => "2.0", "id" => id, "result" => result)
    return (200, SSE, "data: $(JSON3.write(reply))\n\n")
end

"""An override that answers every tool call with `payload`."""
function answer_with(payload)
    return function (message)
        message.method == "tools/call" || return nothing
        result = Dict("structuredContent" => payload, "content" => [])
        reply = Dict("jsonrpc" => "2.0", "id" => message.id, "result" => result)
        return (200, SSE, "data: $(JSON3.write(reply))\n\n")
    end
end

# What a server that does not know `detail` says, word for word: the project's own
# validation message, as the v0.5.0 server gave it (a call_tool error names the inner
# tool and lists that tool's parameters), in English and in French.
const OLD_SERVER_ERRORS = [
    "detail is not a parameter of this tool; parameters: query",
    string(
        "[invalid_input] Invalid input: boc_get_observations: detail is not a ",
        "parameter of this tool; parameters: aggregation, lang, recent, series_names ",
        "Fix: correct the argument named above.",
    ),
    "detail n'est pas un paramètre de cet outil; paramètres : query",
    string(
        "[invalid_input] Entrée invalide\u00a0: boc_get_observations\u00a0: detail ",
        "n'est pas un paramètre de cet outil; paramètres\u00a0: lang, recent, ",
        "series_names Solution\u00a0: corrigez l'argument nommé ci-dessus.",
    ),
]

# Errors that mention `detail` or an unknown argument without being that refusal: a
# current server's invalid-arguments error quotes a tool's parameters (one is called
# "details"), and the earlier loose wording ("Unexpected argument: detail").
const NOT_THE_REFUSAL = [
    string(
        "Invalid input: some_tool: kind is not a parameter of this tool; ",
        "parameters: details, lang",
    ),
    "Invalid input: some_tool: detail must be one of 'brief' or 'full' (got 'x')",
    "Unexpected argument: detail",
    "Unknown series: detail",
    "No detail found for FXUSDCAD.",
]

methods_sent(server) = [entry.body.method for entry in server.seen]
fake_client(server) = Client(; url="https://test.invalid/mcp", transport=server)
function boc(client; series="FXUSDCAD")
    return call_tool("boc_get_observations"; client, series_names=[series], recent=3)
end

@testset "MapleStats client" begin
    @testset "an IRCC query sends single values and an empty group_by" begin
        query = maple_ircc("T"; group_by=String[], client=fake_client(FakeServer()))
        narrowed = filter("province_territory" => "Alberta", query)
        requests, _ = MapleStats.federal_plan(narrowed)
        @test requests[1]["filters"] == Dict("province_territory" => "Alberta")
        @test requests[1]["group_by"] == String[]
    end

    @testset "an IRCC year total is not passed off as part of the year" begin
        frame = MapleStats.DataFrame(; ref_date=["2024-01-01"], value=[1])
        steps = ["ref_date" => d -> d <= "2024-06-30"]
        @test_throws MapleStatsError MapleStats.refuse_partial(frame, "year", steps)
    end

    @testset "a trade reply that was cut is asked again in shorter periods" begin
        server = FakeServer()
        server.override = function (message)
            message.method == "tools/call" || return nothing
            asked = message.params.arguments
            asked.name == "cimt_get_periods" && return answer_with(
                Dict("first_period" => "2026-01", "latest_period" => "2026-04")
            )(
                message
            )
            sent = asked.arguments
            whole = sent.from_period == "2026-01" && sent.to_period == "2026-04"
            return answer_with(
                Dict(
                    "rows" => [Dict("period" => sent.from_period, "value_cad" => 1)],
                    "truncated" => whole,
                    "returned_count" => 1,
                    "total_count" => 2,
                ),
            )(
                message
            )
        end
        data = collect(maple_trade("imports", "87"; client=fake_client(server)))
        @test string.(data.ref_date) == ["2026-01-01", "2026-03-01"]
    end

    @testset "census, climate and country queries ask what filter says" begin
        client = fake_client(FakeServer())
        plan(q) = first(MapleStats.federal_plan(q))[1]
        census = filter(maple_census(1; client); geography="Calgary")
        @test plan(census)["geography_codes"] == ["Calgary"]
        numbered = filter("characteristic_code" => 1, maple_census(; client))
        numbered = filter("geography" => "Calgary", numbered)
        @test plan(numbered)["characteristic_codes"] == ["1"]
        @test plan(last(maple_climate("3031092"; client), 5))["sortby"] == "-LOCAL_DATE"
        world = maple_worldbank("X"; compare="G7", client)
        @test plan(last(world, 3))["most_recent"] == 3
        @test plan(maple_oecd("inflation"; client))["start_period"] == "1950"
    end

    @testset "World Bank rows name the indicator, which states the unit" begin
        server = FakeServer()
        country = Dict(
            "country_code" => "CAN",
            "country_name" => "Canada",
            "observations" => [Dict("year" => 2025, "value" => 1)],
        )
        server.override = answer_with(
            Dict("indicator_name" => "Population, total", "countries" => [country])
        )
        data = collect(maple_worldbank("SP.POP.TOTL"; client=fake_client(server)))
        @test data.indicator == ["Population, total"]
    end

    @testset "one session; tools go through call_tool" begin
        server = FakeServer()
        client = fake_client(server)
        boc(client)
        boc(client)
        @test methods_sent(server) ==
            ["initialize", "notifications/initialized", "tools/call", "tools/call"]
        call = server.seen[3].body.params
        @test call.name == "call_tool"
        @test call.arguments.name == "boc_get_observations"
        @test server.seen[3].headers["mcp-protocol-version"] == "2025-06-18"
        @test startswith(server.seen[1].headers["user-agent"], "maplestats-julia/")
    end

    @testset "search_tools returns a DataFrame" begin
        server = FakeServer()
        found = search_tools("bank of canada exchange rate"; client=fake_client(server))
        @test names(found) == SEARCH_COLUMNS
        @test size(found, 1) > 0
        @test any(startswith.(found.name, "boc_"))
        @test !isempty(JSON3.read(found.input_schema[1]).properties)
        @test all(ismissing, found.arguments)
        call = server.seen[3].body.params
        @test call.name == "search_tools"
        @test call.arguments.detail == "full"
    end

    @testset "a brief search keeps the argument signature" begin
        found = search_tools(
            "bank of canada exchange rate"; detail="brief", client=fake_client(FakeServer())
        )
        @test names(found) == SEARCH_COLUMNS
        @test size(found, 1) > 0
        @test startswith(found.arguments[1], "{")
        @test all(ismissing, found.input_schema)
    end

    for refusal in OLD_SERVER_ERRORS
        @testset "search falls back on a server without detail: $(refusal)" begin
            # A server before the compact search rejects `detail` and answers the full
            # form.
            server = FakeServer()
            server.override = function (message)
                message.method == "tools/call" || return nothing
                if haskey(message.params.arguments, :detail)
                    return error_reply(message.id, refusal)
                end
                return (200, SSE, recorded("search_tools", message.id))
            end
            found = search_tools("bank of canada exchange rate"; client=fake_client(server))
            @test size(found, 1) > 0
            @test !ismissing(found.input_schema[1])
            @test !haskey(server.seen[end].body.params.arguments, :detail)
        end

        @testset "data calls fall back on a server without detail: $(refusal)" begin
            # A server before 0.6.0 does not know call_tool's `detail`; it answers in
            # full.
            server = FakeServer()
            server.override = function (message)
                message.method == "tools/call" || return nothing
                if haskey(message.params.arguments, :detail)
                    return error_reply(message.id, refusal)
                end
                return nothing
            end
            client = fake_client(server)
            df = get_data(
                "boc_get_observations"; client, series_names=["FXUSDCAD"], recent=3
            )
            @test size(df, 1) == 3
            calls = [e.body.params for e in server.seen if e.body.method == "tools/call"]
            @test length(calls) == 2
            @test calls[1].arguments.detail == "full"
            @test calls[2].name == "call_tool"
            @test !haskey(calls[2].arguments, :detail)
            @test calls[2].arguments.arguments.recent == 3
            # The raw call falls back the same way.
            @test boc(client).provenance.source == "boc"
        end
    end

    for message in NOT_THE_REFUSAL
        @testset "a detail-only error is not repeated: $(message)" begin
            # The tool's own error, not a refusal of the argument: one call each for
            # the raw call, the data call and the search, and each throws.
            server = FakeServer()
            server.override = function (request)
                request.method == "tools/call" || return nothing
                return error_reply(request.id, message)
            end
            client = fake_client(server)
            attempts = [
                () -> boc(client),
                () -> get_data(
                    "boc_get_observations"; client, series_names=["FXUSDCAD"], recent=3
                ),
                () -> search_tools("bank of canada exchange rate"; client),
            ]
            for attempt in attempts
                error = try
                    attempt()
                    nothing
                catch caught
                    caught
                end
                @test error isa MapleStatsError
            end
            @test count(==("tools/call"), methods_sent(server)) == 3
        end
    end

    @testset "the repeat without detail is made once" begin
        # A server that refuses `detail` and then fails the repeat too: two calls, then
        # the error reaches the caller.
        server = FakeServer()
        server.override = function (request)
            request.method == "tools/call" || return nothing
            return error_reply(request.id, OLD_SERVER_ERRORS[1])
        end
        error = try
            get_data(
                "boc_get_observations";
                client=fake_client(server),
                series_names=["FXUSDCAD"],
                recent=3,
            )
            nothing
        catch caught
            caught
        end
        @test error isa MapleStatsError
        @test occursin("detail is not a parameter", error.message)
        calls = [e.body.params for e in server.seen if e.body.method == "tools/call"]
        @test length(calls) == 2
        @test haskey(calls[1].arguments, :detail)
        @test !haskey(calls[2].arguments, :detail)
    end

    @testset "the raw call passes detail to the server's own tools" begin
        server = FakeServer()
        client = fake_client(server)
        # search_tools takes `detail` itself, so it goes in its arguments, as given.
        call_tool(
            "search_tools"; query="bank of canada exchange rate", detail="full", client
        )
        call = server.seen[3].body.params
        @test call.name == "search_tools"
        @test Dict(string(k) => v for (k, v) in pairs(call.arguments)) ==
            Dict("query" => "bank of canada exchange rate", "detail" => "full")
        # Without one, nothing is added.
        call_tool("plan_query"; question="Unemployment rate in Alberta", client)
        sent = server.seen[4].body.params.arguments
        @test Dict(string(k) => v for (k, v) in pairs(sent)) ==
            Dict("question" => "Unemployment rate in Alberta")
    end

    @testset "plan_query has no detail and the server says so" begin
        server = FakeServer()
        server.override = function (message)
            message.method == "tools/call" || return nothing
            text = "detail is not a parameter of this tool; parameters: question, lang"
            return error_reply(message.id, text)
        end
        error = try
            call_tool(
                "plan_query";
                question="Unemployment rate in Alberta",
                detail="full",
                client=fake_client(server),
            )
            nothing
        catch caught
            caught
        end
        @test error isa MapleStatsError
        @test occursin("detail is not a parameter", error.message)
        calls = [e.body.params for e in server.seen if e.body.method == "tools/call"]
        @test length(calls) == 1
        @test calls[1].name == "plan_query"
        @test calls[1].arguments.detail == "full"
    end

    @testset "a search with no match is an empty DataFrame" begin
        found = search_tools("zzqx"; client=fake_client(FakeServer()))
        @test size(found, 1) == 0
        @test names(found) == SEARCH_COLUMNS
    end

    @testset "plan_query is called directly" begin
        server = FakeServer()
        plan = plan_query("Unemployment rate in Alberta"; client=fake_client(server))
        @test !isempty(plan.topics[1].steps)
        @test server.seen[3].body.params.name == "plan_query"
    end

    @testset "get_data tidies Bank of Canada observations" begin
        df = get_data(
            "boc_get_observations";
            client=fake_client(FakeServer()),
            series_names=["FXUSDCAD"],
            recent=3,
        )
        # A full result carries every field: non_numeric is null on every row here.
        @test names(df) == ["ref_date", "values_fxusdcad", "non_numeric"]
        @test size(df, 1) == 3
        @test eltype(df.values_fxusdcad) == Float64
        @test metadata(df, "provenance").source == "boc"
        @test startswith(
            only(metadata(df, "citation")), "Source: boc. https://www.bankofcanada.ca/"
        )
        @test metadata(df, "left_out") ==
            Dict("series" => "[object]", "transformed" => nothing)
        @test metadata(df, "tool") == "boc_get_observations"
    end

    @testset "get_data unnests a series' observations" begin
        df = get_data(
            "wds_get_data_from_vectors";
            client=fake_client(FakeServer()),
            vector_ids=[2062815],
            latest_n=3,
        )
        @test size(df, 1) == 3
        @test issubset(["vector_id", "ref_period", "value", "context_citation"], names(df))
        @test unique(df.vector_id) == [2062815]
        @test metadata(df, "citation") == [df.context_citation[1]]
        @test occursin("Table 14-10-0287-01", only(metadata(df, "citation")))
    end

    @testset "data tools are called with full detail" begin
        server = FakeServer()
        client = fake_client(server)
        boc(client)
        get_data("boc_get_observations"; client, series_names=["FXUSDCAD"], recent=3)
        calls = [e.body.params for e in server.seen if e.body.method == "tools/call"]
        @test length(calls) == 2
        for call in calls
            # `detail` is call_tool's own argument, beside `name` and `arguments`.
            @test call.name == "call_tool"
            @test call.arguments.detail == "full"
            @test call.arguments.arguments.recent == 3
            @test !haskey(call.arguments.arguments, :detail)
        end
    end

    @testset "call_tool can ask for the brief answer" begin
        server = FakeServer()
        call_tool(
            "boc_get_observations";
            detail="brief",
            client=fake_client(server),
            series_names=["FXUSDCAD"],
            recent=3,
        )
        call = server.seen[3].body.params.arguments
        @test call.detail == "brief"
        @test call.arguments.recent == 3
        @test !haskey(call.arguments, :detail)
    end

    @testset "a brief call returns the rows as csv text" begin
        # What the server's default answer holds for twelve rows, and what get_data
        # would be unable to read as rows.
        raw = call_tool(
            "wds_get_data_from_vectors";
            detail="brief",
            client=fake_client(FakeServer()),
            vector_ids=[2062815],
            latest_n=12,
        )
        block = raw.series[1].observations
        @test block.format == "csv"
        @test block.rows == 12
        @test startswith(block.csv, "ref_period,value\n2025-11-01,")
        @test !haskey(raw.provenance, :queried_at)
    end

    @testset "a long StatCan result becomes one row per observation" begin
        server = FakeServer()
        df = get_data(
            "wds_get_data_from_vectors";
            client=fake_client(server),
            vector_ids=[2062815],
            latest_n=12,
        )
        call = server.seen[3].body.params.arguments
        @test call.detail == "full"
        @test call.arguments.latest_n == 12
        @test size(df) == (12, 30)
        @test names(df) == WDS_LONG_COLUMNS
        @test df.ref_period[[1, 12]] == ["2025-11-01", "2026-10-01"]
        @test eltype(df.value) == Float64
        @test unique(df.vector_id) == [2062815]
        @test unique(df.context_unit) == ["Percent"]
        @test metadata(df, "citation") == [df.context_citation[1]]
        @test occursin("Table 14-10-0287-01", only(metadata(df, "citation")))
        # A full result keeps the whole provenance, caveats and query time included.
        provenance = metadata(df, "provenance")
        @test provenance.source == "statcan-wds"
        @test haskey(provenance, :queried_at)
        @test length(provenance.caveats) == 2
        @test metadata(df, "left_out") == Dict("failed" => [])
    end

    @testset "a long Bank of Canada result becomes one row per date" begin
        server = FakeServer()
        df = get_data(
            "boc_get_observations";
            client=fake_client(server),
            series_names=["FXUSDCAD"],
            recent=12,
        )
        @test server.seen[3].body.params.arguments.detail == "full"
        @test size(df) == (12, 3)
        @test names(df) == ["ref_date", "values_fxusdcad", "non_numeric"]
        @test length(unique(df.ref_date)) == 12
        @test eltype(df.values_fxusdcad) == Float64
        provenance = metadata(df, "provenance")
        @test provenance.source == "boc"
        @test startswith(provenance.caveats[1], "Indicative rate")
        @test startswith(
            only(metadata(df, "citation")), "Source: boc. https://www.bankofcanada.ca/"
        )
        @test metadata(df, "left_out") ==
            Dict("series" => "[object]", "transformed" => nothing)
    end

    @testset "notes the server states once are written back into the rows" begin
        server = FakeServer()
        client = fake_client(server)
        # wds_two was shaped by the server's own shape(): the note both series share is
        # in a top-level `shared_notes` list and each series holds a reference.
        raw = call_tool(
            "wds_get_data_from_vectors"; client, vector_ids=[2062810, 2062811], latest_n=3
        )
        @test collect(raw.shared_notes) == [SCALE_NOTE]
        @test raw.series[1].context.notes[1] == "shared_notes[0]"

        df = get_data(
            "wds_get_data_from_vectors"; client, vector_ids=[2062810, 2062811], latest_n=3
        )
        @test size(df, 1) == 6
        @test df.vector_id == [fill(2062810, 3); fill(2062811, 3)]
        @test df.context_notes ==
            [fill("$(SCALE_NOTE); $(LATEST_NOTE)", 3); fill(SCALE_NOTE, 3)]
        cells = [string(cell) for column in eachcol(df) for cell in column]
        @test !any(occursin("shared_notes", cell) for cell in cells)
        @test metadata(df, "left_out") == Dict("failed" => [])
        @test metadata(df, "citation") == [df.context_citation[1], df.context_citation[4]]
    end

    @testset "references are resolved wherever they stand" begin
        # A wrapped list result: shared_notes sits beside "result" (shape() output).
        shared = "A note long enough to be shared across items of the list."
        wrapped = JSON3.read(
            """{"result":[{"name":"alpha","notes":["shared_notes[0]","Kept."]},""" *
            """{"name":"beta","notes":["shared_notes[0]"],"note":"shared_notes[9]"}],""" *
            """"shared_notes":["$(shared)"]}""",
        )
        resolved = resolve_shared_notes(wrapped)
        @test collect(keys(resolved)) == [:result]
        alpha, beta = resolved.result
        @test collect(alpha.notes) == [shared, "Kept."]
        @test collect(beta.notes) == [shared]
        # An index past the list is left as it came.
        @test beta.note == "shared_notes[9]"
        rows, left = rows_and_left_out(resolved)
        @test last(rows[2][2]) == shared
        @test isempty(left)
        # Without shared_notes the payload is returned as it is.
        plain = JSON3.read("""{"series":[{"notes":["shared_notes[0]"]}]}""")
        @test resolve_shared_notes(plain) === plain
    end

    @testset "a tool error raises with the server's message" begin
        error = try
            boc(fake_client(FakeServer()); series="NOPE_XX")
            nothing
        catch caught
            caught
        end
        @test error isa MapleStatsError
        @test occursin("Series NOPE_XX not found", error.message)
    end

    @testset "reproduce_code returns the scripts" begin
        code = reproduce_code(
            "boc_get_observations",
            Dict("series_names" => ["FXUSDCAD"], "recent" => 3);
            language="python",
            client=fake_client(FakeServer()),
        )
        @test code.scripts[1].language == "python"
        @test occursin("polars", code.scripts[1].code)
    end

    @testset "an expired session is reopened once" begin
        server = FakeServer()
        client = fake_client(server)
        boc(client)
        expired = Ref(false)
        server.override = function (message)
            if message.method == "tools/call" && !expired[]
                expired[] = true
                return (404, Pair{String,String}[], "Session not found")
            end
            return nothing
        end
        boc(client)
        sent = methods_sent(server)
        @test count(==("initialize"), sent) == 2
        @test last(sent) == "tools/call"
    end

    @testset "a rate limit raises with retry_after" begin
        server = FakeServer()
        server.override = _ -> (429, ["retry-after" => "12"], "Too many requests")
        error = try
            search_tools("anything"; client=fake_client(server))
            nothing
        catch caught
            caught
        end
        @test error isa MapleStatsError
        @test error.retry_after == 12.0
    end

    @testset "an HTTP error raises" begin
        server = FakeServer()
        server.override = _ -> (503, Pair{String,String}[], "")
        @test_throws MapleStatsError search_tools("anything"; client=fake_client(server))
    end

    @testset "a rate limit without Retry-After says a minute" begin
        server = FakeServer()
        server.override = _ -> (429, Pair{String,String}[], "")
        @test_throws "retry after a minute." search_tools("x"; client=fake_client(server))
    end

    @testset "a busy server is asked again" begin
        server = FakeServer()
        busy = Ref(true)
        server.override = function (_)
            busy[] || return nothing
            busy[] = false
            return (503, ["retry-after" => "1"], "Server is busy")
        end
        @test size(
            search_tools("bank of canada exchange rate"; client=fake_client(server)), 1
        ) > 0
    end

    @testset "rows trimmed to the response budget warn" begin
        server = FakeServer()
        limits = "Trimmed to fit MapleStats' 200,000-byte response budget: kept the most recent 1 of 9 items in `rows`."
        server.override = answer_with(
            Dict("rows" => [Dict("a" => 1)], "provenance" => Dict("limits" => limits))
        )
        @test_logs (:warn, "a_tool: The server cut the result. Limits: $(limits)") get_data(
            "a_tool"; client=fake_client(server)
        )
    end

    @testset "joined list cells read as Python writes them" begin
        payload = JSON3.read("""{"rows":[{"a":[true,null,1e-07,1234567.5,1.5e22]}]}""")
        @test rows_to_frame(rows_and_left_out(payload)[1]).a ==
            ["True; ; 1e-07; 1234567.5; 1.5e+22"]
    end

    @testset "a piped series collects, cites and gives a script" begin
        client = fake_client(FakeServer())
        data = (q -> DataFrame(last(q, 3)))(maple_series("FXUSDCAD"; client))
        @test size(data, 1) == 3
        @test occursin("FXUSDCAD", only(maple_citation(data)))
        query = last(maple_series("FXUSDCAD"; client), 3)
        @test occursin("polars", maple_code(query; language="python"))
    end

    @testset "filter goes to the server or to the rows" begin
        metadata_reply = Dict(
            "dimensions" => [
                Dict(
                    "dimension_name_en" => "Geography",
                    "member_count" => 3,
                    "members" => [
                        Dict("member_name_en" => n, "member_id" => i) for
                        (i, n) in enumerate(("Canada", "Alberta", "Ontario"))
                    ],
                ),
            ],
        )
        server = FakeServer()
        server.override = answer_with(metadata_reply)
        client = fake_client(server)
        query = filter(:value => >(100))(
            filter("ref_date" => >=("2024-01"))(
                filter("Geography" => startswith("A"))(maple_table("18-10-0004"; client))
            ),
        )
        asked(q) = MapleStats.whole_call(q, MapleStats.plan_steps(q))
        _, arguments = asked(query)
        @test arguments["members"] == Dict("Geography" => "Alberta")
        @test arguments["start_period"] == "2024-01-01"
        @test_throws "No member" asked(filter("Geography" => !=("Canda"), query))

        # No period given: the whole history.
        tool, arguments = asked(maple_series("v41690973"; client))
        @test tool == "wds_get_data_by_reference_period_range"
        @test arguments["start_ref_period"] == "1800-01-01"
        # `last` goes to the server only before a condition on the rows.
        base = maple_series("FXUSDCAD"; client)
        @test asked(last(base, 3))[2]["recent"] == 3
        later = last(filter(:value => >(1), base), 3)
        @test !haskey(asked(later)[2], "recent")
    end

    @testset "a cut series is fetched in pages; a failure is shown once" begin
        server = FakeServer()
        calls = Ref(0)
        server.override = function (message)
            message.method == "tools/call" || return nothing
            calls[] += 1
            date = calls[] == 1 ? "2024-02-01" : "2024-01-01"
            return answer_with(
                Dict(
                    "rows" => [Dict("ref_date" => date, "value" => 1)],
                    "truncated" => calls[] == 1,
                ),
            )(
                message
            )
        end
        client = fake_client(server)
        @test collect(maple_series("FXUSDCAD"; client)).ref_date ==
            [MapleStats.Date(2024, 1, 1), MapleStats.Date(2024, 2, 1)]

        server.override = answer_with(
            Dict("rows" => [Dict("value" => 1)], "truncated" => true)
        )
        query = maple_query("a_tool"; client)
        @test occursin("maple_download", repr(MIME("text/plain"), query))
        sent = length(server.seen)
        repr(MIME("text/plain"), query)
        @test length(server.seen) == sent
    end

    @testset "a shown query runs once; subset is asked like filter" begin
        server = FakeServer()
        client = fake_client(server)
        query = last(maple_series("FXUSDCAD"; client), 3)
        @test occursin("3×", repr(MIME("text/plain"), query))
        calls = length(server.seen)
        @test size(collect(query), 1) == 3
        @test length(server.seen) == calls
        # What TidierData's @filter writes: the period goes to the server.
        kept = subset(
            maple_series("v41690973"; client), [:ref_date] => (d -> d .>= "2024-03")
        )
        @test MapleStats.plan_steps(kept).start == "2024-03-01"
    end

    @testset "two upper bounds on ref_date keep the tighter one" begin
        client = fake_client(FakeServer())
        query = filter(
            "ref_date" => <=("2024"),
            filter("ref_date" => <=("2024-06"), maple_series("FXUSDCAD"; client)),
        )
        @test MapleStats.plan_steps(query).stop == "2024-06-30"
    end

    @testset "last on combined or several series counts published periods" begin
        client = fake_client(FakeServer())
        query = last(maple_series("FXUSDCAD"; frequency="monthly", client), 3)
        @test !haskey(
            MapleStats.whole_call(query, MapleStats.plan_steps(query))[2], "recent"
        )
        days = ["2024-02-01", "2024-02-01", "2024-01-01"]
        frame = DataFrame("ref_date" => days, ".series" => [1, 2, 2])
        @test MapleStats.latest_rows(frame, 1) == [true, true, false]
    end

    @testset "a quarter in a condition on the period is its days" begin
        days = ["2023-12-01", "2024-01-01", "2024-03-01", "2024-04-01", "2024/2025"]
        kept(condition) = days[[MapleStats.passes(condition, d, true) for d in days]]
        @test kept(>=("2024-Q2")) == ["2024-04-01"]
        @test kept(<=("2024-Q1")) == days[[1, 2, 3, 5]]
        @test kept(==("2024-Q1")) == days[[2, 3, 5]]
        @test kept(!=("2024-Q1")) == days[[1, 4]]
        @test kept(("2023-Q4", "2024-Q1")) == days[[1, 2, 3, 5]]
        @test_throws MapleStatsError kept(>=("2024Q1"))
    end

    @testset "a quarter inside @filter or a function is its days" begin
        days = ["2023-12-01", "2024-01-01", "2024-04-01"]
        frame = DataFrame("ref_date" => days)
        kept(step) = MapleStats.apply_steps(frame, [step]).ref_date
        for (test, rows) in (
            (d -> d .>= "2024-Q1") => 2:3,
            (d -> d .> "2024-Q1") => 3:3,
            (d -> d .== "2024-Q1") => 2:2,
            (d -> in.(d, Ref(("2023", "2024-Q2")))) => [1, 3],
        )
            @test kept(MapleStats.columnwise(:ref_date => test)) == days[rows]
        end
        @test kept("ref_date" => d -> d >= "2024-Q1") == days[2:3]
        @test kept("" => row -> row.ref_date >= "2024-Q1") == days[2:3]
        written = last(MapleStats.columnwise(:ref_date => d -> d .>= "2024Q1"))
        @test_throws "is not a period" MapleStats.bounds(written)
    end

    @testset "a withheld value's status is its security level" begin
        frame = DataFrame(;
            status=["normal", "normal", "use with caution"],
            security_level_code=[0, 1, 0],
            security_level=["public", "suppressed", "public"],
        )
        MapleStats.series_columns!(frame, [], nothing)
        @test frame.status == ["normal", "suppressed", "use with caution"]
    end

    @testset "CMHC periods are dated in every form it writes" begin
        written = ["2026/Q3", "2026/T3", "2026 October", "Oct 2026", "févr. 1990", "2009"]
        days = ["2026-07-01", "2026-07-01", "2026-10-01", "2026-10-01"]
        @test MapleStats.period_date.(written) == [days; "1990-02-01"; "2009-01-01"]
        unknown = ["2026/Q5", "2026 jui", "Before 1960"]
        @test all(isnothing, MapleStats.period_date.(unknown))
    end

    @testset "a downloaded table is filtered on disk" begin
        mktempdir() do dir
            csv = joinpath(dir, "14100287.csv")
            write(
                csv,
                "\ufeff\"REF_DATE\",\"GEO\",\"VALUE\"\n" *
                "\"2024-01\",\"Canada\",\"5.8\"\n" *
                "\"2024-02\",\"Canada\",\"5.9\"\n" *
                "\"2024-02\",\"Alberta\",\"\"\n",
            )
            zip = joinpath(dir, "t.zip")
            run(pipeline(`$(p7zip()) a -tzip $(zip) $(csv)`; stdout=devnull))
            table = maple_download("14-10-0287-01"; zip, dir=joinpath(dir, "cache"))
            data = collect(last(filter("Geography" => "Canada", table), 1))
            @test (data.ref_date, data.value) == ([MapleStats.Date(2024, 2, 1)], [5.9])
            @test occursin("14-10-0287-01", only(maple_citation(data)))
            # Cached: no zip and no server call the second time.
            again = maple_download(14100287; dir=joinpath(dir, "cache"))
            rows = DataFrame(filter(again; ref_date=(<=("2024-01"))))
            @test size(rows, 1) == 1
            table = again = nothing
            GC.gc()
        end
    end

    @testset "a status that is not 2xx raises" begin
        server = FakeServer()
        server.override = _ -> (304, Pair{String,String}[], "")
        error = try
            search_tools("anything"; client=fake_client(server))
            nothing
        catch caught
            caught
        end
        @test error isa MapleStatsError
        @test occursin("HTTP 304", error.message)
    end

    @testset "url and token come from the environment" begin
        server = FakeServer()
        withenv(
            "MAPLESTATS_URL" => "https://self.hosted/mcp", "MAPLESTATS_TOKEN" => "secret"
        ) do
            search_tools("bank of canada exchange rate"; client=Client(; transport=server))
        end
        @test server.seen[1].url == "https://self.hosted/mcp"
        @test server.seen[1].headers["authorization"] == "Bearer secret"
    end

    @testset "names are cleaned as janitor does" begin
        @test clean_names([
            "context.citation", "values.FXUSDCAD", "refPer", "Année", "a.b", "a_b"
        ]) == ["context_citation", "values_fxusdcad", "ref_per", "annee", "a_b", "a_b_2"]
        @test clean_names(["a", "A", "a_2"]) == ["a", "a_2", "a_2_2"]
    end

    for (name, case) in pairs(ROW_RULES)
        @testset "row rule: $(name)" begin
            # The same cases run in the Python and R clients and on the server's
            # workbook.
            rows, left = rows_and_left_out(case.payload)
            if haskey(case, :rows)
                expected = [[string(k) => v for (k, v) in pairs(row)] for row in case.rows]
                @test rows == expected
            else
                @test unique(first(p) for row in rows for p in row) == case.columns
            end
            @test Dict(left) == Dict(string(k) => v for (k, v) in pairs(case.left_out))
        end
    end

    @testset "computed values are put on the rows: $(name)" for (name, case) in
                                                                pairs(COMPUTED)
        # The same cases run in the Python and R clients.
        rows, left = rows_and_left_out(with_computed_values(case.payload))
        plain(record) = [string(k) => v for (k, v) in pairs(record)]
        @test map(collect, rows) == map(plain, case.rows)
        @test collect(left) == plain(case.left_out)
    end

    @testset "a transform is a numeric column" begin
        server = FakeServer()
        payload = COMPUTED.a_change_goes_on_its_published_row.payload
        server.override = answer_with(payload)
        # `end` is a reserved word: an argument of that name is written var"end".
        frame = get_data(
            "calc_cagr"; client=fake_client(server), transform="diff", var"end"="2026-11"
        )
        @test frame.value == [170.4, 169.3, 6.4]
        @test isequal(frame.transformed_value, [3.0852994555, missing, missing])
        @test !("transformed_points" in names(frame))
        @test metadata(frame, "arguments")["end"] == "2026-11"
    end

    @testset "the README says how to write an argument called end" begin
        readme = read(joinpath(@__DIR__, "..", "README.md"), String)
        @test occursin("var\"end\"=", readme)
    end

    @testset "refused series warn once" begin
        server = FakeServer()
        failed = ROW_RULES.failed_is_never_the_rows.payload
        payload = Dict(
            "series" => failed.series,
            "failed" => failed.failed,
            "provenance" =>
                Dict("source" => "wds", "limits" => "At most 300 series a call."),
        )
        server.override = answer_with(payload)
        text = string(
            "wds_get_data_from_vectors: 2 series not returned (vector_id 2: No such ",
            "vector.; vector_id 3: No such vector.).",
        )
        @test_logs (:warn, text) get_data(
            "wds_get_data_from_vectors"; client=fake_client(server), vector_ids=[1, 2, 3]
        )
    end

    @testset "figures repeated by an inner list warn" begin
        server = FakeServer()
        case = ROW_RULES.an_inner_field_does_not_replace_the_outer_one
        server.override = answer_with(case.payload)
        frame = @test_logs (:warn, r"own figures \(amount\) repeat") get_data(
            "research_awards_search"; client=fake_client(server)
        )
        @test frame.institution == ["Polytechnique", "Polytechnique", "Laval"]
        @test isequal(frame.co_applicants_institution, ["UBC", "McGill", missing])
    end

    @testset "a call with only refused series warns" begin
        server = FakeServer()
        server.override = answer_with(ROW_RULES.only_refused_series_give_no_rows.payload)
        frame = @test_logs (:warn, r"1 series not returned") get_data(
            "wds_get_data_from_vectors"; client=fake_client(server), vector_ids=[3]
        )
        @test size(frame, 1) == 0
        @test metadata(frame, "left_out")["failed"][1].reason == "No such vector."
    end

    @testset "an empty query keeps its column names" begin
        server = FakeServer()
        server.override = answer_with(ROW_RULES.an_empty_query_has_no_rows.payload)
        frame = get_data("wds_query_series"; client=fake_client(server))
        @test size(frame, 1) == 0
        @test names(frame) == ["year", "avg", "avg_2"]
    end

    @testset "only cut rows quote the limits" begin
        cases = [
            Dict() => nothing,
            Dict("truncated" => true) => "The server cut the result (truncated is true).",
            Dict("has_more" => true) => "The server cut the result (has_more is true).",
            Dict("returned_count" => 2, "exceeded_transfer_limit" => true) => "The server cut the result (exceeded_transfer_limit is true).",
            Dict("returned_count" => 2, "exceeded_transfer_limit" => false) => nothing,
            Dict("returned_count" => 2, "total_matched" => 5) => "2 of 5 rows returned.",
            Dict("rows_matched" => 5) => "2 of 5 rows returned.",
            Dict("returned_count" => 2, "total_matched" => 2) => nothing,
            # A flag decides alone: this is the last page of five rows.
            Dict("truncated" => false, "returned_count" => 2, "total_matched" => 5) =>
                nothing,
            Dict("returned_count" => 2, "reports_matched" => 5) => "2 of 5 rows returned.",
            Dict("reports_matched" => 2, "complete" => true) => nothing,
            Dict("reports_matched" => 2, "complete" => false) => "The result does not cover all that was asked for (complete is false).",
            # `total_rows` is the whole file here; `matching_rows` is what matched.
            Dict("returned_count" => 2, "matching_rows" => 2, "total_rows" => 9) => nothing,
        ]
        for (fields, said) in cases
            server = FakeServer()
            base = Dict(
                "rows" => [Dict("a" => 1), Dict("a" => 2)],
                "provenance" => Dict("source" => "wds", "limits" => "At most 2 rows."),
            )
            server.override = answer_with(merge(base, fields))
            logs = if said === nothing
                ()
            else
                ((:warn, "a_tool: $(said) Limits: At most 2 rows."),)
            end
            frame = @test_logs logs... get_data("a_tool"; client=fake_client(server))
            @test metadata(frame, "provenance").limits == "At most 2 rows."
        end
    end

    @testset "a read that stopped early quotes its coverage" begin
        server = FakeServer()
        payload = Dict(
            "reports" => [Dict("id" => 1)],
            "complete" => false,
            "provenance" =>
                Dict("source" => "hc", "coverage" => "PARTIAL: stopped at 40 MB."),
        )
        server.override = answer_with(payload)
        text = string(
            "a_tool: The result does not cover all that was asked for (complete is false). ",
            "Coverage: PARTIAL: stopped at 40 MB.",
        )
        @test_logs (:warn, text) get_data("a_tool"; client=fake_client(server))
    end

    @testset "an empty result quotes what the server asks for" begin
        server = FakeServer()
        limits = "no rows were read: pick one from `sheets` and pass it as `sheet`"
        # A workbook of several sheets, read without `sheet`.
        payload = Dict(
            "sheets" => [Dict("name" => "2024"), Dict("name" => "2025")],
            "rows" => [],
            "truncated" => false,
            "provenance" => Dict("source" => "ckan-x", "limits" => limits),
        )
        server.override = answer_with(payload)
        text = "a_tool: No rows returned. Limits: $(limits)"
        frame = @test_logs (:warn, text) get_data("a_tool"; client=fake_client(server))
        @test size(frame, 1) == 0
    end

    @testset "a redirect is followed with the same POST" begin
        seen = String[]
        server = HTTP.serve!("127.0.0.1", 0; listenany=true, verbose=-1) do request
            push!(seen, "$(request.method) $(request.target) $(String(request.body))")
            request.target == "/new" && return HTTP.Response(200, "ok")
            return HTTP.Response(302, ["Location" => "/new"])
        end
        try
            url = "http://127.0.0.1:$(HTTP.port(server))/old"
            status, _, text = MapleStats.http_transport(url, [], "x"; timeout=10)
            @test (status, text) == (200, "ok")
            @test seen == ["POST /old x", "POST /new x"]
        finally
            close(server)
        end
    end

    @testset "a complete result does not warn" begin
        @test_logs get_data(
            "wds_get_data_from_vectors";
            client=fake_client(FakeServer()),
            vector_ids=[2062815],
            latest_n=3,
        )
    end

    @testset "a column of whole and decimal numbers is Float64" begin
        records = JSON3.read(
            """{"rows":[{"v":1,"b":true,"n":1},{"v":2.5,"b":false,"n":null},""" *
            """{"v":3,"b":true,"n":2.5}]}""",
        )
        frame = rows_to_frame(rows_and_left_out(records)[1])
        @test eltype(frame.v) == Float64
        @test frame.v == [1.0, 2.5, 3.0]
        @test eltype(frame.b) == Bool
        @test eltype(frame.n) == Union{Missing,Float64}
    end

    if get(ENV, "MAPLESTATS_LIVE", "") == "1"
        @testset "live: search and get_data against the hosted server" begin
            client = Client()
            found = search_tools("bank of canada exchange rate"; client)
            @test any(startswith.(found.name, "boc_"))
            df = get_data(
                "boc_get_observations"; client, series_names=["FXUSDCAD"], recent=2
            )
            @test size(df, 1) == 2
            @test "values_fxusdcad" in names(df)
            @test metadata(df, "provenance").source == "boc"
        end
    end

    @testset "a search row is fetchable and a failed source is reported" begin
        server = FakeServer()
        client = fake_client(server)
        arguments = Dict(
            "category_level_1" => "Primary Rental Market",
            "category_level_2" => "Vacancy Rate (%)",
        )
        hit = Dict(
            "source" => "cmhc",
            "id" => "Primary Rental Market/Vacancy Rate (%)",
            "title" => "Vacancy Rate",
            "kind" => "table",
            "tool" => "cmhc_get_table_options",
            "arguments" => arguments,
            "needs" => [],
            "score" => 1,
            "also_in" => [],
        )
        failed = [Dict("reason" => "timeout", "sources" => ["abs", "ilo"])]
        server.override = answer_with(
            Dict(
                "results" => [hit],
                "total_matches" => 1,
                "failed" => failed,
                "skipped" => [],
            ),
        )
        found = @test_logs (:warn, r"abs \(timeout\)") maple_search("vacancy"; client)
        @test [f.source for f in metadata(found, "failed")] == ["abs", "ilo"]
        query = maple_query(found[1, :]; client)
        @test query.tool == "cmhc_get_table_options"
        @test query.arguments == arguments
    end

    @testset "a French Alberta page cut by the server is paged back" begin
        server = FakeServer()
        page(dates, total) = Dict(
            "rows" => [Dict("Date" => d, "Value" => 1) for d in dates],
            "total_rows" => total,
            "returned_count" => length(dates),
            "provenance" => Dict("limits" => "lignes renvoyées sur 3"),
        )
        server.override = function (message)
            message.method == "tools/call" || return nothing
            sent = message.params
            tool = sent.name == "call_tool" ? sent.arguments.name : sent.name
            tool == "ab_economic_get_table_fields" &&
                return answer_with(Dict("columns" => []))(message)
            arguments =
                sent.name == "call_tool" ? sent.arguments.arguments : sent.arguments
            reply = if haskey(arguments, :end_date)
                page(["2025-01-01"], 1)
            else
                page(["2025-02-01", "2025-03-01"], 3)
            end
            return answer_with(reply)(message)
        end
        data = DataFrame(maple_alberta("T"; lang="fr", client=fake_client(server)))
        @test size(data, 1) == 2
    end

    @testset "last of every OSFI institution is not sent as latest_n" begin
        query = maple_osfi(
            "banks:M4";
            data_point="0488",
            institution="all",
            client=fake_client(FakeServer()),
        )
        requests, _ = MapleStats.federal_plan(last(query, 1))
        @test !haskey(only(requests), "latest_n")
    end
end
