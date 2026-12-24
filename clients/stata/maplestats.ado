*! maplestats 0.5.0  Canadian open data from the MapleStats server
*! Author: Daniel Sanchez

program define maplestats
    version 17

    gettoken subcommand rest : 0, parse(" ,")
    if strlen("`subcommand'") > 2 & strpos("describe", "`subcommand'") == 1 {
        local subcommand "describe"
    }
    if !inlist("`subcommand'", "search", "describe", "get", "plan", "code", "raw") ///
        & !inlist("`subcommand'", "find", "table", "vector", "boc", "cite", "deflate") {
        display as error "maplestats must be followed by find, table, vector, boc, search, " ///
            "describe, get, plan, deflate, cite, code or raw; see {help maplestats}"
        exit 198
    }
    maplestats_`subcommand' `macval(rest)'
end

program define maplestats_search, rclass
    syntax anything(name=query id="search text" everything) [, lang(string)]

    javacall io.danielstats.maplestats.StataMain search, jars(maplestats_0_5_0.jar)
    return local tools "`ms_tools'"
    return scalar N = `ms_n'
end

* Statistics Canada tables and Bank of Canada series with these words.

program define maplestats_find, rclass
    syntax anything(name=query id="search text" everything) [, lang(string)]

    javacall io.danielstats.maplestats.StataMain find, jars(maplestats_0_5_0.jar)
    return local series "`ms_series'"
    return local tables "`ms_tables'"
    return scalar N = `ms_n'
end

* A Statistics Canada table: shows its dimensions, or loads the series of the members
* typed as options, such as geography(Alberta), through maplestats vector.

program define maplestats_table, rclass
    syntax anything(name=table id="table number") [, members(string asis) names(string) ///
        clear append merge MERGE2(passthru) frame(passthru) wide long allvars rawdates ///
        tsset timevar(passthru) cache(string asis) last(passthru) from(passthru) ///
        to(passthru) transform(passthru) frequency(passthru) aggregation(passthru) ///
        index_base(passthru) window(passthru) lang(string) *]

    maplestats_no_empty_merge `macval(0)'
    maplestats_cache `cache'
    local ms_cache `"`s(folder)'"'
    local ms_cache_replace "`s(replace)'"

    local load `clear' `append' `merge' `wide' `long' `allvars' `rawdates' `tsset' ///
        `timevar' `last' `from' `to' `transform' `frequency' `aggregation' `index_base' `window'
    if `"`load'`merge2'`frame'`names'`cache'"' == "" & `"`macval(options)'"' == "" {
        local ms_show "show"
    }
    local rows = "`long'" != "" | ("`append'" != "" & "`wide'" == "")

    * The same rule as get, before asking the server for anything.

    if c(changed) & "`ms_show'" == "" & `"`macval(members)'"' == "" ///
        & "`clear'`append'`merge'" == "" & `"`merge2'`frame'"' == "" {
        error 4
    }
    javacall io.danielstats.maplestats.StataMain table, jars(maplestats_0_5_0.jar)
    local number "`ms_table_number'"
    if "`ms_vectors'" != "" {
        local vectors "`ms_vectors'"
        local missing = `ms_n_missing'
        local series = cond(`rows', "`ms_vectors'", "`ms_pairs'")
        if `"`cache'"' != "" {
            local cache `"cache(`cache')"'
        }
        if "`lang'" != "" {
            local lang "lang(`lang')"
        }

        * In rows, merge matches on the members that tell the series apart, such as
        * geography, and the values need a name of their own.

        if `rows' {
            local value "`names'"
            if "`merge'" != "" {
                local value = cond("`ms_shared'" == "", "value", "`ms_shared'")
                local keys "ms_keys(`ms_varying')"
            }
            local value "ms_value(`value')"
        }
        maplestats_vector `series', `load' `merge2' `frame' `cache' `lang' ms_table(1) ///
            `value' `keys'
        return add
        return scalar n_missing = `missing'
        return local vectors "`vectors'"
        return local place "`ms_place'"
    }
    else if "`ms_n'" != "" {
        return scalar N = `ms_n'
    }
    return local dimensions "`ms_dimensions'"
    return local title `"`macval(ms_table_title)'"'
    return local table "`number'"
end

program define maplestats_describe, rclass
    syntax anything(name=tool id="tool name")

    javacall io.danielstats.maplestats.StataMain describe, jars(maplestats_0_5_0.jar)
    return local required "`ms_required'"
    return local options "`ms_options'"
    return local tool "`tool'"
end

program define maplestats_get, rclass
    syntax anything(name=tool id="tool name") [, clear append merge MERGE2(string asis) ///
        frame(string) wide all allvars rawdates tsset timevar(name) cache(string asis) ///
        ms_ids(string asis) ms_names(string asis) ms_table(string) ///
        ms_value(string) ms_keys(string) *]

    maplestats_no_empty_merge `macval(0)'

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
    maplestats_cache `cache'
    local ms_cache `"`s(folder)'"'
    local ms_cache_replace "`s(replace)'"

    * A frame of its own holds the rows until they are complete, so that a call
    * that fails changes nothing.

    local home = c(frame)
    tempname work
    frame create `work'
    frame change `work'
    capture noisily javacall io.danielstats.maplestats.StataMain get, ///
        jars(maplestats_0_5_0.jar)
    local rc = _rc
    if `rc' == 0 {
        quietly compress
        if `"`ms_names'"' != "" {
            capture noisily maplestats_rename, found(`ms_found') names(`ms_names') ids(`ms_ids')
            local rc = _rc
            local ms_found "`s(found)'"
        }
        if `rc' == 0 & !inlist("`ms_value'", "", "value") {
            capture noisily rename value `ms_value'
            local rc = _rc
        }
        if `rc' == 0 & "`append'" != "" {

            * append keeps the labels in memory: the new ones are added to them below.

            tempfile labels
            capture quietly label save vector_id using "`labels'", replace
            local relabel = _rc == 0
            capture label drop vector_id
        }
        if `rc' == 0 & "`ms_found'" != "" {
            local loaded : subinstr local ms_found "." "", word all
            order `ms_time' `loaded'
        }
    }

    * Rows that join the data in memory take the name of its time variable.

    gettoken match merge_options : merge2, parse(",")
    gettoken type keys : match
    if "`keys'" != "" {
        capture frame `home': unab keys : `keys'
        local match `type' `keys'
        local clash : list keys & ms_names
        if `rc' == 0 & "`clash'" != "" {
            display as error "option merge(): `clash' is the name of a new series, not its date"
            local rc 198
        }
    }
    if `rc' == 0 & `joined' & "`timevar'" == "" & "`ms_time'" != "" {
        quietly ds
        local new_variables `r(varlist)'
        if "`match'" != "" {
            local lacking : list keys - new_variables
            local timevar = cond(`: word count `lacking'' == 1, "`lacking'", "")
        }
        else {
            maplestats_unit `ms_time' new_unit
            capture noisily frame `home': maplestats_find_time `ms_time' `new_unit' `merge'
            local rc = _rc
            local timevar "`s(timevar)'"
        }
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
        if "`ms_value'" != "" & "`allvars'" == "" {
            keep `ms_time' `ms_keys' `ms_value'
        }
        capture noisily maplestats_one_a_period "`ms_time'" "`ms_keys'"
        local rc = _rc
        if `rc' == 0 & "`ms_keys'" != "" {
            capture noisily frame `home': maplestats_has_keys `ms_keys'
            local rc = _rc
        }
    }
    if `rc' == 0 & `joined' {
        tempfile rows
        quietly save "`rows'"
        quietly ds
        local new_variables `r(varlist)'
        if "`ms_time'" != "" {
            maplestats_unit `ms_time' new_unit
        }
        javacall io.danielstats.maplestats.StataMain sources, jars(maplestats_0_5_0.jar)
        local ms_after `"`macval(ms_sources)'"'
    }
    frame change `home'
    if `rc' == 0 & `joined' & "`ms_time'" != "" {
        capture noisily maplestats_same_unit `ms_time' `new_unit' `append'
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
        javacall io.danielstats.maplestats.StataMain sources, jars(maplestats_0_5_0.jar)
        local ms_before `"`macval(ms_sources)'"'
        if "`append'" != "" {
            append using "`rows'"
            capture confirm numeric variable vector_id, exact
            if _rc == 0 & `relabel' {
                if inlist("`: value label vector_id'", "", "vector_id") {
                    quietly run "`labels'"
                    label values vector_id vector_id
                }
            }
        }
        else if "`merge'" != "" {

            * Each observation in memory gets the values of its period, and keeps its place.

            maplestats_shared "`ms_time' `ms_keys'" "`new_variables'"
            tempvar found place
            local sorted : sortedby
            quietly generate double `place' = _n
            merge m:1 `ms_time' `ms_keys' using "`rows'", ///
                keep(master match) generate(`found') noreport
            quietly count if `found' == 3
            local matched = r(N)
            local by "`ms_time'"
            if "`ms_keys'" != "" {
                local by "`ms_time' and `ms_keys'"
                maplestats_unmatched `found' `ms_keys'
            }
            sort `place'
            drop `found' `place'
            if "`sorted'" != "" {
                sort `sorted', stable
            }
            local shown = cond(`matched' == 0, "error", "text")
            display as `shown' "(merged by `by': `matched' of " _N ///
                " observations have their period in the new rows)"
        }
        else {
            maplestats_shared "`match'" "`new_variables'" "`merge_options'"
            merge `match' using "`rows'" `merge_options'
        }

        * merge sorts by its own key, and time-series operators need the order of tsset.

        if "`append'" == "" & "`: char _dta[_TStvar]'" != "" {
            capture quietly tsset
        }
        javacall io.danielstats.maplestats.StataMain join, jars(maplestats_0_5_0.jar)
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
    return scalar n_matched = `ms_matched'
    return scalar k = `ms_k'
    return scalar N = `ms_n'
end

* Stata reads merge() as merge; the parentheses mean something was left out.

program define maplestats_no_empty_merge
    if ustrregexm(`"`macval(0)'"', "[ ,]merge\( *\)") {
        display as error "option merge(): type the variables, or merge without parentheses"
        exit 198
    }
end

* Splits cache(folder) or cache(folder, replace) into s(folder) and s(replace).

program define maplestats_cache, sclass
    sreturn clear
    gettoken folder replace : 0, parse(",")
    local folder `folder'
    if "`folder'" == "," {
        display as error "option cache(): type a folder before the comma"
        exit 198
    }
    local replace = strtrim(subinstr("`replace'", ",", "", 1))
    if !inlist("`replace'", "", "replace") {
        display as error "option cache(): `replace' not allowed"
        exit 198
    }
    sreturn local folder `"`folder'"'
    sreturn local replace "`replace'"
end

* Statistics Canada vectors and Bank of Canada series, without the tool's name: one
* variable per series, dated by the variable date, and declared as time series.

program define maplestats_vector, rclass
    syntax anything(name=series id="vector numbers" equalok) ///
        [, last(numlist integer max=1 >0) from(string) to(string) long wide append *]

    maplestats_series `series'
    local ids "`s(ids)'"
    local names "`s(names)'"
    foreach id of local ids {
        if !ustrregexm("`id'", "^[vV]?[0-9]+$") {
            display as error "`id' is not a vector number such as v2062815; to look for a " ///
                "series by its name, type {stata maplestats find `id'}"
            exit 198
        }
    }
    maplestats_period, last(`last') from(`from') to(`to')
    local first "`s(from)'"
    local end "`s(to)'"
    maplestats_defaults, `append' `macval(options)'
    local defaults "`s(defaults)'"
    if "`last'`first'" == "" & "`s(memory)'" != "" {
        maplestats_memory_range `s(timevar)'
        local first "`s(from)'"
        local end "`s(to)'"
    }
    local tool "wds_get_data_from_vectors"
    if "`last'" != "" {
        local period "latest_n(`last')"
    }
    if "`first'" != "" {
        local tool "wds_get_data_by_reference_period_range"
        local period "start_ref_period(`first') end_ref_period(`end')"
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
    maplestats_get `tool', vector_ids(`ids') `period' `layout' `append' ///
        ms_ids(`ids') ms_names(`names') `defaults' `macval(options)'
    return add
end

program define maplestats_boc, rclass
    syntax anything(name=series id="series names" equalok) ///
        [, last(numlist integer max=1 >0) from(string) to(string) *]

    maplestats_series `series'
    local ids "`s(ids)'"
    local names "`s(names)'"
    maplestats_period, last(`last') from(`from') to(`to')
    local first "`s(from)'"
    local end "`s(to)'"
    maplestats_defaults, `macval(options)'
    local defaults "`s(defaults)'"
    local free "`s(free)'"
    local letter = substr("`s(frequency)'", 1, 1)
    if "`last'`first'" == "" & "`s(memory)'" != "" {
        maplestats_memory_range `s(timevar)'
        local first "`s(from)'"
        local end "`s(to)'"
    }

    * The source counts dates. With frequency(), last() counts whole periods instead,
    * up to the last one that is over.

    if "`first'" == "" & "`free'" != "" & inlist("`letter'", "m", "q", "a") {
        local letter = cond("`letter'" == "a", "y", "`letter'")
        local now = `letter'ofd(daily(c(current_date), "DMY"))
        local back = cond("`last'" == "", 12, real("`last'"))
        local first = string(dof`letter'(`now' - `back'), "%tdCCYY-NN-DD")
        local end = string(dof`letter'(`now') - 1, "%tdCCYY-NN-DD")
    }
    else if "`last'" != "" {
        local period "recent(`last')"
    }
    if "`first'" != "" {
        local period "start_date(`first') end_date(`end')"
    }
    maplestats_get boc_get_observations, series_names(`ids') `period' ///
        ms_ids(`ids') ms_names(`names') `defaults' `macval(options)'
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
        else if ustrregexm("`text'", "^[0-9]{4}-[0-9]{1,2}-[0-9]{1,2}$|^[0-9]{8}$") {
            local day = daily("`text'", "YMD")
        }
        else if ustrregexm("`text'", "^[0-9]{4}[ -]?[a-z]+$|^[a-z]+[ -]?[0-9]{4}$") {
            local order = cond(real(substr("`text'", 1, 1)) < ., "YM", "MY")
            local day = dofm(monthly("`text'", "`order'") + `next') - `next'
        }
        else if ustrregexm("`text'", "[a-z]") {
            local day = daily("`text'", "DMY")
        }
        if missing(`day') | `day' < td(01jan1600) {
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
    syntax [, append merge MERGE2(string asis) timevar(string) tsset rawdates ///
        frequency(string) *]

    * memory: merge without a period, which then takes the span of the data in memory.

    sreturn clear
    if !ustrregexm(`" `macval(options)'"', " (latest_n|recent[a-z_]*|(start|end)_[a-z_]*)\(") {
        sreturn local free "free"
        sreturn local memory "`merge'"
    }
    sreturn local timevar "`timevar'"
    sreturn local frequency = strlower(strtrim(subinstr(`"`frequency'"', `"""', "", .)))
    local joined = "`append'`merge'" != "" | `"`merge2'"' != ""
    if !`joined' & "`timevar'`rawdates'" == "" {
        local defaults "timevar(date)"
    }
    if !`joined' & "`rawdates'`tsset'" == "" {
        local defaults "`defaults' tsset"
    }
    sreturn local defaults "`defaults'"
end

* Gives each series the name typed for it. A series the server did not return has none.

program define maplestats_rename, sclass
    syntax [, found(string) names(string) ids(string)]
    sreturn clear
    local i 0
    foreach name of local names {
        local variable : word `++i' of `found'
        if "`name'" != "." & "`variable'" == "." {
            display as text "(no variable `name': `: word `i' of `ids'' did not come back)"
        }
        else if "`name'" != "." {
            local old `old' `variable'
            local new `new' `name'
            local variable "`name'"
        }
        local renamed `renamed' `variable'
    }
    if "`old'" != "" {
        rename (`old') (`new')
    }
    sreturn local found "`renamed'"
end

* Puts what a variable counts (%td, %tm, %tq, %ty...) in the caller's local, or nothing.
* Whole numbers that read as years are years, whatever their format.

program define maplestats_unit
    args variable result
    local unit
    capture confirm numeric variable `variable', exact
    if _rc == 0 {
        local format : format `variable'
        local format : subinstr local format "-" ""
        if substr("`format'", 1, 2) == "%d" {
            local unit "%td"
        }
        else if substr("`format'", 1, 2) == "%t" {
            local unit = substr("`format'", 1, 3)
        }
        else {
            quietly count if !missing(`variable')
            local values = r(N)
            quietly count if `variable' == floor(`variable') & inrange(`variable', 1700, 2200)
            local unit = cond(`values' > 0 & r(N) == `values', "%ty", "")
        }
    }
    c_local `result' "`unit'"
end

* The variables with a date format that count the same periods.

program define maplestats_same_period
    args unit result
    quietly ds, has(format %*t* %*d*)
    foreach variable in `r(varlist)' {
        maplestats_unit `variable' has
        if "`has'" == "`unit'" {
            local same `same' `variable'
        }
    }
    c_local `result' "`same'"
end

* The time variable of the data in memory: the one tsset declared, else one named after
* what it is. It must count the same periods as the new rows. Any other is for the user
* to name: a hiring date also counts days.

program define maplestats_find_time, sclass
    args time unit merge
    sreturn clear
    foreach name in `: char _dta[_TStvar]' date `time' day week month quarter year {
        maplestats_unit `name' has
        if "`has'" == "`unit'" {
            sreturn local timevar "`name'"
            exit
        }
    }
    maplestats_same_period `unit' same
    if "`merge'" == "" {
        if "`same'" != "" {
            display as text "(note: the new rows' date is in `time'. To put it in a variable " ///
                "you have, name that one with timevar(): `same')"
        }
        exit
    }
    if "`same'" != "" {
        display as error "option merge: say which variable dates your data, for example " ///
            "timevar(`: word 1 of `same'')"
        exit 111
    }
    display as error "option merge: the data in memory have no date variable that counts " ///
        "the same periods (`unit'); load both with the same frequency, for example with " ///
        "frequency(monthly)"
    exit 111
end

* The first and last day the data in memory cover, for merge without a period.

program define maplestats_memory_range, sclass
    args timevar
    sreturn clear
    foreach name in `timevar' `: char _dta[_TStvar]' date day week month quarter year {
        maplestats_unit `name' unit
        if inlist("`unit'", "%td", "%tw", "%tm", "%tq", "%th", "%ty") {
            quietly summarize `name', meanonly
            if r(N) == 0 {
                exit
            }
            local letter = substr("`unit'", 3, 1)
            local first = r(min)
            local end = r(max)
            if "`letter'" != "d" {
                local first = dof`letter'(`first')
                local end = dof`letter'(`end' + 1) - 1
            }
            local end = min(`end', daily(c(current_date), "DMY"))
            if `first' <= `end' {
                sreturn local from = string(`first', "%tdCCYY-NN-DD")
                sreturn local to = string(`end', "%tdCCYY-NN-DD")
            }
            exit
        }
    }
end

* merge without a varlist needs one row per period to bring.

program define maplestats_one_a_period
    args time keys
    if "`time'" == "" {
        display as error "option merge: the rows have no date variable; type merge(type varlist)"
        exit 198
    }
    capture isid `time' `keys'
    if _rc {
        display as error "option merge: several of the new rows share a date; add wide, " ///
            "or type merge(type varlist)"
        exit 459
    }
end

* A panel is matched on its members too, by the names the table gives them.

program define maplestats_has_keys
    foreach key in `0' {
        capture confirm string variable `key', exact
        if _rc {
            display as error "option merge: with long, the data in memory need a text variable " ///
                "`key' with the names the table uses; rename yours, or make it with decode"
            exit 111
        }
    }
end

* Names in memory that no new row has: a different spelling, or a place the table lacks.

program define maplestats_unmatched
    gettoken found keys : 0
    foreach key of local keys {
        tempvar any
        quietly bysort `key' (`found'): generate byte `any' = `found'[_N] == 3
        quietly levelsof `key' if !`any', local(lacking) clean separate(", ")
        if `"`lacking'"' != "" {
            display as error `"(no new rows for `key': `lacking')"'
        }
        drop `any'
    }
end

* Months and quarters are both counts since 1960: joined, one would read as the other.

program define maplestats_same_unit
    args time new append
    capture confirm variable `time', exact
    if _rc {
        exit
    }
    maplestats_unit `time' old
    if "`old'" != "`new'" {
        maplestats_same_period `new' same
        local old = cond("`old'" == "", "not a date", "`old'")
        local fix "load both with the same frequency, for example with frequency(monthly)"
        if "`same'" != "" {
            local fix "name the variable to use with timevar(): `same'"
        }
        display as error "variable `time' is `old' in the data in memory and `new' in the " ///
            "new rows; `fix'"
        exit 198
    }

    * A daily value is not a month's.

    if "`append'" == "" & "`new'" == "%td" {
        quietly count if !missing(`time')
        local dated = r(N)
        quietly count if day(`time') == 1
        if r(N) == `dated' & `dated' > 1 {
            display as text "(note: every `time' in memory is the first day of a month, and " ///
                "gets that day's value. For monthly values, make a monthly variable with " ///
                "mofd() and add frequency(monthly))"
        }
    }
end

* merge keeps the values in memory for a variable both datasets have.

program define maplestats_shared
    args match new options
    if ustrregexm("`options'", "[ ,]update") {
        exit
    }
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

* Values in the dollars of one period, by the monthly Consumer Price Index, all items.

program define maplestats_deflate, rclass
    syntax varlist(numeric), base(string) [GENerate(string) geography(string) ///
        by(varname string) TIMEvar(varname numeric) cache(passthru) lang(passthru)]

    if "`geography'" != "" & "`by'" != "" {
        display as error "choose geography() or by()"
        exit 198
    }
    if "`generate'" == "" {
        foreach variable of local varlist {
            local generate `generate' `variable'_real
        }
    }
    confirm new variable `generate'
    if `: word count `generate'' != `: word count `varlist'' {
        display as error "option generate(): type one name for each variable"
        exit 198
    }

    * The base is a year, a quarter or a month.

    maplestats_period, from(`base') to(`base')
    local base_first = daily("`s(from)'", "YMD")
    local base_last = daily("`s(to)'", "YMD")
    if `base_first' == `base_last' {
        display as error "option base(): type a year, a quarter or a month, such as 2020 or 2020m1"
        exit 198
    }

    * What dates the values, and the span they cover.

    local candidates "`timevar'"
    if "`timevar'" == "" {
        local candidates date day month quarter year
        local declared : char _dta[_TStvar]
        capture confirm variable `declared', exact
        if _rc == 0 & "`declared'" != "" {
            local candidates "`declared'"
        }
    }
    local time
    foreach name of local candidates {
        maplestats_unit `name' unit
        if "`time'" == "" & inlist("`unit'", "%td", "%tm", "%tq", "%ty") {
            local time "`name'"
            local letter = substr("`unit'", 3, 1)
        }
    }
    if "`time'" == "" {
        if "`timevar'`declared'" != "" {
            display as error "variable `candidates' does not count days, months, quarters or " ///
                "years; name one that does with timevar()"
            exit 111
        }
        display as error "the data in memory have no variable of days, months, quarters or " ///
            "years; name it with timevar()"
        exit 111
    }
    maplestats_memory_range `time'
    if "`s(from)'" == "" {
        display as error "variable `time' has no dates up to today"
        exit 2000
    }
    local first = min(dofm(mofd(daily("`s(from)'", "YMD"))), `base_first')
    local last = max(daily("`s(to)'", "YMD"), `base_last')
    local place = cond("`geography'" == "", "Canada", "`geography'")
    if "`by'" != "" {
        local place "_all"
    }
    tempname cpi
    quietly maplestats_table 18-10-0004, geography(`place') products(All-items) long ///
        from(`=string(`first', "%tdCCYY-NN-DD")') to(`=string(`last', "%tdCCYY-NN-DD")') ///
        frame(`cpi') `cache' `lang'
    local places : word 1 of `r(dimensions)'
    local place "`r(place)'"
    if "`by'" == "" & `: word count `r(vectors)'' > 1 {
        display as error "option geography(): type one place, or by() for the place of each " ///
            "observation"
        exit 198
    }

    * The average index of each whole period and of the base.

    tempvar period link ratio index at_base index_base known known_base
    local months = cond("`letter'" == "y", 12, cond("`letter'" == "q", 3, 1))
    local base_months = mofd(`base_last') - mofd(`base_first') + 1
    frame `cpi' {
        javacall io.danielstats.maplestats.StataMain sources, jars(maplestats_0_5_0.jar)
        local ms_after `"`macval(ms_sources)'"'

        * Only these names of ours, so that by() can have any name.

        tempvar month cpi_value
        rename (date value) (`month' `cpi_value')
        keep `month' `cpi_value' `=cond("`by'" == "", "", "`places'")'
        if !inlist("`by'", "", "`places'") {
            rename `places' `by'
        }
        quietly {
            generate `period' = `month'
            if inlist("`letter'", "q", "y") {
                replace `period' = `letter'ofd(dofm(`month'))
            }
            generate double `at_base' = `cpi_value' ///
                if inrange(dofm(`month'), `base_first', `base_last')
            bysort `by' `period' (`month'): egen double `index' = mean(`cpi_value')
            by `by' `period': egen `known' = count(`cpi_value')
            sort `by' `month'
            if "`by'" == "" {
                egen double `index_base' = mean(`at_base')
                egen `known_base' = count(`at_base')
            }
            else {
                by `by': egen double `index_base' = mean(`at_base')
                by `by': egen `known_base' = count(`at_base')
            }
            summarize `known_base', meanonly
            local found = r(max)
            keep if `known' == `months' & `known_base' == `base_months'
            generate double `ratio' = `index_base' / `index'
            bysort `by' `period': keep if _n == 1
        }
    }
    if `found' < `base_months' {
        display as error "option base(): the Consumer Price Index does not cover all of `base'"
        exit 459
    }

    quietly {
        generate `period' = `time'
        if "`letter'" == "d" {
            replace `period' = mofd(`time')
        }
        frlink m:1 `by' `period', frame(`cpi') generate(`link')
        tempvar factor
        frget `factor' = `ratio', from(`link')
    }
    local where = cond("`by'" == "", "`place'", "by `by'")
    local i 0
    foreach variable of local varlist {
        local new : word `++i' of `generate'
        quietly generate double `new' = `variable' * `factor'
        format `: format `variable'' `new'
        local label : variable label `variable'
        if `"`macval(label)'"' == "" {
            local label "`variable'"
        }
        local suffix " (`base' dollars)"
        local room = 80 - ustrlen("`suffix'")
        local label = usubstr(`"`macval(label)'"', 1, `room')
        label variable `new' `"`macval(label)'`suffix'"'
        notes `new': `variable' in `base' dollars: multiplied by the average Consumer Price ///
            Index of `base' and divided by that of each period. All-items, `where', not ///
            seasonally adjusted, Statistics Canada table 18-10-0004-01, read `c(current_date)'.
        quietly count if !missing(`variable')
        local known = r(N)
        quietly count if !missing(`new')
        local shown = cond(r(N) < `known', "error", "text")
        display as `shown' "(`new': `variable' in `base' dollars, by the all-items CPI, " ///
            "`where', matched on `time'; " r(N) " of `known' values)"
    }
    if "`by'" != "" {
        quietly levelsof `by' if missing(`link'), local(lacking) clean separate(", ")
        if `"`lacking'"' != "" {
            display as error `"(some periods without an index for `by': `lacking')"'
        }
    }
    drop `period' `link' `factor'
    javacall io.danielstats.maplestats.StataMain sources, jars(maplestats_0_5_0.jar)
    local ms_before `"`macval(ms_sources)'"'
    javacall io.danielstats.maplestats.StataMain join, jars(maplestats_0_5_0.jar)

    return local geography "`where'"
    return local base "`base'"
    return local timevar "`time'"
    return local varlist "`generate'"
end

program define maplestats_plan, rclass
    syntax anything(name=query id="question" everything) [, lang(string)]

    javacall io.danielstats.maplestats.StataMain plan, jars(maplestats_0_5_0.jar)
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

    javacall io.danielstats.maplestats.StataMain code, jars(maplestats_0_5_0.jar)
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

    javacall io.danielstats.maplestats.StataMain cite, jars(maplestats_0_5_0.jar)
    return local filename `"`filename'"'
    return scalar N = `ms_n'
end

program define maplestats_raw, rclass
    syntax anything(name=tool id="tool name") [, saving(string asis) replace *]

    maplestats_filename, saving(`saving') `replace' suffix(json)
    local filename `"`s(filename)'"'

    javacall io.danielstats.maplestats.StataMain raw, jars(maplestats_0_5_0.jar)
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
