*! maplestats 0.3.0  Canadian open data from the MapleStats server
*! Author: Daniel Sanchez

program define maplestats
    version 17

    gettoken subcommand rest : 0, parse(" ,")
    if strlen("`subcommand'") > 2 & strpos("describe", "`subcommand'") == 1 {
        local subcommand "describe"
    }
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

    javacall io.danielstats.maplestats.StataMain search, jars(maplestats_0_3_0.jar)
    return local tools "`ms_tools'"
    return scalar N = `ms_n'
end

program define maplestats_describe, rclass
    syntax anything(name=tool id="tool name")

    javacall io.danielstats.maplestats.StataMain describe, jars(maplestats_0_3_0.jar)
    return local required "`ms_required'"
    return local options "`ms_options'"
    return local tool "`tool'"
end

program define maplestats_get, rclass
    syntax anything(name=tool id="tool name") [, clear append merge MERGE2(string asis) ///
        frame(string) wide allvars rawdates tsset timevar(name) cache(string asis) ///
        ms_ids(string asis) ms_names(string asis) *]

    * The rows go to one place: the data in memory, or beside them.

    local joined = "`append'`merge'" != "" | `"`merge2'"' != ""
    local targets = ("`clear'" != "") + ("`append'" != "") ///
        + ("`merge'" != "" | `"`merge2'"' != "") + (`"`frame'"' != "")
    if `targets' > 1 {
        display as error "choose one of clear, append, merge and frame()"
        exit 198
    }
    if "`tsset'" != "" & `joined' {
        display as error "tsset cannot be combined with append or merge; type it afterwards"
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
        jars(maplestats_0_3_0.jar)
    local rc = _rc
    if `rc' == 0 {
        quietly compress
        if `"`ms_names'"' != "" {
            capture noisily maplestats_rename, found(`ms_found') names(`ms_names')
            local rc = _rc
        }
    }

    * Rows that join the data in memory take the name of its time variable.

    gettoken match merge_options : merge2, parse(",")
    if `rc' == 0 & `joined' & "`timevar'" == "" & "`ms_time'" != "" {
        quietly ds
        local new_variables `r(varlist)'
        local new_unit : format `ms_time'
        frame `home': maplestats_find_time `ms_time' `new_unit' "`match'" "`new_variables'"
        local timevar "`s(timevar)'"
    }
    if `rc' == 0 {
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
    if `rc' == 0 & "`merge'" != "" {
        capture noisily maplestats_one_a_period `ms_time'
        local rc = _rc
    }
    if `rc' == 0 & `joined' {
        tempfile rows
        quietly save "`rows'"
        quietly ds
        local new_variables `r(varlist)'
        if "`ms_time'" != "" {
            local new_unit : format `ms_time'
        }
        javacall io.danielstats.maplestats.StataMain sources, jars(maplestats_0_3_0.jar)
        local ms_after `"`macval(ms_sources)'"'
    }
    frame change `home'
    if `rc' == 0 & `joined' & "`ms_time'" != "" {
        capture noisily maplestats_same_unit `ms_time' `new_unit' `merge'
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
        javacall io.danielstats.maplestats.StataMain sources, jars(maplestats_0_3_0.jar)
        local ms_before `"`macval(ms_sources)'"'
        if "`append'" != "" {
            append using "`rows'"
        }
        else if "`merge'" != "" {

            * Each observation in memory gets the values of its period.

            maplestats_shared "`ms_time'" "`new_variables'"
            merge m:1 `ms_time' using "`rows'", keep(master match) nogenerate
        }
        else {
            maplestats_shared "`match'" "`new_variables'"
            merge `match' using "`rows'" `merge_options'
        }
        javacall io.danielstats.maplestats.StataMain join, jars(maplestats_0_3_0.jar)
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

* Statistics Canada vectors and Bank of Canada series, without the tool's name: one
* variable per series, dated by the variable date, and declared as time series.

program define maplestats_vector, rclass
    syntax anything(name=series id="vector numbers" equalok) ///
        [, last(numlist integer max=1 >0) from(string) to(string) long wide append *]

    maplestats_series `series'
    local ids "`s(ids)'"
    local names "`s(names)'"
    maplestats_period, last(`last') from(`from') to(`to')
    local tool "wds_get_data_from_vectors"
    if "`last'" != "" {
        local period "latest_n(`last')"
    }
    if "`from'" != "" {
        local tool "wds_get_data_by_reference_period_range"
        local period "start_ref_period(`s(from)') end_ref_period(`s(to)')"
    }

    * Rows added below others keep one row per series and period, unless wide is typed.

    if "`long'" != "" & "`wide'" != "" {
        display as error "choose one of long and wide"
        exit 198
    }
    if "`append'" != "" & "`wide'" == "" {
        local long "long"
    }
    if "`long'" != "" & "`names'" != "" {
        display as error "names such as rate=v2062815 need one variable per series: " ///
            "leave out long, or add wide to append"
        exit 198
    }
    local layout = cond("`long'" == "", "wide", "")
    maplestats_defaults, `append' `macval(options)'
    maplestats_get `tool', vector_ids(`ids') `period' `layout' `append' ///
        ms_ids(`ids') ms_names(`names') `s(defaults)' `macval(options)'
    return add
end

program define maplestats_boc, rclass
    syntax anything(name=series id="series names" equalok) ///
        [, last(numlist integer max=1 >0) from(string) to(string) *]

    maplestats_series `series'
    local ids "`s(ids)'"
    local names "`s(names)'"
    maplestats_period, last(`last') from(`from') to(`to')
    if "`last'" != "" {
        local period "recent(`last')"
    }
    if "`from'" != "" {
        local period "start_date(`s(from)') end_date(`s(to)')"
    }
    maplestats_defaults, `macval(options)'
    maplestats_get boc_get_observations, series_names(`ids') `period' ///
        ms_ids(`ids') ms_names(`names') `s(defaults)' `macval(options)'
    return add
end

* Splits "rate=v2062815 v2062811" into s(ids) and s(names), with . for no name.

program define maplestats_series, sclass
    sreturn clear
    local rest `"`0'"'
    local any 0
    while strtrim(`"`rest'"') != "" {
        gettoken item rest : rest, parse(" =")
        gettoken equal after : rest, parse(" =")
        local name "."
        if "`equal'" == "=" {
            local name `item'
            confirm name `name'
            gettoken item rest : after, parse(" =")
            local any 1
        }
        if inlist(`"`item'"', "", "=") {
            display as error "type a name, an equals sign and a series: rate=v2062815"
            exit 198
        }
        if "`name'" != "." & `: list name in names' {
            display as error "the name `name' is given twice"
            exit 198
        }
        local ids `ids' `item'
        local names `names' `name'
    }
    sreturn local ids "`ids'"
    if `any' {
        sreturn local names "`names'"
    }
end

* The first day of from() and the last day of to(), as the server reads them.

program define maplestats_period, sclass
    syntax [, last(string) from(string) to(string)]

    sreturn clear
    if "`last'" != "" & "`from'`to'" != "" {
        display as error "choose last() or from() and to()"
        exit 198
    }
    if "`to'" != "" & "`from'" == "" {
        display as error "option to() needs from()"
        exit 198
    }
    if "`from'" == "" {
        exit
    }
    local today = string(daily(c(current_date), "DMY"), "%tdCCYY-NN-DD")
    if "`to'" == "" {
        local to "`today'"
    }
    foreach side in from to {
        local text = strlower(strtrim("``side''"))
        local next = "`side'" == "to"
        local day = .
        if ustrregexm("`text'", "^[0-9]{4}$") {
            local day = mdy(1, 1, `text' + `next') - `next'
        }
        else if ustrregexm("`text'", "^([0-9]{4})[ -]?q([1-4])$") {
            local day = dofq(yq(`=ustrregexs(1)', `=ustrregexs(2)') + `next') - `next'
        }
        else if ustrregexm("`text'", "^([0-9]{4})(m|-)([0-9]{1,2})$") {
            local day = dofm(ym(`=ustrregexs(1)', `=ustrregexs(3)') + `next') - `next'
        }
        else if ustrregexm("`text'", "^[0-9]{4}-[0-9]{1,2}-[0-9]{1,2}$") {
            local day = daily("`text'", "YMD")
        }
        else {
            local day = daily("`text'", "DMY")
        }
        if missing(`day') {
            display as error "option `side'(): `text' is not a year, quarter, month or day; " ///
                "type 2020, 2020q1, 2020m1 or 2020-01-31"
            exit 198
        }
        local `side'_day = `day'
        sreturn local `side' = string(`day', "%tdCCYY-NN-DD")
    }
    if `from_day' > `to_day' {
        display as error "from() is after to()"
        exit 198
    }
end

* What vector and boc add when the caller's options say nothing else.

program define maplestats_defaults, sclass
    syntax [, append merge MERGE2(string asis) timevar(string) tsset rawdates *]

    sreturn clear
    local joined = "`append'`merge'" != "" | `"`merge2'"' != ""
    if !`joined' & "`timevar'`rawdates'" == "" {
        local defaults "timevar(date)"
    }
    if !`joined' & "`rawdates'`tsset'" == "" {
        local defaults "`defaults' tsset"
    }
    sreturn local defaults "`defaults'"
end

* Gives each series the name typed for it. A series the server refused has none.

program define maplestats_rename
    syntax [, found(string) names(string)]
    local i 0
    foreach name of local names {
        local variable : word `++i' of `found'
        if "`name'" != "." & "`variable'" != "." {
            local old `old' `variable'
            local new `new' `name'
        }
    }
    if "`old'" != "" {
        rename (`old') (`new')
    }
end

* The time variable of the data in memory: the one merge() names and the new rows lack,
* the one with the new rows' name, the one tsset declared, or the only one that counts
* the same periods.

program define maplestats_find_time, sclass
    args time unit match new
    sreturn clear
    gettoken type keys : match
    if `: list time in keys' {
        exit
    }
    local lacking : list keys - new
    if `: word count `lacking'' == 1 {
        sreturn local timevar "`lacking'"
        exit
    }
    if "`match'" != "" {
        exit
    }
    capture confirm variable `time', exact
    if _rc == 0 {
        exit
    }
    local declared : char _dta[_TStvar]
    if "`declared'" != "" {
        capture confirm variable `declared', exact
        if _rc == 0 {
            sreturn local timevar "`declared'"
            exit
        }
    }
    quietly ds, has(format `=substr("`unit'", 1, 3)'*)
    if `: word count `r(varlist)'' == 1 {
        sreturn local timevar "`r(varlist)'"
    }
end

* merge without a varlist needs one row per period to bring.

program define maplestats_one_a_period
    args time
    if "`time'" == "" {
        display as error "option merge: the rows have no date variable; type merge(type varlist)"
        exit 198
    }
    capture isid `time'
    if _rc {
        display as error "option merge: several of the new rows share a date; add wide, " ///
            "or type merge(type varlist)"
        exit 459
    }
end

* Months and quarters are both counts since 1960: joined, one would read as the other.

program define maplestats_same_unit
    args time new merge
    capture confirm variable `time', exact
    if _rc {
        if "`merge'" == "" {
            exit
        }
        display as error "option merge: the data in memory have no variable that counts " ///
            "the same periods (`new'); load both with the same frequency, for example " ///
            "with frequency(monthly), or name the variable with timevar()"
        exit 111
    }
    local old : format `time'
    if substr("`old'", 1, 3) != substr("`new'", 1, 3) {
        display as error "variable `time' is `old' in the data in memory and `new' in the " ///
            "new rows; load both with the same frequency, for example with frequency(monthly)"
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
            "`shared'. Name the new ones, as in rate=FXUSDCAD)"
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
        label variable `name' ""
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

    javacall io.danielstats.maplestats.StataMain plan, jars(maplestats_0_3_0.jar)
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

    javacall io.danielstats.maplestats.StataMain code, jars(maplestats_0_3_0.jar)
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

    javacall io.danielstats.maplestats.StataMain cite, jars(maplestats_0_3_0.jar)
    return local filename `"`filename'"'
    return scalar N = `ms_n'
end

program define maplestats_raw, rclass
    syntax anything(name=tool id="tool name") [, saving(string asis) replace *]

    maplestats_filename, saving(`saving') `replace' suffix(json)
    local filename `"`s(filename)'"'

    javacall io.danielstats.maplestats.StataMain raw, jars(maplestats_0_3_0.jar)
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
