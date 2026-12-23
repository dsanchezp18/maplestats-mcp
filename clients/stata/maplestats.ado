*! maplestats 0.2.0  Canadian open data from the MapleStats server
*! Author: Daniel Sanchez

program define maplestats
    version 17

    gettoken subcommand rest : 0, parse(" ,")
    if !inlist("`subcommand'", "search", "describe", "get", "plan", "code", "raw") ///
        & !inlist("`subcommand'", "vector", "boc", "cite") {
        display as error "maplestats must be followed by search, describe, get, vector, " ///
            "boc, plan, cite, code or raw; see {help maplestats}"
        exit 198
    }
    maplestats_`subcommand' `macval(rest)'
end

program define maplestats_search, rclass
    syntax anything(name=query id="search text" everything)

    javacall io.danielstats.maplestats.StataMain search, jars(maplestats_0_2_0.jar)
    return local tools "`ms_tools'"
    return scalar N = `ms_n'
end

program define maplestats_describe, rclass
    syntax anything(name=tool id="tool name")

    javacall io.danielstats.maplestats.StataMain describe, jars(maplestats_0_2_0.jar)
    return local required "`ms_required'"
    return local options "`ms_options'"
    return local tool "`tool'"
end

program define maplestats_get, rclass
    syntax anything(name=tool id="tool name") [, clear append merge(string asis) ///
        frame(string) wide allvars rawdates tsset timevar(name) cache(string asis) *]

    * The rows go to one place: the data in memory, or beside them.

    local targets = ("`clear'" != "") + ("`append'" != "") + (`"`merge'"' != "") ///
        + (`"`frame'"' != "")
    if `targets' > 1 {
        display as error "choose one of clear, append, merge() and frame()"
        exit 198
    }
    if "`tsset'" != "" & (`"`merge'"' != "" | "`append'" != "") {
        display as error "tsset cannot be combined with append or merge(); type it afterwards"
        exit 198
    }

    * The same rule as use: never drop unsaved data without clear.

    if c(changed) & `targets' == 0 {
        error 4
    }
    gettoken frame frame_replace : frame, parse(",")
    local frame = strtrim("`frame'")
    local frame_replace = strtrim(subinstr("`frame_replace'", ",", "", 1))
    if "`frame'" != "" {
        confirm name `frame'
        if !inlist("`frame_replace'", "", "replace") {
            display as error "option frame(): `frame_replace' not allowed"
            exit 198
        }
        if "`frame'" == c(frame) {
            display as error "frame `frame' is the current one; use clear to replace its data"
            exit 198
        }
        capture confirm new frame `frame'
        if _rc & "`frame_replace'" == "" {
            display as error "frame `frame' already exists; add replace: frame(`frame', replace)"
            exit 110
        }
    }
    gettoken ms_cache ms_cache_replace : cache, parse(",")
    local ms_cache `ms_cache'
    if "`ms_cache'" == "," {
        display as error "option cache(): type a folder before the comma"
        exit 198
    }
    local ms_cache_replace = strtrim(subinstr("`ms_cache_replace'", ",", "", 1))
    if !inlist("`ms_cache_replace'", "", "replace") {
        display as error "option cache(): `ms_cache_replace' not allowed"
        exit 198
    }

    * A frame of its own holds the rows until they are complete, so that a call
    * that fails changes nothing.

    local home = c(frame)
    tempname work
    frame create `work'
    frame change `work'
    capture noisily javacall io.danielstats.maplestats.StataMain get, ///
        jars(maplestats_0_2_0.jar)
    local rc = _rc
    if `rc' == 0 {
        quietly compress
        if "`timevar'" != "" {
            capture noisily maplestats_timevar "`ms_time'" `timevar'
            local rc = _rc
            local ms_time "`timevar'"
        }
    }
    if `rc' == 0 & "`tsset'" != "" {
        capture noisily maplestats_tsset "`ms_time'" "`ms_panel'"
        local rc = _rc
    }
    local joined = "`append'" != "" | `"`merge'"' != ""
    if `rc' == 0 & `joined' {
        tempfile rows
        quietly save "`rows'"
        quietly ds
        local new_variables `r(varlist)'
        if "`ms_time'" != "" {
            local new_unit : format `ms_time'
        }
        javacall io.danielstats.maplestats.StataMain sources, jars(maplestats_0_2_0.jar)
        local ms_after `"`macval(ms_sources)'"'
    }
    frame change `home'
    if `rc' == 0 & `joined' & "`ms_time'" != "" {
        capture noisily maplestats_same_unit `ms_time' `new_unit'
        local rc = _rc
    }
    if `rc' == 0 & "`frame'" != "" {
        capture frame drop `frame'
        frame rename `work' `frame'
    }
    else {
        if `rc' == 0 & !`joined' {
            frame copy `work' `home', replace
        }
        frame drop `work'
    }
    if `rc' {
        exit `rc'
    }
    if `joined' {
        javacall io.danielstats.maplestats.StataMain sources, jars(maplestats_0_2_0.jar)
        local ms_before `"`macval(ms_sources)'"'
        if "`append'" != "" {
            append using "`rows'"
        }
        else {
            gettoken match merge_options : merge, parse(",")
            maplestats_shared "`match'" "`new_variables'"
            merge `match' using "`rows'" `merge_options'
        }
        javacall io.danielstats.maplestats.StataMain join, jars(maplestats_0_2_0.jar)
    }

    return local cache_file `"`macval(ms_cache_file)'"'
    return local dropped "`ms_dropped'"
    return local panelvar "`ms_panel'"
    return local timevar "`ms_time'"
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

* Statistics Canada vectors and Bank of Canada series, without the tool's name.

program define maplestats_vector, rclass
    syntax anything(name=ids id="vector numbers") [, *]
    maplestats_get wds_get_data_from_vectors, vector_ids(`ids') `macval(options)'
    return add
end

program define maplestats_boc, rclass
    syntax anything(name=names id="series names") [, *]
    maplestats_get boc_get_observations, series_names(`names') `macval(options)'
    return add
end

* Months and quarters are both counts since 1960: joined, one would read as the other.

program define maplestats_same_unit
    args time new
    capture confirm variable `time', exact
    if _rc {
        exit
    }
    local old : format `time'
    if substr("`old'", 1, 3) != substr("`new'", 1, 3) {
        display as error "variable `time' is `old' in the data in memory and `new' in the " ///
            "new rows; load both with the same frequency, or give the new one another " ///
            "name with timevar()"
        exit 198
    }
end

* merge keeps the values in memory for a variable both datasets have.

program define maplestats_shared
    args match new
    foreach variable of local new {
        local key : list variable in match
        capture confirm variable `variable', exact
        if _rc == 0 & !`key' {
            local shared `shared' `variable'
        }
    }
    if "`shared'" != "" {
        display as text "(note: in both datasets, and merge keeps the ones in memory: " ///
            "`shared'. The option wide names each series' variable)"
    }
end

program define maplestats_timevar
    args found name
    if "`found'" == "" {
        display as error "option timevar(): the rows have no date variable"
        exit 198
    }
    if "`found'" != "`name'" {
        rename `found' `name'
    }
end

program define maplestats_tsset
    args time panel
    if "`time'" == "" {
        display as error "option tsset: the rows have no date variable"
        exit 198
    }
    if "`panel'" != "" {
        capture confirm numeric variable `panel'
        if _rc {
            encode `panel', generate(`panel'_no)
            local panel "`panel'_no"
        }
    }
    capture noisily tsset `panel' `time'
    if _rc == 451 {
        display as error "several rows share a date: load them without tsset, then " ///
            "tsset with the variable that tells them apart"
    }
    exit _rc
end

program define maplestats_plan, rclass
    syntax anything(name=query id="question" everything) [, lang(string)]

    javacall io.danielstats.maplestats.StataMain plan, jars(maplestats_0_2_0.jar)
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

    javacall io.danielstats.maplestats.StataMain code, jars(maplestats_0_2_0.jar)
    return local filename `"`filename'"'
    return local packages `"`macval(ms_packages)'"'
    return local method `"`macval(ms_method)'"'
    return local source_url `"`macval(ms_source_url)'"'
    return local language "`language'"
    return local tool "`tool'"
end

* The sources of the data in memory, for a paper.

program define maplestats_cite, rclass
    syntax [, bibtex saving(string asis) replace lang(string)]

    local suffix = cond("`bibtex'" == "", "txt", "bib")
    maplestats_filename, saving(`saving') `replace' suffix(`suffix')
    local filename `"`s(filename)'"'

    javacall io.danielstats.maplestats.StataMain cite, jars(maplestats_0_2_0.jar)
    return local filename `"`filename'"'
    return scalar N = `ms_n'
end

program define maplestats_raw, rclass
    syntax anything(name=tool id="tool name") [, saving(string asis) replace *]

    maplestats_filename, saving(`saving') `replace' suffix(json)
    local filename `"`s(filename)'"'

    javacall io.danielstats.maplestats.StataMain raw, jars(maplestats_0_2_0.jar)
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
