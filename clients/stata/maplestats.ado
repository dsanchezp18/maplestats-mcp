*! maplestats 0.1.0  Canadian open data from the MapleStats server
*! Author: Daniel Sanchez

program define maplestats
    version 17

    gettoken subcommand rest : 0, parse(" ,")
    if !inlist("`subcommand'", "search", "describe", "get", "plan", "code", "raw") {
        display as error "maplestats must be followed by search, describe, get, " ///
            "plan, code or raw; see {help maplestats}"
        exit 198
    }
    maplestats_`subcommand' `macval(rest)'
end

program define maplestats_search, rclass
    syntax anything(name=query id="search text" everything)

    javacall io.danielstats.maplestats.StataMain search, jars(maplestats_0_1_0.jar)
    return local tools "`ms_tools'"
    return scalar N = `ms_n'
end

program define maplestats_describe, rclass
    syntax anything(name=tool id="tool name")

    javacall io.danielstats.maplestats.StataMain describe, jars(maplestats_0_1_0.jar)
    return local required "`ms_required'"
    return local options "`ms_options'"
    return local tool "`tool'"
end

program define maplestats_get, rclass
    syntax anything(name=tool id="tool name") [, clear *]

    * The same rule as use: never drop unsaved data without clear.

    if c(changed) & "`clear'" == "" {
        error 4
    }
    javacall io.danielstats.maplestats.StataMain get, jars(maplestats_0_1_0.jar)
    quietly compress

    return local limits `"`macval(ms_limits)'"'
    return local left_out `"`macval(ms_left_out)'"'
    return local licence `"`macval(ms_licence)'"'
    return local arguments `"`macval(ms_arguments)'"'
    return local citation `"`macval(ms_citation)'"'
    return local tool "`tool'"
    return scalar n_citations = `ms_n_citations'
    return scalar n_failed = `ms_n_failed'
    return scalar k = `ms_k'
    return scalar N = `ms_n'
end

program define maplestats_plan, rclass
    syntax anything(name=query id="question" everything) [, lang(string)]

    javacall io.danielstats.maplestats.StataMain plan, jars(maplestats_0_1_0.jar)
    return local tools "`ms_tools'"
end

program define maplestats_code, rclass
    syntax anything(name=tool id="tool name") ///
        [, language(string) saving(string asis) replace *]

    if "`language'" == "" {
        local language "stata"
    }
    if "`language'" == "all" {
        display as error "option language(): name one language"
        exit 198
    }
    local r "R"
    local python "py"
    local julia "jl"
    local excel "pq"
    local sas "sas"
    local stata "do"
    maplestats_filename, saving(`saving') `replace' suffix(``language'')
    local filename `"`s(filename)'"'

    javacall io.danielstats.maplestats.StataMain code, jars(maplestats_0_1_0.jar)
    return local filename `"`filename'"'
    return local packages `"`macval(ms_packages)'"'
    return local method `"`macval(ms_method)'"'
    return local source_url `"`macval(ms_source_url)'"'
    return local language "`language'"
    return local tool "`tool'"
end

program define maplestats_raw, rclass
    syntax anything(name=tool id="tool name") [, saving(string asis) replace *]

    maplestats_filename, saving(`saving') `replace' suffix(json)
    local filename `"`s(filename)'"'

    javacall io.danielstats.maplestats.StataMain raw, jars(maplestats_0_1_0.jar)
    return local filename `"`filename'"'
    return local tool "`tool'"
end

* Reads saving(filename) or saving(filename, replace), adds the suffix to a name
* without one, and stops if the file exists.

program define maplestats_filename, sclass
    syntax [, saving(string asis) replace suffix(string)]

    sreturn clear
    if `"`saving'"' == "" {
        exit
    }
    gettoken filename suboption : saving, parse(",")
    local filename `filename'
    local suboption = strtrim(subinstr(`"`suboption'"', ",", "", 1))
    if !inlist("`suboption'", "", "replace") {
        display as error "option saving(): `suboption' not allowed"
        exit 198
    }
    if "`suffix'" != "" & !ustrregexm(`"`filename'"', "\.[^./\\]*$") {
        local filename `"`filename'.`suffix'"'
    }
    if "`replace'`suboption'" == "" {
        confirm new file `"`filename'"'
    }
    sreturn local filename `"`filename'"'
end
